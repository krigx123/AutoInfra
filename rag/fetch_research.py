"""
Download the curated NASA technical reports for the RAG knowledge base and record their provenance.

    python -m rag.fetch_research            # fetch metadata + PDFs, update the registry
    python -m rag.fetch_research --check    # list what is registered / downloaded, no network
    python -m rag.ingest_docs               # then re-index

What it does
------------
* The list below (CURATED) names NASA Technical Reports Server (NTRS) records chosen because they are
  about rolling-element bearing damage detection, bearing life and removal causes, vibration-based
  bearing monitoring, lubricant degradation or remaining useful life. Every other field (title,
  authors, dates, report numbers, centre, document type, copyright determination, download link) is
  read from the NTRS API at run time, never typed in by hand.
* A record is kept only if NTRS marks it PUBLIC distribution with a public-use copyright
  determination, has a PDF, and its title or abstract mentions bearings (a relevance guard against a
  wrong id).
* PDFs go to data/manuals/research/ (git-ignored: they are re-downloadable public documents);
  the provenance goes into data/manuals/source_registry.json with source_type "nasa_research", which
  the retriever ranks after manufacturer, standards and engineering references.

These are research reports. They describe what particular experiments found; they are not
manufacturer maintenance instructions and their numbers are not industrial limits. The registry and
every chunk carry that label (verification_status) so the retriever and the answer prompt can say so.

No NASA data set is downloaded or used here (documents only).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
MANUALS_DIR = ROOT / "data" / "manuals"
RESEARCH_DIR = MANUALS_DIR / "research"
REGISTRY = MANUALS_DIR / "source_registry.json"
NTRS = "https://ntrs.nasa.gov"

# NTRS id -> why it is in the AutoInfra knowledge base. Chosen from NTRS searches for bearing fault
# diagnosis, bearing damage detection, bearing life, oil debris and grease degradation (Dec 2026).
# Considered and left out: 20090028815 (CPLE vibration analysis; the NTRS PDF is a scan whose text
# layer is too garbled to cite), 19930016776 and 20030005420 (turbopump / railroad specific).
CURATED: Dict[str, str] = {
    "20170009563": "Causes for removing rolling bearings from service (fatigue is a small share); service-life reasoning for root cause analysis.",
    "20160013905": "Rolling-bearing life prediction theory (Lundberg-Palmgren, Ioannides-Harris, Zaretsky) and how life factors are applied.",
    "20040191330": "Detecting rolling-element bearing fatigue damage by fusing vibration and oil-debris features (OH-58 transmission tests).",
    "20060045866": "Tapered roller bearing damage detection with vibration and oil-debris decision fusion.",
    "20110023753": "Using oil-debris monitoring of bearing fatigue damage to estimate remaining useful life (UH-60 tail gearbox bearings).",
    "20050207437": "NASA Glenn bearing prognostic test rig: failure progression of rolling element bearings and sensor evaluation.",
    "20150002701": "Accelerated testing of grease degradation and loss of lubrication in aviation rolling bearings.",
}

PUBLIC_USE = {"GOV_PUBLIC_USE_PERMITTED", "PUBLIC_USE_PERMITTED"}
RESEARCH_NOTE = ("NASA research report: findings are from the specific tests described and are not "
                 "manufacturer instructions or industrial alarm limits.")


def _get(url: str, timeout: int = 90) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "autoinfra-rag-fetch/1.0", "Accept": "application/json, application/pdf"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception:  # noqa: BLE001 - retried, then re-raised
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def _report_code(rec: Dict[str, Any]) -> str:
    """A readable document code: the NASA/TM-... style number if NTRS has one, else NTRS-<id>."""
    nums = list(rec.get("reportNumbers") or []) + list(rec.get("otherReportNumbers") or [])
    nums = [re.sub(r"^Report Number:\s*", "", n).strip() for n in nums]
    for n in nums:
        if n.upper().startswith("NASA/"):
            return re.sub(r"[^A-Za-z0-9]+", "-", n).strip("-").upper()
    return f"NTRS-{rec['id']}"


def _relevant(rec: Dict[str, Any]) -> bool:
    text = f"{rec.get('title', '')} {rec.get('abstract', '')}".lower()
    return "bearing" in text


def registry_entry(rec: Dict[str, Any], reason: str, pdf_name: str, downloaded: str) -> Dict[str, Any]:
    authors = [a["meta"]["author"]["name"] for a in sorted(rec.get("authorAffiliations") or [], key=lambda a: a.get("sequence", 0))
               if a.get("meta", {}).get("author", {}).get("name")]
    pubs = rec.get("publications") or [{}]
    pub_date = (pubs[0].get("publicationDate") or rec.get("submittedDate") or "")[:10] or None
    numbers = [re.sub(r"^Report Number:\s*", "", n).strip() for n in (rec.get("reportNumbers") or []) + (rec.get("otherReportNumbers") or [])]
    numbers = list(dict.fromkeys(numbers))
    copyright_type = (rec.get("copyright") or {}).get("determinationType")
    return {
        "file": f"research/{pdf_name}",
        "document_code": _report_code(rec),
        "document_title": rec["title"].strip(),
        "source_type": "nasa_research",
        "source_name": f"NASA {rec.get('center', {}).get('name') or 'Technical Reports Server'}".strip(),
        "document_type": rec.get("stiTypeDetails") or rec.get("stiType"),
        "publication_date": pub_date,
        "document_url": f"{NTRS}/citations/{rec['id']}",
        "equipment_type": "rolling element bearings",
        "bearing_type": "rolling element bearings (research test articles; not the IMS rig)",
        "verification_status": "Research finding",
        "provenance": {
            "authors": authors,
            "ntrs_id": str(rec["id"]),
            "report_numbers": numbers,
            "source_organization": "National Aeronautics and Space Administration (NASA)",
            "nasa_center": rec.get("center", {}).get("name"),
            "pdf_url": f"{NTRS}/api/citations/{rec['id']}/downloads/{pdf_name}",
            "downloaded_on": downloaded,
            "distribution": rec.get("distribution"),
            "copyright_determination": copyright_type,
            "license": ("NTRS copyright determination: %s (public use permitted). Cite the authors and report "
                        "number when quoting." % copyright_type),
            "why_included": reason,
            "note": RESEARCH_NOTE,
        },
    }


def fetch(ids: Optional[List[str]] = None, out_dir: Path = RESEARCH_DIR, registry_path: Path = REGISTRY) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    by_file = {d["file"]: d for d in registry["documents"]}
    report = {"added": [], "updated": [], "skipped": []}
    for ntrs_id in ids or list(CURATED):
        reason = CURATED.get(ntrs_id, "Added on request.")
        try:
            rec = json.loads(_get(f"{NTRS}/api/citations/{ntrs_id}"))
        except Exception as exc:  # noqa: BLE001
            report["skipped"].append({"id": ntrs_id, "reason": f"metadata request failed: {exc}"})
            continue
        pdfs = [d for d in rec.get("downloads") or [] if (d.get("links") or {}).get("pdf")]
        copyright_type = (rec.get("copyright") or {}).get("determinationType")
        why_not = None
        if rec.get("distribution") != "PUBLIC":
            why_not = f"distribution is {rec.get('distribution')}"
        elif copyright_type not in PUBLIC_USE:
            why_not = f"copyright determination {copyright_type} is not public use"
        elif not pdfs:
            why_not = "no PDF on NTRS"
        elif not _relevant(rec):
            why_not = "title/abstract do not mention bearings"
        if why_not:
            report["skipped"].append({"id": ntrs_id, "title": rec.get("title"), "reason": why_not})
            continue
        pdf_name = f"{ntrs_id}.pdf"
        target = out_dir / pdf_name
        if not target.exists():
            data = _get(NTRS + pdfs[0]["links"]["pdf"], timeout=300)
            if not data.startswith(b"%PDF"):
                report["skipped"].append({"id": ntrs_id, "title": rec.get("title"), "reason": "download was not a PDF"})
                continue
            target.write_bytes(data)
            downloaded = today
        else:
            old = by_file.get(f"research/{pdf_name}", {})
            downloaded = old.get("provenance", {}).get("downloaded_on", today)
        entry = registry_entry(rec, reason, pdf_name, downloaded)
        key = "updated" if entry["file"] in by_file else "added"
        by_file[entry["file"]] = entry
        report[key].append({"id": ntrs_id, "code": entry["document_code"], "title": entry["document_title"],
                            "bytes": target.stat().st_size})
    registry["documents"] = [d for d in by_file.values()]
    registry_path.write_text(json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def check(registry_path: Path = REGISTRY) -> List[Dict[str, Any]]:
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    rows = []
    for d in registry["documents"]:
        rows.append({"code": d["document_code"], "source_type": d["source_type"], "file": d["file"],
                     "present": (MANUALS_DIR / d["file"]).exists()})
    return rows


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="list registry entries and whether each file is present")
    ap.add_argument("--id", action="append", help="fetch only this NTRS id (repeatable)")
    args = ap.parse_args(argv)
    if args.check:
        for row in check():
            print(f"{'ok ' if row['present'] else '-- '} {row['source_type']:<22} {row['code']:<28} {row['file']}")
        return 0
    rep = fetch(args.id)
    for k in ("added", "updated"):
        for r in rep[k]:
            print(f"[{k}] {r['code']}: {r['title']} ({r['bytes'] / 1e6:.1f} MB)")
    for r in rep["skipped"]:
        print(f"[skipped] {r['id']}: {r['reason']}")
    print("Now run: python -m rag.ingest_docs")
    return 0 if not rep["skipped"] else 1


if __name__ == "__main__":
    sys.exit(main())
