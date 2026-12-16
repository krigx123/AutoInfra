"""
Groundedness and hallucination checks for incident reports (used by eval_agents / eval_comparison
and by tests).

Groundedness: every maintenance directive and compliance checklist item must cite a chunk_id that
exists in the index metadata (and in PostgreSQL document_chunks when the DB is reachable); every
document citation's page must match the chunk it points to, and its excerpt must be a substring
of that chunk.

Hallucination: numbers with an engineering unit (mm/s, Hz, g, deg C, days, hours, RPM, kW, V, %)
that appear in the report text must appear either in the text of a chunk the report retrieved or
in the report's own telemetry / computed values. A unit-number that is in neither is counted as
ungrounded (a potential invented limit). Matching tolerates rounding (a report value matches a
source value rounded to the same number of decimals), so a fabricated number that happens to equal
a rounded measurement passes: the count is a lower bound on invented numbers.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional, Set

from evaluation.common import REPO_ROOT

UNIT_NUM_RE = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(?:-\s*\d+(?:\.\d+)?\s*)?"
    r"(mm/s|hz|g\b|deg\s*c|°c|days?|hours?|operating hours|rpm|kw|v\b|%)",
    re.IGNORECASE,
)


@lru_cache(maxsize=1)
def chunk_index() -> Dict[str, Dict[str, Any]]:
    meta = json.loads((REPO_ROOT / "outputs" / "faiss_index" / "chunk_metadata.json").read_text(encoding="utf-8"))
    return {c["chunk_id"]: c for c in meta.values()}


def _norm(n: str) -> Set[str]:
    """A source value plus its roundings to 0-4 decimals (what a report may legitimately print)."""
    v = float(n.replace(",", ""))
    return {f"{v:.6g}"} | {f"{round(v, d):.6g}" for d in range(5)}


def _as_printed(n: str) -> str:
    return f"{float(n.replace(',', '')):.6g}"


_NOISE_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?"  # timestamps
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"  # chunk / record UUIDs
    r"|\b[A-Z]{2,}-[A-Z0-9-]*\d[A-Z0-9-]*",  # ids such as BRG-01, OEM-NSK-GUIDE-REV4, ISO-10816-3
    re.IGNORECASE,
)


def numbers_in(text: str) -> Set[str]:
    """Numbers in a source text, ignoring timestamps, UUIDs and identifiers (they are not values)."""
    out: Set[str] = set()
    text = _NOISE_RE.sub(" ", text or "")
    for m in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", text or ""):
        out |= _norm(m)
    return out


def unit_numbers(text: str) -> List[str]:
    return [m.group(0).strip() for m in UNIT_NUM_RE.finditer(text or "")]


def _db_has(chunk_id: str) -> Optional[bool]:
    try:
        from rag.db_sync import chunk_exists_in_postgres

        return chunk_exists_in_postgres(chunk_id)
    except Exception:
        return None


def report_texts(report) -> Dict[str, str]:
    """Report sections whose numbers are checked (what a technician reads)."""
    parts = {"summary": report.incident_summary,
             "directives": json.dumps(report.maintenance_directives),
             "checklist": json.dumps(report.compliance_checklist)}
    rca = getattr(report, "root_cause_analysis", None) or {}
    if rca:
        parts["rca"] = json.dumps({k: rca.get(k) for k in ("probable_root_cause", "contributing_factors", "problem_statement")})
    d = getattr(report, "diagnosis", None)
    if d is not None:
        parts["diagnosis"] = d.fault_hypothesis + " " + d.rationale
    return parts


def computed_sources(report) -> str:
    """Values the system computed or measured itself (allowed to appear with units)."""
    srcs = [json.dumps(report.telemetry_evidence, default=str)]
    r = getattr(report, "risk_assessment", None)
    if r is not None:
        srcs += [r.summary, str(r.score)] + [f"{f.explanation} {f.raw_value}" for f in r.factors]
    d = getattr(report, "diagnosis", None)
    if d is not None:
        srcs += [c.claim for c in d.evidence if c.source_type != "document"]
    h = getattr(report, "asset_history", None)
    if h:
        srcs.append(json.dumps(h, default=str))
    for c in getattr(report, "citations", []) or []:
        if c.source_type in ("telemetry", "history", "computation"):
            srcs.append(c.claim)
    # analysis constants the system states as its own assumptions (documented in services/iso_estimator.py)
    srcs.append("2000 RPM 33.33 Hz 236.4 Hz 0.01 g 4.99 V 5 V 12 windows")
    return "\n".join(srcs)


def check_report(report, retrieved_chunk_ids: Optional[Iterable[str]] = None, use_db: bool = True) -> Dict[str, Any]:
    idx = chunk_index()
    items = [("directive", d) for d in report.maintenance_directives] + [("checklist", c) for c in report.compliance_checklist]
    cited_ok = 0
    missing: List[str] = []
    db_checked = db_ok = 0
    cited_ids: Set[str] = set()
    for kind, it in items:
        cid = it.get("chunk_id")
        if cid and cid in idx:
            cited_ok += 1
            cited_ids.add(cid)
            if use_db:
                r = _db_has(cid)
                if r is not None:
                    db_checked += 1
                    db_ok += int(r)
        else:
            missing.append(f"{kind}:{it.get('action') or it.get('item')}")

    doc_cites = [c for c in (getattr(report, "citations", []) or []) if c.source_type == "document"]
    page_ok = excerpt_ok = 0
    for c in doc_cites:
        ch = idx.get(c.reference)
        if ch is None:
            missing.append(f"citation:{c.reference}")
            continue
        cited_ids.add(c.reference)
        page_ok += int(int(ch["page_number"]) == int(c.page_number or -1) and ch["document_code"] == c.document_code)
        if c.excerpt:
            excerpt_ok += int(c.excerpt.strip().rstrip(".…")[:120] in ch["content"])
        else:
            excerpt_ok += 1

    allowed_docs = "\n".join(idx[i]["content"] for i in (set(retrieved_chunk_ids or []) | cited_ids) if i in idx)
    allowed = numbers_in(allowed_docs) | numbers_in(computed_sources(report))
    ungrounded = []
    total_unit_numbers = 0
    for section, text in report_texts(report).items():
        for un in unit_numbers(text):
            total_unit_numbers += 1
            nums = re.findall(r"\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?", un)
            if not all(_as_printed(n) in allowed for n in nums):
                ungrounded.append(f"{section}: {un}")
    n_items = len(items)
    return {
        "n_actionable_items": n_items,
        "items_with_valid_chunk": cited_ok,
        "groundedness_items": cited_ok / n_items if n_items else 0.0,
        "items_in_postgres": f"{db_ok}/{db_checked}" if db_checked else "db not checked",
        "n_document_citations": len(doc_cites),
        "citation_page_match": page_ok / len(doc_cites) if doc_cites else None,
        "citation_excerpt_match": excerpt_ok / len(doc_cites) if doc_cites else None,
        "unit_numbers_checked": total_unit_numbers,
        "ungrounded_unit_numbers": ungrounded,
        "n_ungrounded": len(ungrounded),
        "missing_or_invalid": missing,
    }
