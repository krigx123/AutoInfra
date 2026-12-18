"""
AutoInfra: Sync RAG documents/chunks into PostgreSQL
Idempotently upserts `technical_documents` and `document_chunks` so that PostgreSQL holds the
chunk text + source metadata and FAISS holds only the vectors (as in the master plan).

* document_id = uuid5(document_code)      -> stable across runs
* chunk_id    = deterministic uuid5 from rag.chunker (same id as in chunk_metadata.json)
* chunks of a document that no longer exist after re-chunking are deleted
* with prune=True (rag.ingest_docs passes it), documents that are no longer in the corpus (for example a withdrawn earlier
  revision with a different document code) are deleted with their chunks; only the RAG tables
  technical_documents and document_chunks are touched
* provenance columns (migration e2b8d4a61c35) are written when the database has them; an older
  schema still syncs the base columns
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any, Dict, List

logger = logging.getLogger("AutoInfra.RAGDBSync")

DOC_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "autoinfra:rag:technical_documents")

DOC_FIELDS = ("source_type", "source_name", "document_type", "document_url", "publication_date",
              "verification_status", "equipment_type", "bearing_type", "provenance")
CHUNK_META_FIELDS = ("section_path", "page_end", "source_type", "source_name", "document_url", "publication_date",
                     "authority_rank", "verification_status", "document_verification_status", "value_status_labels",
                     "technical_topic", "fault_category", "equipment_type", "bearing_type", "source_file")


def document_uuid(document_code: str) -> uuid.UUID:
    return uuid.uuid5(DOC_NAMESPACE, document_code)


def _has_provenance_columns(session) -> bool:
    from sqlalchemy import text

    return bool(session.execute(text(
        "SELECT 1 FROM information_schema.columns WHERE table_name = 'document_chunks' "
        "AND column_name = 'chunk_metadata'")).first())


def sync_chunks_to_postgres(chunks: List[Dict[str, Any]], manuals_dir: str | Path = "data/manuals",
                            prune: bool = False) -> Dict[str, int]:
    """Upsert documents + chunks. Returns counts. Raises if PostgreSQL is unreachable."""
    from sqlalchemy import delete, func, select
    from sqlalchemy.dialects.postgresql import insert

    from database.connection import get_session
    from database.models.models import DocumentChunk, TechnicalDocument

    manuals_dir = Path(manuals_dir)
    docs: Dict[str, Dict[str, Any]] = {}
    for c in chunks:
        docs.setdefault(c["document_code"], c)

    with get_session() as session:
        rich = _has_provenance_columns(session)
        for code, first in docs.items():
            values = {
                "document_id": document_uuid(code),
                "document_title": first["document_title"],
                "document_code": code,
                "file_path": str(manuals_dir / first["source_file"]) if first.get("source_file") else None,
            }
            if rich:
                values.update({
                    "source_type": first.get("source_type"),
                    "source_name": first.get("source_name"),
                    "document_type": first.get("document_category"),
                    "document_url": first.get("document_url"),
                    "publication_date": first.get("publication_date"),
                    "verification_status": first.get("document_verification_status"),
                    "equipment_type": first.get("equipment_type"),
                    "bearing_type": first.get("bearing_type"),
                    "provenance": first.get("provenance"),
                })
            stmt = insert(TechnicalDocument).values(**values)
            update = {k: getattr(stmt.excluded, k) for k in values if k not in ("document_id", "document_code")}
            session.execute(stmt.on_conflict_do_update(index_elements=["document_code"], set_=update))

        rows = []
        for c in chunks:
            row = {
                "chunk_id": uuid.UUID(c["chunk_id"]),
                "document_id": document_uuid(c["document_code"]),
                "section_title": c.get("section_title"),
                "page_number": int(c.get("page_number", 1)),
                "content": c["content"],
            }
            if rich:
                row["page_end"] = int(c.get("page_end") or c.get("page_number", 1))
                row["chunk_metadata"] = {k: c.get(k) for k in CHUNK_META_FIELDS if k in c}
            rows.append(row)
        if rows:
            for i in range(0, len(rows), 500):
                stmt = insert(DocumentChunk).values(rows[i:i + 500])
                update = {k: getattr(stmt.excluded, k) for k in rows[0] if k not in ("chunk_id",)}
                session.execute(stmt.on_conflict_do_update(index_elements=["chunk_id"], set_=update))
        keep = [r["chunk_id"] for r in rows]
        stale = session.execute(
            delete(DocumentChunk).where(
                DocumentChunk.document_id.in_([document_uuid(c) for c in docs]),
                DocumentChunk.chunk_id.not_in(keep),
            )
        ).rowcount or 0
        retired = 0
        if prune and docs:
            retired = session.execute(
                delete(TechnicalDocument).where(TechnicalDocument.document_code.not_in(list(docs)))
            ).rowcount or 0
        session.commit()
        n_docs = session.scalar(select(func.count()).select_from(TechnicalDocument)) or 0
        n_chunks = session.scalar(select(func.count()).select_from(DocumentChunk)) or 0

    return {"documents": int(n_docs), "chunks": int(n_chunks), "stale_chunks_removed": int(stale),
            "documents_retired": int(retired)}


def chunk_exists_in_postgres(chunk_id: str) -> bool:
    """True if a chunk id is stored in document_chunks (used by groundedness checks)."""
    from database.connection import get_session
    from database.models.models import DocumentChunk

    with get_session() as session:
        return session.get(DocumentChunk, uuid.UUID(chunk_id)) is not None
