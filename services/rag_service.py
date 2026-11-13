"""
AutoInfra: RAG Retrieval Service
Provides sub-100ms semantic search across OEM equipment manuals and ISO compliance standards.
Hydrates dense vectors from FAISS index and returns typed RAGChunkPayload contracts.
"""

import logging
from pathlib import Path
from typing import List, Optional

from integration.contracts.interfaces import RAGChunkPayload
from rag.embedder import DenseEmbedder
from rag.index_builder import VectorIndexBuilder

logger = logging.getLogger("AutoInfra.RAGService")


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
            self._initialized = True
            return True
        except Exception as e:
            logger.error(f"Failed to initialize RAG Engine: {e}")
            return False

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


# Global singleton instance for easy re-use
_global_rag_engine: Optional[RAGEngine] = None


def get_rag_engine() -> RAGEngine:
    global _global_rag_engine
    if _global_rag_engine is None:
        _global_rag_engine = RAGEngine()
    return _global_rag_engine
