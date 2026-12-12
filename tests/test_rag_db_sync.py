"""
Tests for PostgreSQL document/chunk sync (rag/db_sync.py) and the retrieve_evidence wrapper.
Requires a running PostgreSQL (like tests/test_database_integration.py).
"""

from pathlib import Path

from sqlalchemy import func, select

from database.connection import get_session
from database.models.models import DocumentChunk, TechnicalDocument
from integration.contracts.interfaces import RAGChunkPayload
from rag.chunker import chunk_all_documents
from rag.db_sync import chunk_exists_in_postgres, document_uuid, sync_chunks_to_postgres
from services.rag_service import retrieve_evidence


def _counts():
    with get_session() as s:
        return (
            s.scalar(select(func.count()).select_from(TechnicalDocument)),
            s.scalar(select(func.count()).select_from(DocumentChunk)),
        )


def test_sync_is_idempotent_and_matches_faiss_chunk_ids():
    chunks = chunk_all_documents(Path("data/manuals"))
    first = sync_chunks_to_postgres(chunks)
    before = _counts()
    second = sync_chunks_to_postgres(chunks)
    assert _counts() == before
    assert first["documents"] == second["documents"] == 3
    assert second["chunks"] == len(chunks)
    assert second["stale_chunks_removed"] == 0
    assert all(chunk_exists_in_postgres(c["chunk_id"]) for c in chunks)
    with get_session() as s:
        doc = s.get(TechnicalDocument, document_uuid("STD-ISO-10816-3-2009"))
        assert doc is not None and doc.file_path.endswith(".pdf")


def test_retrieve_evidence_returns_cited_chunks_that_exist_in_postgres():
    res = retrieve_evidence("outer ring fatigue flaking spalling kurtosis", top_k=3)
    assert 1 <= len(res) <= 3
    assert all(isinstance(r, RAGChunkPayload) for r in res)
    assert [r.similarity_score for r in res] == sorted([r.similarity_score for r in res], reverse=True)
    assert all(chunk_exists_in_postgres(r.chunk_id) for r in res)


def test_retrieve_evidence_empty_query():
    assert retrieve_evidence("   ") == []
