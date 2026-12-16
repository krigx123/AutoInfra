"""
AutoInfra: Section-Aware Document Chunker
=========================================

Turns technical PDFs (the compiled references in data/manuals and the NASA research papers in
data/manuals/research) into retrieval chunks that each cover one section of one document.

Parsing (PyMuPDF; pypdf / PyPDF2 only as a plain-text fallback):
* running headers and footers are dropped (page margins, and lines repeated on most pages);
* the table of contents is skipped;
* headings are recognised from the font (bold or larger than the body text) and their numbering;
* tables are extracted row by row as "Header: cell; Header: cell" so a symptom stays with its action;
* every chunk records the page it starts on and the page it ends on.

Chunking: one chunk per (sub)section. A section longer than ``chunk_size`` characters is split at
paragraph or table-row boundaries, never mid-row, and each part repeats the section heading. Text
never crosses a heading, so unrelated sections are never mixed.

Metadata: the document's provenance comes from data/manuals/source_registry.json (by file name); a
PDF that is not in the registry falls back to the metadata written in its first lines (DOCUMENT CODE:,
REVISION:, EQUIPMENT TYPE:, DOCUMENT TYPE:), so any new manual can still be ingested. Each chunk also
gets a technical topic, fault categories and the value-status labels it contains.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

REGISTRY_NAME = "source_registry.json"
DEFAULT_CHUNK_SIZE = 1000
STATUS_LABELS = ("Published", "ISO (secondary source)", "Textbook formula", "AutoInfra rule", "Illustrative",
                 "Unverified")

# ---------------------------------------------------------------- plain text (kept for compatibility)


def extract_pages_from_pdf(filepath: str | Path) -> List[Dict[str, Any]]:
    """Page-by-page plain text: PyMuPDF -> pypdf -> PyPDF2."""
    filepath = Path(filepath)
    try:
        try:
            import pymupdf as fitz  # PyMuPDF >= 1.24
        except ImportError:
            import fitz  # legacy name
        with fitz.open(filepath) as doc:
            return [{"page_number": i + 1, "text": doc[i].get_text()} for i in range(len(doc))]
    except ImportError:
        pass
    try:
        import pypdf
        reader = pypdf.PdfReader(str(filepath))
    except ImportError:
        import PyPDF2 as pypdf  # type: ignore
        reader = pypdf.PdfReader(str(filepath))
    return [{"page_number": i + 1, "text": p.extract_text() or ""} for i, p in enumerate(reader.pages)]


def detect_document_metadata(first_page_text: str, filename: str) -> Dict[str, Any]:
    """Document title, code and descriptive metadata, read from the document's own first lines.

    Recognised header lines (any order, case-insensitive): "DOCUMENT CODE:", "REVISION:",
    "EQUIPMENT:" / "EQUIPMENT TYPE:", "DOCUMENT TYPE:" / "CATEGORY:". A code of the form OEM-..., STD-...,
    SOP-... or REF-... in the first lines also counts. A document without a code gets one derived from
    its file name, so any new manual can be ingested.
    """
    lines = [line.strip() for line in first_page_text.split("\n") if line.strip()]
    doc_title = lines[0] if lines else filename.replace("_", " ").title()
    fields: Dict[str, str] = {}
    for line in lines[:24]:
        key, sep, value = line.partition(":")
        if sep and value.strip():
            fields.setdefault(key.strip().upper(), value.strip())

    doc_code = fields.get("DOCUMENT CODE")
    if not doc_code:
        for line in lines[:8]:
            match = re.search(r"\b((?:OEM|STD|SOP|REF)-[A-Z0-9\-]+)\b", line)
            if match:
                doc_code = match.group(1)
                break
    if not doc_code:
        doc_code = "DOC-" + re.sub(r"[^A-Z0-9]+", "-", filename.upper()).strip("-")

    prefix = doc_code.split("-", 1)[0]
    category = fields.get("DOCUMENT TYPE") or fields.get("CATEGORY") or {
        "STD": "standard", "OEM": "manufacturer manual", "SOP": "procedure", "REF": "reference"}.get(prefix, "document")
    rev = fields.get("REVISION")
    if not rev:
        m = re.search(r"REV(\d+)$|-R(\d+)$|-(\d{4})$", doc_code)
        rev = next((g for g in m.groups() if g), None) if m else None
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
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    return str(uuid.uuid5(CHUNK_NAMESPACE, f"{document_code}:{chunk_index}:{digest}"))


def split_text_into_chunks(text: str, chunk_size: int = 500, overlap: int = 100) -> List[str]:
    """Plain-text splitter (~chunk_size characters, ~overlap overlap) on sentence boundaries.
    Used only for text without structure, and for a single paragraph longer than a chunk."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]
    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        if end >= len(text):
            chunks.append(text[start:].strip())
            break
        window_start = max(start + 50, end - 60)
        window_end = min(len(text), end + 40)
        matches = list(re.finditer(r"(\. |\.\n|\n\n|\n|; )", text[window_start:window_end]))
        if matches:
            break_pos = window_start + matches[-1].end()
        else:
            space = text.rfind(" ", window_start, end)
            break_pos = space + 1 if space != -1 else end
        piece = text[start:break_pos].strip()
        if piece:
            chunks.append(piece)
        start = max(start + 1, break_pos - overlap)
    return chunks


# ---------------------------------------------------------------- registry

def load_registry(directory: str | Path) -> Dict[str, Dict[str, Any]]:
    """{relative file path: entry} from source_registry.json in ``directory`` (empty if absent)."""
    path = Path(directory) / REGISTRY_NAME
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    ranks = data.get("authority_ranks", {})
    out = {}
    for entry in data.get("documents", []):
        e = dict(entry)
        e.setdefault("authority_rank", ranks.get(e.get("source_type"), 9))
        out[e["file"].replace("\\", "/")] = e
    return out


# ---------------------------------------------------------------- structured extraction

_NUMBERED = re.compile(r"^(\d+(?:\.\d+){0,3})\.?\s+([A-Za-z(].{1,110})$")
_LEADER = re.compile(r"(?:\.\s?){4,}\s*\d+\s*$|^[\s.]*\d+$")


def _line_records(page, margin_frac: float = 0.065) -> List[Dict[str, Any]]:
    h = page.rect.height
    top, bottom = h * margin_frac, h * (1 - margin_frac)
    out = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for bi, line in enumerate(block["lines"]):
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            text = "".join(s["text"] for s in line["spans"]).strip()
            y0, y1 = line["bbox"][1], line["bbox"][3]
            if y1 < top or y0 > bottom:
                continue  # running header / footer zone
            size = max(s["size"] for s in spans)
            bold = all(("bold" in s["font"].lower()) or (s["flags"] & 16) for s in spans)
            out.append({"text": text, "size": round(size, 1), "bold": bold, "bbox": line["bbox"],
                        "block": block["number"], "chars": len(text)})
    return out


def _inside(bbox, rect, pad: float = 1.5) -> bool:
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return rect[0] - pad <= cx <= rect[2] + pad and rect[1] - pad <= cy <= rect[3] + pad


def _table_rows(table) -> List[str]:
    rows = [[re.sub(r"\s+", " ", (c or "")).strip() for c in r] for r in table.extract()]
    rows = [r for r in rows if any(r)]
    if len(rows) < 2:
        return [" | ".join(c for c in r if c) for r in rows]
    header = rows[0]
    out = []
    for r in rows[1:]:
        cells = [f"{h}: {c}" if h else c for h, c in zip(header, r) if c]
        out.append("; ".join(cells))
    return out


def _is_heading(rec: Dict[str, Any], body_size: float) -> Optional[Tuple[str, str]]:
    """(number, title) when the line is a heading, else None."""
    text = rec["text"]
    if len(text) > 120 or _LEADER.search(text):
        return None
    larger = rec["size"] >= body_size + 0.8
    m = _NUMBERED.match(text)
    if m and (rec["bold"] or larger) and not text.rstrip().endswith((".", ",", ";", ":")):
        return m.group(1), m.group(2).strip()
    if (rec["bold"] and (larger or rec["size"] >= body_size - 0.2) and len(text) <= 60
            and re.search(r"[A-Za-z]{3,}", text) and not text.endswith((".", ",", ";", ":"))
            and text[0].isupper()):
        return "", text.strip()
    return None


def extract_structured_units(filepath: str | Path) -> List[Dict[str, Any]]:
    """Ordered units: {"kind": "heading"|"text"|"row", "text", "page", ...} for one PDF."""
    import pymupdf as fitz  # noqa: F401 - required for structured parsing

    units: List[Dict[str, Any]] = []
    with fitz.open(Path(filepath)) as doc:
        pages = []
        for page in doc:
            try:
                tables = page.find_tables().tables
            except Exception:  # pragma: no cover - very old PyMuPDF
                tables = []
            pages.append((page.number + 1, _line_records(page), tables))

        # lines repeated on most pages are running headers/footers the margin rule missed
        n_pages = len(pages)
        repeated = set()
        if n_pages >= 4:
            counts = Counter(r["text"] for _, recs, _ in pages for r in {x["text"]: x for x in recs}.values())
            repeated = {t for t, k in counts.items() if k >= max(3, 0.6 * n_pages) and len(t) < 120}

        sizes = Counter()
        for _, recs, _ in pages:
            for r in recs:
                sizes[r["size"]] += r["chars"]
        body_size = sizes.most_common(1)[0][0] if sizes else 10.0
        # text much smaller than the body is diagram labelling (tables are extracted separately)
        pages = [(n, [r for r in recs if r["size"] > body_size * 0.8], t) for n, recs, t in pages]

        for page_no, recs, tables in pages:
            recs = [r for r in recs if r["text"] not in repeated]
            if sum(1 for r in recs if _LEADER.search(r["text"])) >= 5:
                continue  # table of contents page
            rects = [t.bbox for t in tables]
            items: List[Tuple[float, Dict[str, Any]]] = []
            for t in tables:
                for row in _table_rows(t):
                    items.append((t.bbox[1], {"kind": "row", "text": row, "page": page_no}))
            # tables keep their own order; give each row a tiny offset so they stay in sequence
            items = [(y + i * 1e-3, u) for i, (y, u) in enumerate(items)]
            para: List[str] = []
            para_y, last_block = None, None

            def flush():
                nonlocal para, para_y
                if para:
                    items.append((para_y, {"kind": "text", "text": _join_lines(para), "page": page_no}))
                para, para_y = [], None

            for r in recs:
                if any(_inside(r["bbox"], rect) for rect in rects):
                    continue
                head = _is_heading(r, body_size)
                if head:
                    flush()
                    items.append((r["bbox"][1], {"kind": "heading", "number": head[0], "title": head[1],
                                                 "text": r["text"], "page": page_no, "size": r["size"]}))
                    last_block = None
                    continue
                if last_block is not None and r["block"] != last_block:
                    flush()
                if para_y is None:
                    para_y = r["bbox"][1]
                para.append(r["text"])
                last_block = r["block"]
            flush()
            items.sort(key=lambda t: t[0])
            units.extend(u for _, u in items)
    return units


def _join_lines(lines: List[str]) -> str:
    out = ""
    for ln in lines:
        if not out:
            out = ln
        elif out.endswith("-") and not out.endswith(" -") and ln[:1].islower():
            out = out[:-1] + ln  # re-join a hyphenated word
        else:
            out += " " + ln
    return re.sub(r"\s+", " ", out).strip()


# ---------------------------------------------------------------- metadata taxonomy

TOPICS = (  # first match on the section path wins
    ("document_information", ("about this reference", "how values are labelled", "about this document")),
    ("safety", ("safety", "loto", "lockout", "hazard")),
    ("iso_severity", ("zone", "severity", "alarm", "shutdown", "iso", "classification", "support")),
    ("data_acquisition", ("acquisition", "clipping", "saturation", "sensor installation", "sampling")),
    ("failure_mode", ("failure", "spalling", "damage", "skidding", "contamination-related", "fault identification")),
    ("root_cause_analysis", ("root cause",)),
    ("troubleshooting", ("troubleshoot", "symptom", "diagnostic")),
    ("lubrication", ("lubric", "grease")),
    ("temperature", ("temperature", "overheat")),
    ("vibration_analysis", ("vibration", "fft", "frequenc", "kurtosis", "rms", "peak", "envelope", "spectr",
                            "measure", "acoustic")),
    ("installation", ("mount", "install", "fit", "clearance")),
    ("inspection", ("inspection", "contamination detection", "replacement")),
    ("maintenance", ("maintenance", "corrective", "preventive", "predictive")),
    ("specification", ("specification", "dimension", "technical data", "construction", "component", "overview")),
    ("prognostics", ("prognos", "remaining useful life", "rul", "degradation", "health management")),
    ("glossary", ("glossary",)),
    ("references", ("references", "bibliography")),
)

FAULTS = (
    ("outer_race", ("outer race", "outer ring", "outer raceway", "bpfo")),
    ("inner_race", ("inner race", "inner ring", "bpfi")),
    ("rolling_element", ("roller defect", "rolling element defect", "ball defect", "bsf", "skidding")),
    ("cage", ("cage", "ftf")),
    ("fatigue_spalling", ("spall", "flaking", "rolling-contact fatigue", "fatigue")),
    ("lubrication", ("lubric", "grease", "starvation")),
    ("contamination", ("contamina", "debris", "particle", "ingress")),
    ("overheating", ("overheat", "runs hot", "temperature rise")),
    ("misalignment", ("misalign",)),
    ("unbalance", ("unbalance",)),
    ("looseness", ("looseness",)),
    ("sensor_data_quality", ("clipping", "saturation", "signal loss", "daq", "dropout")),
)


def classify(section_path: str, text: str) -> Tuple[str, List[str]]:
    sp = section_path.lower()
    topic = next((name for name, keys in TOPICS if any(k in sp for k in keys)), None)
    if topic is None:
        low = text.lower()
        topic = next((name for name, keys in TOPICS if any(k in low for k in keys)), "general")
    title_hits = [name for name, keys in FAULTS if any(k in sp for k in keys)]
    if title_hits:
        faults = title_hits
    else:
        low = text.lower()
        counts = [(sum(low.count(k) for k in keys), name) for name, keys in FAULTS]
        faults = [name for n, name in sorted(counts, reverse=True) if n >= 2][:3]
    return topic, faults


def value_labels(text: str) -> List[str]:
    found = [s for s in STATUS_LABELS if s in text]
    for word, label in (("UNVERIFIED:", "Unverified"), ("ILLUSTRATIVE:", "Illustrative")):
        if word in text and label not in found:
            found.append(label)
    return found


def chunk_verification(doc_entry: Optional[Dict[str, Any]], labels: Iterable[str]) -> str:
    labels = set(labels)
    if "Unverified" in labels:
        return "contains_unverified_values"
    if "Illustrative" in labels or "AutoInfra rule" in labels:
        return "contains_illustrative_or_autoinfra_content"
    if doc_entry and doc_entry.get("source_type") == "nasa_research":
        return "published_research"
    return "as_documented"


# ---------------------------------------------------------------- chunking

_REPORT_START = re.compile(r"(?i)^(abstract|summary|introduction)\b")
_BACK_MATTER = re.compile(r"(?i)^(references|bibliography|acknowledge?ments?|report documentation page|nomenclature)\b")


def _clean_heading(title: str) -> bool:
    """False for headings that are really figure labels or OCR noise (mostly non-letters)."""
    t = title.strip()
    letters = sum(ch.isalpha() or ch == " " for ch in t)
    return len(t) >= 3 and letters / len(t) >= 0.75 and re.search(r"[A-Za-z]{4,}", t) is not None


def _report_sections(units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Sections of a research report whose headings are unnumbered (NASA TM/TP, conference papers).

    The cover, report-series boilerplate and title page come before the first Abstract / Summary /
    Introduction heading and are dropped; so are References, Acknowledgments, Nomenclature and the
    report documentation page, which carry no findings and crowd out real passages in retrieval.
    """
    secs: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for u in units:
        if u["kind"] == "heading" and _clean_heading(u["title"]):
            if current is None and not _REPORT_START.match(u["title"]):
                continue
            if current and current["units"] and not current.get("skip"):
                secs.append(current)
            title = u["title"].strip()
            current = {"number": "", "title": title, "path": title, "units": [], "skip": bool(_BACK_MATTER.match(title))}
            continue
        if current is not None and u["text"].strip():
            current["units"].append(u)
    if current and current["units"] and not current.get("skip"):
        secs.append(current)
    return secs


def _sections(units: List[Dict[str, Any]], drop_front_matter: bool) -> List[Dict[str, Any]]:
    """Group units into sections: {"number", "title", "path", "units"}."""
    secs: List[Dict[str, Any]] = []
    stack: List[Tuple[str, str]] = []
    current = {"number": "", "title": "General Information", "path": "General Information", "units": []}
    n_numbered = sum(1 for u in units if u["kind"] == "heading" and u["number"])
    if drop_front_matter and n_numbered < 3:
        starts = [u for u in units if u["kind"] == "heading" and _REPORT_START.match(u["title"])]
        if starts:
            return _report_sections(units)
    seen_numbered = False
    for u in units:
        if u["kind"] == "heading":
            front = drop_front_matter and n_numbered >= 3 and not seen_numbered and not u["number"]
            if front and not re.match(r"(?i)^(abstract|summary)\b", u["title"]):
                if current["units"] and current["title"].lower().startswith(("abstract", "summary")):
                    secs.append(current)
                current = {"number": "", "title": "", "path": "", "units": [], "skip": True}
                continue
            seen_numbered = seen_numbered or bool(u["number"])
            if current["units"] and not current.get("skip"):
                secs.append(current)
            number = u["number"]
            if number:
                depth = number.count(".") + 1
                stack = [s for s in stack if s[0] and s[0].count(".") + 1 < depth]
            else:
                stack = [s for s in stack if s[0]][:1]
            stack.append((number, u["title"]))
            label = f"{number} {u['title']}".strip()
            path = " > ".join(f"{n} {t}".strip() for n, t in stack)
            current = {"number": number, "title": label, "path": path, "units": []}
            continue
        if drop_front_matter and n_numbered >= 3 and not seen_numbered and current["title"] == "General Information":
            continue
        if u["text"].strip():
            current["units"].append(u)
    if current["units"] and not current.get("skip"):
        secs.append(current)
    return secs


def _pack(section: Dict[str, Any], chunk_size: int) -> List[Tuple[str, int, int]]:
    """Split a section's units into (body, first_page, last_page) pieces of <= chunk_size chars."""
    pieces: List[Tuple[str, int, int]] = []
    buf: List[str] = []
    pages: List[int] = []
    size = 0
    head = len(section["title"]) + 1
    units: List[Tuple[str, int]] = []
    for u in section["units"]:
        if len(u["text"]) > chunk_size - head:
            units += [(t, u["page"]) for t in split_text_into_chunks(u["text"], chunk_size - head, 0)]
        else:
            units.append((u["text"], u["page"]))
    import math

    total = sum(len(t) + 1 for t, _ in units)
    limit = chunk_size - head
    target = total / max(1, math.ceil(total / max(1, limit)))  # even pieces, no tiny remainder
    for text, page in units:
        if buf and (size + len(text) + 1 > limit or size >= target):
            pieces.append(("\n".join(buf), pages[0], pages[-1]))
            buf, pages, size = [], [], 0
        buf.append(text)
        pages.append(page)
        size += len(text) + 1
    if buf:
        pieces.append(("\n".join(buf), pages[0], pages[-1]))
    return pieces


def chunk_pdf_document(filepath: str | Path, chunk_size: int = DEFAULT_CHUNK_SIZE, overlap: int = 100,
                       registry_entry: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Section-aware chunks of one PDF with document and chunk metadata.

    ``overlap`` applies only to unstructured text (a document with no detectable headings).
    """
    filepath = Path(filepath)
    if registry_entry is None:
        registry_entry = load_registry(filepath.parent).get(filepath.name)
    pages_text = extract_pages_from_pdf(filepath)
    if not pages_text:
        return []
    meta = detect_document_metadata(pages_text[0]["text"], filepath.stem)
    if registry_entry:
        meta["document_code"] = registry_entry.get("document_code") or meta["document_code"]
        meta["document_title"] = registry_entry.get("document_title") or meta["document_title"]
        meta["equipment_type"] = registry_entry.get("equipment_type") or meta["equipment_type"]
        meta["document_category"] = registry_entry.get("document_type") or meta["document_category"]
    doc_code, doc_title = meta["document_code"], meta["document_title"]

    try:
        units = extract_structured_units(filepath)
    except ImportError:
        units = []
    has_headings = any(u["kind"] == "heading" for u in units)
    if units and has_headings:
        sections = _sections(units, drop_front_matter=True)
        raw = []
        for sec in sections:
            for body, p0, p1 in _pack(sec, chunk_size):
                raw.append((sec, f"{sec['title']}\n{body}" if sec["number"] or sec["title"] else body, p0, p1))
    else:  # unstructured: page-wise text split with overlap (previous behaviour)
        raw = []
        for p in pages_text:
            sec = {"number": "", "title": "General Information", "path": "General Information"}
            for t in split_text_into_chunks(p["text"], chunk_size=min(chunk_size, 500), overlap=overlap):
                raw.append((sec, t, p["page_number"], p["page_number"]))

    reg = registry_entry or {}
    # A piece with almost no prose (a stray figure label or equation fragment) is not evidence.
    raw = [r for r in raw if len(re.findall(r"[A-Za-z]{3,}", r[1])) >= 12]
    out: List[Dict[str, Any]] = []
    for idx, (sec, content, p0, p1) in enumerate(raw):
        topic, faults = classify(sec["path"], content)
        labels = value_labels(content)
        out.append({
            # Deterministic UUIDv5 (document code + index + content hash): re-ingestion is idempotent
            # for both the FAISS metadata and PostgreSQL.
            "chunk_id": deterministic_chunk_id(doc_code, idx, content),
            "chunk_index": idx,
            "document_title": doc_title,
            "document_code": doc_code,
            "section_title": sec["title"][:255],
            "section_path": sec["path"],
            "page_number": p0,
            "page_end": p1,
            "content": content,
            "embed_text": f"{doc_title}. {sec['path']}.\n{content}",
            "token_count": max(1, len(content.split())),
            "source_file": str(reg.get("file") or filepath.name),
            "document_category": meta["document_category"],
            "equipment_type": meta["equipment_type"],
            "revision": meta["revision"],
            # provenance (registry; defaults for an unregistered PDF)
            "source_type": reg.get("source_type", "unregistered_document"),
            "source_name": reg.get("source_name"),
            "document_url": reg.get("document_url"),
            "publication_date": reg.get("publication_date"),
            "bearing_type": reg.get("bearing_type"),
            "authority_rank": int(reg.get("authority_rank", 9)),
            "document_verification_status": reg.get("verification_status", "unregistered"),
            "verification_status": chunk_verification(reg, labels),
            "value_status_labels": labels,
            "technical_topic": topic,
            "fault_category": faults,
            "provenance": reg.get("provenance") or {"source_file": filepath.name},
        })
    return out


def corpus_files(directory: str | Path) -> List[Tuple[Path, Optional[Dict[str, Any]]]]:
    """PDFs to index: every registry entry whose file exists, then unregistered PDFs in the folder."""
    directory = Path(directory)
    registry = load_registry(directory)
    files: List[Tuple[Path, Optional[Dict[str, Any]]]] = []
    seen = set()
    for rel, entry in registry.items():
        p = directory / rel
        if p.exists():
            files.append((p, entry))
            seen.add(p.resolve())
    for p in sorted(directory.glob("*.pdf")):
        if p.resolve() not in seen:
            files.append((p, None))
    return files


def chunk_all_documents(directory: str | Path, chunk_size: int = DEFAULT_CHUNK_SIZE,
                        overlap: int = 100) -> List[Dict[str, Any]]:
    """Chunks of every document in the corpus (registry order, then unregistered PDFs)."""
    total: List[Dict[str, Any]] = []
    for path, entry in corpus_files(directory):
        total.extend(chunk_pdf_document(path, chunk_size=chunk_size, overlap=overlap,
                                        registry_entry=entry if entry is not None else {}))
    return total
