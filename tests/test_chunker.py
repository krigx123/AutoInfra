"""
Tests for RAG PDF chunking and structure-aware parsing.
"""

from pathlib import Path
from rag.chunker import chunk_pdf_document, chunk_all_documents, split_text_into_chunks


def test_split_text_into_chunks():
    sample_text = (
        "The Rexnord ZA-2115 is a spherical roller bearing. It is designed for high radial loads. "
        "Standard operating speed is 2000 RPM under continuous lubrication. Radial clearance must be checked."
    )
    chunks = split_text_into_chunks(sample_text, chunk_size=100, overlap=20)
    assert len(chunks) >= 2
    for c in chunks:
        assert len(c) > 0


def test_chunk_manuals():
    manuals_dir = Path("data/manuals")
    assert manuals_dir.exists(), "Manuals directory must exist"

    chunks = chunk_all_documents(manuals_dir, chunk_size=500, overlap=100)
    assert len(chunks) > 0, "Should generate chunks from PDF manuals"

    required_keys = {
        "chunk_id", "chunk_index", "document_title",
        "document_code", "section_title", "page_number",
        "content", "token_count"
    }
    for c in chunks:
        assert required_keys.issubset(c.keys())
        assert c["page_number"] >= 1
        assert len(c["content"]) > 0
        assert c["token_count"] >= 1


def test_chunk_ids_are_deterministic():
    """Re-chunking the same manuals must yield identical chunk IDs (idempotent ingestion)."""
    first = chunk_all_documents(Path("data/manuals"))
    second = chunk_all_documents(Path("data/manuals"))
    assert [c["chunk_id"] for c in first] == [c["chunk_id"] for c in second]
    assert len({c["chunk_id"] for c in first}) == len(first)
