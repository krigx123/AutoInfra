"""
AutoInfra: Document Ingestion Orchestrator CLI
Usage: python -m rag.ingest_docs [--manuals-dir data/manuals] [--output-dir outputs/faiss_index]
"""

import argparse
import sys
import time
from pathlib import Path

from rag.chunker import chunk_all_documents
from rag.embedder import DenseEmbedder
from rag.index_builder import VectorIndexBuilder


def run_ingestion(
    manuals_dir: str = "data/manuals",
    output_dir: str = "outputs/faiss_index",
    chunk_size: int = 500,
    overlap: int = 100,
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

    pdf_files = list(manuals_path.glob("*.pdf"))
    print(f"[*] Found {len(pdf_files)} PDF manuals in '{manuals_dir}':")
    for f in pdf_files:
        print(f"    - {f.name} ({f.stat().st_size / 1024:.1f} KB)")

    if not pdf_files:
        print("[WARNING] No PDF files found to ingest.")
        return

    # Step 1: Chunking
    print("\n[Step 1/3] Extracting text and structure-aware chunking...")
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
    print("\n[Step 2/3] Generating 384-dimensional dense semantic embeddings...")
    embedder = DenseEmbedder()
    vectors = embedder.embed_chunks(chunks)
    print(f"    -> Embeddings matrix shape: {vectors.shape}, dtype: {vectors.dtype}")

    # Step 3: Index Construction
    print("\n[Step 3/3] Building and persisting FAISS IndexFlatIP...")
    builder = VectorIndexBuilder(dimension=DenseEmbedder.DIMENSION)
    summary = builder.build_index(vectors, chunks, output_dir=out_path)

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
    parser.add_argument("--chunk-size", type=int, default=500, help="Chunk size in characters")
    parser.add_argument("--overlap", type=int, default=100, help="Overlap size in characters")
    args = parser.parse_args()

    run_ingestion(
        manuals_dir=args.manuals_dir,
        output_dir=args.output_dir,
        chunk_size=args.chunk_size,
        overlap=args.overlap,
    )


if __name__ == "__main__":
    main()
