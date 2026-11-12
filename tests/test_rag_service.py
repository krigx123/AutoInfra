"""
Tests for RAG Retrieval Service and Contract Hydration.
"""

from integration.contracts.interfaces import RAGChunkPayload
from services.rag_service import get_rag_engine


def test_rag_retrieval_service():
    engine = get_rag_engine()
    results = engine.query_knowledge_base(
        query="Rexnord bearing lubrication interval and NLGI grease",
        top_k=3,
        min_similarity=0.2,
    )
    assert len(results) > 0, "Should retrieve at least one matching chunk"

    top = results[0]
    assert isinstance(top, RAGChunkPayload)
    assert top.chunk_id
    assert top.document_title
    assert top.document_code
    assert top.page_number >= 1
    assert top.similarity_score >= 0.2
    assert len(top.content) > 0


def test_rag_empty_query():
    engine = get_rag_engine()
    results = engine.query_knowledge_base("", top_k=3)
    assert results == []
