"""
AutoInfra RAG Module
Technical manual ingestion, structure-aware chunking, dense vector indexing, and semantic retrieval.
"""

from rag.chunker import chunk_pdf_document, chunk_all_documents
from rag.embedder import DenseEmbedder
from rag.index_builder import VectorIndexBuilder

__all__ = [
    "chunk_pdf_document",
    "chunk_all_documents",
    "DenseEmbedder",
    "VectorIndexBuilder",
]
