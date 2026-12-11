"""
AutoInfra: Sync RAG documents/chunks into PostgreSQL
Idempotently upserts `technical_documents` and `document_chunks` so that PostgreSQL holds the
chunk text + source metadata and FAISS holds only the vectors (as in the master plan).

* document_id = uuid5(document_code)      -> stable across runs
* chunk_id    = deterministic uuid5 from rag.chunker (same id as in chunk_metadata.json)
* chunks of a document that no longer exist after re-chunking are deleted
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List
import uuid

logger = logging.getLogger("AutoInfra.RAGDBSync")

DOC_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "autoinfra:rag:technical_documents")


def document_uuid(document_code: str) -> uuid.UUID:
    return uuid.uuid5(DOC_NAMESPACE, document_code)


def sync_chunks_to_postgres(chunks: List[Dict[str, Any]], manuals_dir: str | Path = "data/manuals") -> Dict[str, int]:
    """Upsert documents + chunks. Returns counts. Raises if PostgreSQL is unreachable."""
    from sqlalchemy import delete, func, select
    from sqlalchemy.dialects.postgresql import insert

    from database.connection import get_session
    from database.models.models import DocumentChunk, TechnicalDocument

    manuals_dir = Path(manuals_dir)
    docs: Dict[str, Dict[str, Any]] = {}
    for c in chunks:
        docs.setdefault(c["document_code"], {"title": c["document_title"], "file": c.get("source_file")})

    with get_session() as session:
        for code, meta in docs.items():
            stmt = insert(TechnicalDocument).values(
                document_id=document_uuid(code),
                document_title=meta["title"],
                document_code=code,
                file_path=str(manuals_dir / meta["file"]) if meta.get("file") else None,
            )
            session.execute(stmt.on_conflict_do_update(
                index_elements=["document_code"],
                set_={"document_title": stmt.excluded.document_title, "file_path": stmt.excluded.file_path},
            ))

        rows = [
            {
                "chunk_id": uuid.UUID(c["chunk_id"]),
                "document_id": document_uuid(c["document_code"]),
                "section_title": c.get("section_title"),
                "page_number": int(c.get("page_number", 1)),
                "content": c["content"],
            }
            for c in chunks
        ]
        if rows:
            stmt = insert(DocumentChunk).values(rows)
            session.execute(stmt.on_conflict_do_update(
                index_elements=["chunk_id"],
                set_={
                    "section_title": stmt.excluded.section_title,
                    "page_number": stmt.excluded.page_number,
                    "content": stmt.excluded.content,
                },
            ))
        # remove stale chunks of the synced documents
        keep = [r["chunk_id"] for r in rows]
        stale = session.execute(
            delete(DocumentChunk).where(
                DocumentChunk.document_id.in_([document_uuid(c) for c in docs]),
                DocumentChunk.chunk_id.not_in(keep),
            )
        ).rowcount or 0
        session.commit()
        n_docs = session.scalar(select(func.count()).select_from(TechnicalDocument)) or 0
        n_chunks = session.scalar(select(func.count()).select_from(DocumentChunk)) or 0

    return {"documents": int(n_docs), "chunks": int(n_chunks), "stale_chunks_removed": int(stale)}


def chunk_exists_in_postgres(chunk_id: str) -> bool:
    """True if a chunk id is stored in document_chunks (used by groundedness checks)."""
    from database.connection import get_session
    from database.models.models import DocumentChunk

    with get_session() as session:
        return session.get(DocumentChunk, uuid.UUID(chunk_id)) is not None
