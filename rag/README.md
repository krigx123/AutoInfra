# Workstream 3: RAG Document Retrieval Pipeline

## Overview
Extracts, chunks, embeds, and indexes OEM bearing manuals (`rexnord_za2115_bearing_manual.pdf`, `nsk_bearing_maintenance_guide.pdf`) and ISO compliance documentation (`iso_10816_3_vibration_severity.pdf`) from `data/manuals/`.

## Implemented Modules
- `rag/chunker.py` — PyMuPDF extraction with document title, document code, section, and page metadata (500-char chunks, 100-char overlap).
- `rag/embedder.py` — 384-dimensional L2-normalized embeddings via `sentence-transformers/all-MiniLM-L6-v2` (with deterministic offline fallback).
- `rag/index_builder.py` — Persists `faiss.IndexFlatIP` (`outputs/faiss_index/manuals.index`) + `chunk_metadata.json` (with NumPy `FlatIPIndex` fallback when FAISS is unavailable).
- `rag/ingest_docs.py` — CLI ingestion pipeline (`23` verified chunks indexed across 3 PDFs).
- `services/rag_service.py` — Singleton `RAGEngine` returning typed `RAGChunkPayload` results.

## Build & Verify Index
```bash
.venv/bin/python -m rag.ingest_docs
```
