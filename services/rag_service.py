"""
AutoInfra: RAG Retrieval Service
Provides sub-100ms semantic search across OEM equipment manuals and ISO compliance standards.
Hydrates dense vectors from FAISS index and returns typed RAGChunkPayload contracts.
"""

import os
import logging
import threading
from pathlib import Path
from typing import List, Optional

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
    ) -> List[RAGChunkPayload]:
        """
        Executes dense semantic similarity search over indexed technical manuals.

        Args:
            query: Natural language diagnostic or maintenance query string.
            top_k: Maximum number of relevant chunks to retrieve (default: 4).
            min_similarity: Minimum cosine similarity threshold (default: 0.45).

        Returns:
            List[RAGChunkPayload] sorted in descending order of similarity score.
        """
        if not self._ensure_initialized():
            return []

        if not query or not query.strip():
            return []

        # 1. Encode query
        query_vec = self._embedder.embed_query(query.strip())

        # 2. Search FAISS index
        scores, indices = self._index.search(query_vec, top_k)

        results = []
        if len(scores) == 0 or len(indices) == 0:
            return results

        scores_row = scores[0]
        indices_row = indices[0]

        for score, idx in zip(scores_row, indices_row):
            if idx < 0:
                continue

            similarity = float(score)
            if similarity < min_similarity:
                continue

            chunk_meta = self._metadata.get(str(idx))
            if not chunk_meta:
                continue

            payload = RAGChunkPayload(
                chunk_id=chunk_meta.get("chunk_id", f"chk_{idx}"),
                document_title=chunk_meta.get("document_title", "OEM Technical Manual"),
                document_code=chunk_meta.get("document_code", "DOC-UNKNOWN"),
                section_title=chunk_meta.get("section_title", "General Guidance"),
                page_number=int(chunk_meta.get("page_number", 1)),
                similarity_score=round(similarity, 4),
                content=chunk_meta.get("content", ""),
            )
            results.append(payload)

        return results


# Similarity cut-offs. The master plan specified 0.45 for all-MiniLM-L6-v2, but on a Windows machine
# with MiniLM that rejected every passage for "outer ring spalling kurtosis", a topic the NSK guide
# covers. 0.30 is used until it is calibrated on the labelled questions with
# `python -m evaluation.calibrate_similarity`; override with AUTOINFRA_MIN_SIMILARITY.
# The offline hashed-projection fallback scores lower overall, so it has its own cut-off.
MIN_SIMILARITY_MINILM = float(os.getenv("AUTOINFRA_MIN_SIMILARITY", "0.30"))
MIN_SIMILARITY_FALLBACK = 0.25


def retrieve_evidence(query: str, top_k: int = 4, min_similarity: Optional[float] = None) -> List[RAGChunkPayload]:
    """
    Master-plan named retrieval API: top-k cited evidence chunks for a query.
    Thin wrapper over RAGEngine.query_knowledge_base with an engine-appropriate similarity cut-off.
    """
    engine = get_rag_engine()
    if min_similarity is None:
        active = engine.embedding_engine or ""
        min_similarity = MIN_SIMILARITY_FALLBACK if "fallback" in active else MIN_SIMILARITY_MINILM
    return engine.query_knowledge_base(query, top_k=top_k, min_similarity=min_similarity)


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
