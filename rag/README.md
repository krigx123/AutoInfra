# Workstream 3: RAG Document Retrieval Pipeline

## Ownership
**Owner:** Teammate 2  
**Target Branch:** `feature/rag-dashboard`  
**Dependencies:** `requirements/rag.txt`

## Responsibilities
1. Ingest PDF maintenance manuals (Rexnord, NSK) and ISO 10816-3 standards placed in `data/`.
2. Extract text and structure using PyMuPDF (fitz) with section and page preservation.
3. Chunk documents into ~500 character units with 100 character overlap.
4. Generate 384-dimensional dense embeddings using `sentence-transformers/all-MiniLM-L6-v2`.
5. Build and query an in-memory FAISS `IndexFlatIP` vector index.
6. Provide the `query_knowledge_base(query, top_k=4)` API with citation hydration.

## Development Setup (Windows or Linux)
You do **not** need Hadoop or WSL2 to work on this module.
```bash
python -m venv .venv
source .venv/bin/activate  # or: .venv\Scripts\activate on Windows
pip install -r ../requirements/rag.txt
```
