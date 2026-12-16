"""
AutoInfra: RAG Retrieval Service
Provides sub-100ms semantic search across OEM equipment manuals and ISO compliance standards.
Hydrates dense vectors from FAISS index and returns typed RAGChunkPayload contracts.
"""

import math
import os
import logging
import re
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from integration.contracts.interfaces import RAGChunkPayload
from rag.embedder import DenseEmbedder
from rag.index_builder import VectorIndexBuilder

logger = logging.getLogger("AutoInfra.RAGService")
_INIT_LOCK = threading.RLock()


class RAGEngine:
    """
    RAG Retrieval Service engine.
    Lazy-loads FAISS vector index and embedding model on first query.
    """

    def __init__(
        self,
        index_path: str = "outputs/faiss_index/manuals.index",
        metadata_path: str = "outputs/faiss_index/chunk_metadata.json",
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
    ):
        self.index_path = Path(index_path)
        self.metadata_path = Path(metadata_path)
        self.model_name = model_name

        self._index = None
        self._metadata = None
        self._embedder = None
        self._by_chunk_id = None
        self._lexicon = None
        self._initialized = False

    def _ensure_initialized(self) -> bool:
        if self._initialized:
            return True
        with _INIT_LOCK:
            if self._initialized:
                return True
            return self._initialize()

    def index_status(self) -> dict:
        """Cheap status for health checks: never loads the embedding model."""
        import json

        has_index = self.index_path.exists() or self.index_path.with_name(self.index_path.name + ".npy").exists() \
            or self.index_path.with_suffix(".npy").exists()
        manifest = self.metadata_path.with_name("index_manifest.json")
        engine = None
        if manifest.exists():
            try:
                engine = json.loads(manifest.read_text(encoding="utf-8")).get("embedding_engine")
            except Exception:
                engine = None
        return {
            "index_present": bool(has_index and self.metadata_path.exists()),
            "index_embedding_engine": engine,
            "model_loaded": self._initialized,
            "embedding_engine": self._embedder.engine_name if self._initialized and self._embedder else None,
        }

    def _initialize(self) -> bool:
        # Check for index file with or without .npy
        has_index = (
            self.index_path.exists()
            or self.index_path.with_name(self.index_path.name + ".npy").exists()
            or self.index_path.with_suffix(".npy").exists()
        )
        if not has_index:
            logger.warning(f"RAG Index not found at {self.index_path}. Run 'python -m rag.ingest_docs' first.")
            return False

        if not self.metadata_path.exists():
            logger.warning(f"RAG Metadata not found at {self.metadata_path}.")
            return False

        try:
            self._index, self._metadata = VectorIndexBuilder.load_index_and_metadata(
                self.index_path, self.metadata_path
            )
            self._lexicon = None
            self._by_chunk_id = None
            self._embedder = DenseEmbedder(self.model_name)
            self._check_manifest()
            self._initialized = True
            return True
        except Exception as e:
            logger.error(f"Failed to initialize RAG Engine: {e}")
            return False

    def _check_manifest(self) -> None:
        """Warn when the query embedder differs from the engine that built the index."""
        import json

        manifest_path = self.metadata_path.with_name("index_manifest.json")
        self.index_embedding_engine = None
        if manifest_path.exists():
            try:
                self.index_embedding_engine = json.loads(manifest_path.read_text(encoding="utf-8"))["embedding_engine"]
            except Exception:  # pragma: no cover - corrupt manifest
                return
            if self.index_embedding_engine != self._embedder.engine_name:
                logger.warning(
                    "RAG index was built with '%s' but queries use '%s'. Re-run `python -m rag.ingest_docs`.",
                    self.index_embedding_engine, self._embedder.engine_name,
                )

    @property
    def embedding_engine(self) -> Optional[str]:
        if not self._ensure_initialized():
            return None
        return self._embedder.engine_name

    def query_knowledge_base(
        self,
        query: str,
        top_k: int = 4,
        min_similarity: float = 0.45,
        include_research: bool = False,
        source_types: Optional[Iterable[str]] = None,
    ) -> List[RAGChunkPayload]:
        """
        Hybrid (dense + keyword) search over the indexed knowledge base, source-aware.

        Args:
            query: Natural language diagnostic or maintenance query string.
            top_k: Maximum number of relevant chunks to retrieve (default: 4).
            min_similarity: Minimum relevance (default: 0.45). similarity_score is the cosine
                similarity blended with query-term coverage (see _hybrid_score).
            include_research: Also return NASA research papers (source_type "nasa_research").
                Off by default, so maintenance agents only ever cite engineering and standards
                references; the evidence and question-answering endpoints switch it on.
            source_types: Optional explicit whitelist of source types (overrides include_research).

        Returns:
            List[RAGChunkPayload]. Maintenance-grade sources (manufacturer documentation, standards
            and engineering references) come first, sorted by descending similarity; research
            passages follow, also sorted, and are kept only in slots the references leave free, or
            in one slot when a research passage is more similar than every reference passage.
            Without research the list is simply sorted by similarity.
        """
        if not self._ensure_initialized():
            return []

        if not query or not query.strip():
            return []

        allowed = set(source_types) if source_types is not None else None
        query_vec = self._embedder.embed_query(query.strip())
        total = int(getattr(self._index, "ntotal", 0) or len(self._metadata))
        # Flat index: scoring every chunk costs the same as a top-k search and lets the keyword
        # component reach passages the embedding ranks low.
        pool = min(total, max(top_k * 8, 4096)) if total else top_k
        scores, indices = self._index.search(query_vec, pool)
        if len(scores) == 0 or len(indices) == 0:
            return []
        q_terms = self._query_terms(query)

        primary, research = [], []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0:
                continue
            meta = self._metadata.get(str(idx))
            if not meta:
                continue
            dense = float(score)
            similarity, coverage = self._hybrid_score(dense, q_terms, int(idx))
            if similarity < min_similarity:
                continue
            # A passage that shares almost none of the question's informative words must be a strong
            # semantic match to count; this keeps off-topic questions at "Insufficient evidence" as
            # the corpus grows (long research papers raise the background cosine). A cut-off of 0 or
            # below means "rank everything" (evaluation, calibration) and skips this filter.
            if (min_similarity > 0 and q_terms and coverage < MIN_KEYWORD_COVERAGE
                    and dense < max(STRONG_DENSE, min_similarity + 0.2)):
                continue
            stype = meta.get("source_type", "unregistered_document")
            if allowed is not None:
                if stype not in allowed:
                    continue
            elif stype == "nasa_research" and not include_research:
                continue
            payload = RAGChunkPayload(
                chunk_id=meta.get("chunk_id", f"chk_{idx}"),
                document_title=meta.get("document_title", "OEM Technical Manual"),
                document_code=meta.get("document_code", "DOC-UNKNOWN"),
                section_title=meta.get("section_title", "General Guidance"),
                page_number=int(meta.get("page_number", 1)),
                similarity_score=round(similarity, 4),
                content=meta.get("content", ""),
            )
            (research if stype == "nasa_research" else primary).append(payload)

        primary.sort(key=lambda c: c.similarity_score, reverse=True)
        research.sort(key=lambda c: c.similarity_score, reverse=True)
        results = primary[:top_k]
        if research:
            free = top_k - len(results)
            if free <= 0 and (not primary or research[0].similarity_score > primary[0].similarity_score):
                results, free = results[: top_k - 1], 1
            results += research[:max(free, 0)]
        return results

    # ----------------------------------------------------------------------------------------
    # Keyword component of the hybrid score
    # ----------------------------------------------------------------------------------------
    @staticmethod
    def _terms(text: str) -> List[str]:
        out = []
        for w in _WORD.findall(text.lower()):
            if w in _STOP or len(w) < 3:
                continue
            for suf in ("ings", "ing", "ies", "es", "s", "ed"):
                if len(w) > len(suf) + 3 and w.endswith(suf):
                    w = w[: -len(suf)]
                    break
            out.append(w)
        return out

    def _build_lexicon(self) -> None:
        docs = {}
        df: Dict[str, int] = {}
        for key, meta in self._metadata.items():
            terms = set(self._terms(" ".join(str(meta.get(f) or "") for f in ("section_path", "section_title", "content"))))
            if _REFERENCE_LIST.match(str(meta.get("section_title") or "")):
                # A bibliography repeats every topic's keywords in titles but answers nothing:
                # it is reachable through the embedding only.
                terms = set()
            docs[int(key)] = terms
            for t in terms:
                df[t] = df.get(t, 0) + 1
        n = max(len(docs), 1)
        self._lexicon = {"docs": docs, "idf": {t: math.log(1 + n / c) for t, c in df.items()}, "max_idf": math.log(1 + n)}

    def _query_terms(self, query: str) -> Dict[str, float]:
        if self._lexicon is None:
            self._build_lexicon()
        idf, top = self._lexicon["idf"], self._lexicon["max_idf"]
        # A query word the corpus never uses keeps full weight, so an off-topic question stays uncovered.
        return {t: idf.get(t, top) for t in dict.fromkeys(self._terms(query))}

    def _hybrid_score(self, dense: float, q_terms: Dict[str, float], idx: int) -> Tuple[float, float]:
        """(score, coverage): dense cosine blended with IDF-weighted query-term coverage (0..1).

        The keyword part lets exact technical terms (BPFO, saturation, kurtosis) count even when the
        embedding model, or the offline fallback embedder, ranks the passage low. Both parts are on a
        0..1 scale, so the cut-offs calibrated for the dense score remain meaningful: a passage
        sharing no query term scores (1 - KEYWORD_WEIGHT) x its cosine.
        """
        if not q_terms:
            return dense, 1.0
        have = self._lexicon["docs"].get(idx, set())
        total = sum(q_terms.values())
        coverage = sum(w for t, w in q_terms.items() if t in have) / total if total else 0.0
        return (1 - KEYWORD_WEIGHT) * dense + KEYWORD_WEIGHT * coverage, coverage

    def chunk_metadata(self, chunk_id: str) -> Dict[str, Any]:
        """Source and provenance fields of an indexed chunk (empty if unknown)."""
        if not self._ensure_initialized():
            return {}
        if self._by_chunk_id is None:
            self._by_chunk_id = {m.get("chunk_id"): m for m in self._metadata.values()}
        meta = self._by_chunk_id.get(chunk_id) or {}
        return {k: meta.get(k) for k in PROVENANCE_FIELDS if k in meta}


# Hybrid retrieval: share of the relevance score that comes from query-term coverage.
KEYWORD_WEIGHT = float(os.getenv("AUTOINFRA_RAG_KEYWORD_WEIGHT", "0.35"))
# Below this IDF-weighted share of the query's words, a passage needs a cosine of at least
# STRONG_DENSE (or the cut-off + 0.2, if higher) to be returned.
MIN_KEYWORD_COVERAGE = 0.2
STRONG_DENSE = 0.5
_REFERENCE_LIST = re.compile(r"(?i)^\s*[\d.]*\s*(references|bibliography)\b")
_WORD = re.compile(r"[a-z][a-z0-9-]*[a-z0-9]|[a-z]")
_STOP = set("""a an and are as at be been but by can could do does for from has have how if in into is it its
may might more most not of on or should than that the their them then there these this those to was
were what when where which while who why will with would you your about also any each other such""".split())

PROVENANCE_FIELDS = ("source_type", "source_name", "document_url", "publication_date", "authority_rank",
                     "verification_status", "document_verification_status", "value_status_labels", "section_path",
                     "page_end", "technical_topic", "fault_category", "equipment_type", "bearing_type")


# Similarity cut-offs. The master plan specified 0.45 for all-MiniLM-L6-v2, but on a Windows machine
# with MiniLM that rejected every passage for "outer ring spalling kurtosis", a topic the NSK guide
# covers. 0.30 is used until it is calibrated on the labelled questions with
# `python -m evaluation.calibrate_similarity`; override with AUTOINFRA_MIN_SIMILARITY.
# The offline hashed-projection fallback scores lower overall, so it has its own cut-off.
MIN_SIMILARITY_MINILM = float(os.getenv("AUTOINFRA_MIN_SIMILARITY", "0.30"))
MIN_SIMILARITY_FALLBACK = 0.25


def retrieve_evidence(query: str, top_k: int = 4, min_similarity: Optional[float] = None,
                      include_research: bool = False) -> List[RAGChunkPayload]:
    """
    Master-plan named retrieval API: top-k cited evidence chunks for a query.
    Thin wrapper over RAGEngine.query_knowledge_base with an engine-appropriate similarity cut-off.
    NASA research papers are included only with include_research=True (see query_knowledge_base).
    """
    engine = get_rag_engine()
    if min_similarity is None:
        active = engine.embedding_engine or ""
        min_similarity = MIN_SIMILARITY_FALLBACK if "fallback" in active else MIN_SIMILARITY_MINILM
    return engine.query_knowledge_base(query, top_k=top_k, min_similarity=min_similarity,
                                       include_research=include_research)


# Global singleton instance for easy re-use
_global_rag_engine: Optional[RAGEngine] = None
_SINGLETON_LOCK = threading.Lock()


def get_rag_engine() -> RAGEngine:
    global _global_rag_engine
    if _global_rag_engine is None:
        with _SINGLETON_LOCK:
            if _global_rag_engine is None:
                _global_rag_engine = RAGEngine()
    return _global_rag_engine
