"""
AutoInfra: Document Ingestion Orchestrator CLI
Usage: python -m rag.ingest_docs [--manuals-dir data/manuals] [--output-dir outputs/faiss_index]
"""

import argparse
import sys
import time
from pathlib import Path

from rag.chunker import DEFAULT_CHUNK_SIZE, chunk_all_documents, corpus_files
from rag.embedder import DenseEmbedder
from rag.index_builder import VectorIndexBuilder


def run_ingestion(
    manuals_dir: str = "data/manuals",
    output_dir: str = "outputs/faiss_index",
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = 100,
    sync_db: bool = True,
) -> None:
    print("=" * 70)
    print("AutoInfra RAG Pipeline: Technical Manual Ingestion")
    print("=" * 70)

    start_time = time.time()
    manuals_path = Path(manuals_dir)
    out_path = Path(output_dir)

    if not manuals_path.exists():
        print(f"[ERROR] Source manuals directory '{manuals_dir}' not found.")
        sys.exit(1)

    files = corpus_files(manuals_path)
    pdf_files = [p for p, _ in files]
    print(f"[*] Found {len(pdf_files)} documents in '{manuals_dir}' (source_registry.json + other PDFs):")
    for f, entry in files:
        kind = entry.get("source_type", "?") if entry else "unregistered"
        print(f"    - {f.relative_to(manuals_path)} ({f.stat().st_size / 1024:.1f} KB, {kind})")

    if not pdf_files:
        print("[WARNING] No PDF files found to ingest.")
        return

    # Step 1: Chunking
    print("\n[Step 1/4] Parsing PDFs and section-aware chunking...")
    chunks = chunk_all_documents(manuals_path, chunk_size=chunk_size, overlap=overlap)
    print(f"    -> Generated {len(chunks)} text chunks across all documents.")

    # Breakdown per document
    doc_counts = {}
    for c in chunks:
        doc = c["document_title"]
        doc_counts[doc] = doc_counts.get(doc, 0) + 1
    for doc, count in doc_counts.items():
        print(f"       * {doc}: {count} chunks")

    # Step 2: Dense Embeddings
    print("\n[Step 2/4] Generating 384-dimensional dense semantic embeddings...")
    embedder = DenseEmbedder()
    vectors = embedder.embed_chunks(chunks)
    print(f"    -> Embeddings matrix shape: {vectors.shape}, dtype: {vectors.dtype}")

    # Step 3: Index Construction
    print("\n[Step 3/4] Building and persisting FAISS IndexFlatIP...")
    builder = VectorIndexBuilder(dimension=DenseEmbedder.DIMENSION)
    summary = builder.build_index(vectors, chunks, output_dir=out_path)
    # Record which embedding engine produced the vectors so the query side can detect a mismatch.
    import json
    manifest = {
        "embedding_engine": embedder.engine_name,
        "dimension": DenseEmbedder.DIMENSION,
        "total_chunks": summary["total_chunks"],
        "chunk_size": chunk_size,
        "overlap": overlap,
        "vector_engine": summary["engine"],
    }
    (out_path / "index_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"    -> Embedding engine: {manifest['embedding_engine']}")

    # Step 4: PostgreSQL document store (idempotent upsert)
    if sync_db:
        print("\n[Step 4/4] Upserting technical_documents and document_chunks into PostgreSQL...")
        try:
            from rag.db_sync import sync_chunks_to_postgres

            db_summary = sync_chunks_to_postgres(chunks, manuals_dir=manuals_path, prune=True)
            print(f"    -> PostgreSQL now holds {db_summary['documents']} documents / {db_summary['chunks']} chunks "
                  f"({db_summary['stale_chunks_removed']} stale chunks removed, "
                  f"{db_summary['documents_retired']} documents no longer in the corpus removed).")
        except Exception as exc:
            print(f"    [WARNING] PostgreSQL sync skipped: {exc}")

    elapsed = time.time() - start_time
    print("\n" + "=" * 70)
    print(f"[SUCCESS] Ingestion completed in {elapsed:.2f} seconds!")
    print(f"          Total Chunks Indexed: {summary['total_chunks']}")
    print(f"          Index Dimension:      {summary['index_dimension']}")
    print(f"          Index File:           {summary['index_path']}")
    print(f"          Metadata File:        {summary['metadata_path']}")
    print(f"          Vector Engine:        {summary['engine']}")
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser(description="AutoInfra RAG Ingestion Pipeline")
    parser.add_argument("--manuals-dir", default="data/manuals", help="Directory with source PDFs")
    parser.add_argument("--output-dir", default="outputs/faiss_index", help="Output directory for index")
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE,
                        help="Maximum chunk size in characters (chunks never cross a section heading)")
    parser.add_argument("--overlap", type=int, default=100,
                        help="Overlap in characters, used only for PDFs without detectable headings")
    parser.add_argument("--no-db", action="store_true", help="Skip the PostgreSQL technical_documents/document_chunks sync")
    args = parser.parse_args()

    run_ingestion(
        manuals_dir=args.manuals_dir,
        output_dir=args.output_dir,
        chunk_size=args.chunk_size,
        overlap=args.overlap,
        sync_db=not args.no_db,
    )


if __name__ == "__main__":
    main()
