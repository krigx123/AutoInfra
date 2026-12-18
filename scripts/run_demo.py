"""
AutoInfra end-to-end demo.

Picks a late-stage BRG-01 anomaly (by default the last flagged snapshot with usable signal,
2004-02-19 06:02:39 UTC), runs the full incident workflow and prints each stage:

  anomaly -> diagnosis (hypothesis, confidence, evidence) -> retrieved manual evidence
          -> safety / compliance requirement -> deterministic risk score -> RCA report

The report is saved to outputs/demo/ as Markdown and JSON.
Works without PostgreSQL (history falls back to the predictions CSV) and without an LLM key.

Usage:
    python scripts/run_demo.py
    python scripts/run_demo.py --bearing BRG-01 --timestamp "2004-02-19 05:02:39"
    python scripts/run_demo.py --provider openai      # optional guarded LLM narrative
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd  # noqa: E402

from evaluation.common import event_from_row, load_predictions  # noqa: E402

OUT_DIR = REPO_ROOT / "outputs" / "demo"


def pick_event(bearing: str, timestamp: str | None) -> pd.Series:
    df = load_predictions("shared")
    g = df[(df.bearing_id == bearing) & df.is_anomaly]
    if timestamp:
        hit = g[g.timestamp == pd.Timestamp(timestamp)]
        if hit.empty:
            raise SystemExit(f"No flagged snapshot for {bearing} at {timestamp}")
        return hit.iloc[0]
    valid = g[~g.signal_loss].sort_values("timestamp")
    if valid.empty:
        raise SystemExit(f"No flagged snapshot with usable signal for {bearing}")
    return valid.iloc[-1]


def rule(title: str) -> None:
    print(f"\n{title}\n{'-' * len(title)}")


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--bearing", default="BRG-01")
    ap.add_argument("--timestamp", default=None, help="UTC snapshot, e.g. '2004-02-19 06:02:39'")
    ap.add_argument("--provider", default="deterministic", help="deterministic | openai | gemini")
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    args = ap.parse_args(argv)

    from agents.report_render import render_report_markdown, report_to_dict
    from services.agent_service import AgentOrchestrator

    row = pick_event(args.bearing, args.timestamp)
    event = event_from_row(row)
    rule("1. Anomaly")
    print(f"{event.component_id} at {event.timestamp}: reconstruction error {event.reconstruction_error:.4g} "
          f"vs threshold {event.anomaly_threshold:.4g} ({event.reconstruction_error / event.anomaly_threshold:.1f}x), "
          f"RMS {event.telemetry.get('rms', 0):.4f} g, excess kurtosis {event.telemetry.get('kurtosis', 0):.3f}, "
          f"clipping={event.clipping_flag}")

    t0 = time.perf_counter()
    report = AgentOrchestrator(provider_name=args.provider).generate_incident_report(event)
    elapsed = time.perf_counter() - t0

    d = report.diagnosis
    rule("2. Diagnosis")
    print(f"{d.fault_hypothesis}\nconfidence {d.confidence:.2f}  "
          + ", ".join(f"{k}={v:.2f}" for k, v in d.confidence_breakdown.items()))
    for e in d.evidence:
        src = f"{e.document_code} p.{e.page_number}" if e.source_type == "document" else e.reference
        print(f"  - {e.claim}  [{src}]")

    rule("3. Retrieved manual evidence")
    for c in report.citations:
        if c.source_type == "document":
            print(f"  - {c.document_code} p.{c.page_number} (chunk {c.reference[:8]}): {c.claim}")

    rule("4. Safety / compliance requirement")
    for item in report.compliance_checklist:
        print(f"  - {item['item']}: {item['status']}\n    {item['directive']}\n    source: {item.get('citation')}")

    r = report.risk_assessment
    rule("5. Risk (deterministic; an LLM may explain it but never sets it)")
    print(f"{r.score:.1f}/100 {r.level}  data quality: {r.data_quality}")
    for f in sorted(r.factors, key=lambda x: -x.contribution):
        print(f"  {f.name:<12} {f.contribution:5.1f} pts  {f.explanation}")

    rca = report.root_cause_analysis or {}
    rule("6. Root cause analysis")
    for s in rca.get("probable_root_cause", []):
        print(f"  - {s['statement']}  [{s['citation']}]")

    args.out.mkdir(parents=True, exist_ok=True)
    stem = f"incident_{event.component_id}_{pd.Timestamp(row['timestamp']):%Y%m%dT%H%M%S}"
    md_path, json_path = args.out / f"{stem}.md", args.out / f"{stem}.json"
    md_path.write_text(render_report_markdown(report), encoding="utf-8")
    json_path.write_text(json.dumps(report_to_dict(report), indent=2, default=str), encoding="utf-8")
    rule("7. Report saved")
    def show(p: Path) -> str:
        return str(p.relative_to(REPO_ROOT)) if p.is_relative_to(REPO_ROOT) else str(p)

    print(f"{show(md_path)}\n{show(json_path)}\n"
          f"workflow time {elapsed * 1000:.0f} ms, {len(report.citations)} citations, "
          f"narrative by {report.telemetry_evidence.get('agent_provider', 'deterministic')}")
    return {"markdown": str(md_path), "json": str(json_path), "score": r.score, "level": r.level,
            "fault_code": d.fault_code, "confidence": d.confidence}


if __name__ == "__main__":
    main()
