"""
AutoInfra: Structure-Aware Document Chunker
Extracts text and section metadata from OEM technical manuals and compliance PDFs,
producing ~500 character chunks with 100 character overlap.
"""

import os
import re
import uuid
from pathlib import Path
from typing import Dict, List, Any


def extract_pages_from_pdf(filepath: str | Path) -> List[Dict[str, Any]]:
    """
    Extracts text page-by-page from a PDF file using available libraries:
    PyMuPDF (fitz) -> pypdf -> PyPDF2.
    """
    pages_data = []
    filepath = Path(filepath)

    # 1. Try PyMuPDF
    try:
        try:
            import pymupdf as fitz  # PyMuPDF >= 1.24 preferred import name
        except ImportError:
            import fitz  # PyMuPDF legacy import name
        doc = fitz.open(filepath)
        for page_idx in range(len(doc)):
            page = doc[page_idx]
            text = page.get_text()
            pages_data.append({"page_number": page_idx + 1, "text": text})
        return pages_data
    except ImportError:
        pass

    # 2. Try pypdf
    try:
        import pypdf
        reader = pypdf.PdfReader(str(filepath))
        for page_idx, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            pages_data.append({"page_number": page_idx + 1, "text": text})
        return pages_data
    except ImportError:
        pass

    # 3. Fallback to PyPDF2
    import PyPDF2
    reader = PyPDF2.PdfReader(str(filepath))
    for page_idx, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        pages_data.append({"page_number": page_idx + 1, "text": text})

    return pages_data


def detect_document_metadata(first_page_text: str, filename: str) -> Dict[str, Any]:
    """Document title, code and descriptive metadata, read from the document's own first lines.

    Recognised header lines (any order, case-insensitive): "DOCUMENT CODE:", "REVISION:",
    "EQUIPMENT:" / "EQUIPMENT TYPE:", "DOCUMENT TYPE:" / "CATEGORY:". A code of the form OEM-... or
    STD-... anywhere in the first lines also counts. Nothing is keyed on a particular file name: a
    document without a code gets one derived from its file name, so any new manual can be ingested.
    """
    lines = [line.strip() for line in first_page_text.split("\n") if line.strip()]
    doc_title = lines[0] if lines else filename.replace("_", " ").title()
    fields: Dict[str, str] = {}
    for line in lines[:12]:
        key, sep, value = line.partition(":")
        if sep and value.strip():
            fields[key.strip().upper()] = value.strip()

    doc_code = fields.get("DOCUMENT CODE")
    if not doc_code:
        for line in lines[:5]:
            match = re.search(r"\b((?:OEM|STD|SOP)-[A-Z0-9\-]+)\b", line)
            if match:
                doc_code = match.group(1)
                break
    if not doc_code:
        doc_code = "DOC-" + re.sub(r"[^A-Z0-9]+", "-", filename.upper()).strip("-")

    prefix = doc_code.split("-", 1)[0]
    category = fields.get("DOCUMENT TYPE") or fields.get("CATEGORY") or {
        "STD": "standard", "OEM": "manufacturer manual", "SOP": "procedure"}.get(prefix, "document")
    rev = fields.get("REVISION")
    if not rev:
        m = re.search(r"REV(\d+)$|-(\d{4})$", doc_code)
        rev = (m.group(1) or m.group(2)) if m else None
    return {
        "document_title": doc_title,
        "document_code": doc_code,
        "document_category": category,
        "equipment_type": fields.get("EQUIPMENT TYPE") or fields.get("EQUIPMENT"),
        "revision": rev,
    }


CHUNK_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "autoinfra:rag:document_chunks")


def deterministic_chunk_id(document_code: str, chunk_index: int, content: str) -> str:
    """Stable chunk identifier: identical inputs always map to the same UUID."""
    import hashlib

    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    return str(uuid.uuid5(CHUNK_NAMESPACE, f"{document_code}:{chunk_index}:{digest}"))


def split_text_into_chunks(
    text: str,
    chunk_size: int = 500,
    overlap: int = 100,
) -> List[str]:
    """
    Splits text into ~500 char chunks with ~100 char overlap,
    breaking cleanly on sentence boundaries (. \n ;) without splitting words.
    """
    text = text.strip()
    if not text:
        return []

    if len(text) <= chunk_size:
        return [text]

    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size

        if end >= len(text):
            chunks.append(text[start:].strip())
            break

        # Look for sentence boundary near end
        break_pos = -1
        # Search for punctuation in the window [end - 50, end + 30]
        window_start = max(start + 50, end - 60)
        window_end = min(len(text), end + 40)
        window = text[window_start:window_end]

        # Preferred break points: period followed by space/newline, or newline
        matches = list(re.finditer(r"(\. |\.\n|\n\n|\n|; )", window))
        if matches:
            last_match = matches[-1]
            break_pos = window_start + last_match.end()
        else:
            # Fall back to word boundary
            space_pos = text.rfind(" ", window_start, end)
            if space_pos != -1:
                break_pos = space_pos + 1
            else:
                break_pos = end

        chunk_text = text[start:break_pos].strip()
        if chunk_text:
            chunks.append(chunk_text)

        # Advance start with overlap
        start = max(start + 1, break_pos - overlap)

    return chunks


def chunk_pdf_document(
    filepath: str | Path,
    chunk_size: int = 500,
    overlap: int = 100,
) -> List[Dict[str, Any]]:
    """
    Ingests a single PDF manual and breaks it into structured chunks with metadata.
    """
    filepath = Path(filepath)
    pages_data = extract_pages_from_pdf(filepath)
    if not pages_data:
        return []

    meta = detect_document_metadata(pages_data[0]["text"], filepath.stem)
    doc_title = meta["document_title"]
    doc_code = meta["document_code"]

    all_chunks = []
    chunk_idx = 0
    current_section = "General Information"

    for page_entry in pages_data:
        page_num = page_entry["page_number"]
        page_text = page_entry["text"]

        lines = page_text.split("\n")
        # Extract section header if present
        for line in lines:
            stripped = line.strip()
            if stripped.upper().startswith("SECTION ") or re.match(r"^\d+\.\d+\s+[A-Z]", stripped):
                current_section = stripped
                break

        page_chunks = split_text_into_chunks(page_text, chunk_size=chunk_size, overlap=overlap)

        for text_chunk in page_chunks:
            # Estimate token count (~4 characters per token)
            token_count = max(1, len(text_chunk.split()))

            chunk_dict = {
                # Deterministic UUIDv5 (document code + index + content hash) so that
                # re-ingestion is idempotent for both the FAISS metadata and PostgreSQL.
                "chunk_id": deterministic_chunk_id(doc_code, chunk_idx, text_chunk),
                "chunk_index": chunk_idx,
                "document_title": doc_title,
                "document_code": doc_code,
                "section_title": current_section,
                "page_number": page_num,
                "content": text_chunk,
                "token_count": token_count,
                "source_file": filepath.name,
                "document_category": meta["document_category"],
                "equipment_type": meta["equipment_type"],
                "revision": meta["revision"],
            }
            all_chunks.append(chunk_dict)
            chunk_idx += 1

    return all_chunks


def chunk_all_documents(
    directory: str | Path,
    chunk_size: int = 500,
    overlap: int = 100,
) -> List[Dict[str, Any]]:
    """Recursively processes all PDF files in the specified directory."""
    dir_path = Path(directory)
    pdf_files = sorted(dir_path.glob("*.pdf"))

    total_chunks = []
    for pdf_file in pdf_files:
        chunks = chunk_pdf_document(pdf_file, chunk_size=chunk_size, overlap=overlap)
        total_chunks.extend(chunks)

    return total_chunks
