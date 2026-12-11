"""
Phase 6 / Agent evaluation: groundedness, hallucination and end-to-end latency of the LangGraph
incident workflow on a fixed, reproducible set of stored events.

Event set (from the shared-AE predictions, test split, flagged snapshots):
  for each bearing: earliest, middle and latest flagged snapshot with usable signal;
  plus BRG-01's first DAQ clipping snapshot and its final (signal-loss) snapshot.
Checks per report (see evaluation/grounding.py):
  * every directive / checklist item cites a chunk that exists (index + PostgreSQL if reachable),
  * document citations point to the right page and quote their chunk,
  * unit-bearing numbers (mm/s, Hz, deg C, days, ...) appear in retrieved text or in the system's
    own measurements/calculations (otherwise counted as ungrounded),
  * per-node and total latency from the workflow trace.
No LLM key is used here: the deterministic narrative is evaluated. (With a key set and
AUTOINFRA_AGENT_PROVIDER=openai|gemini, the guarded LLM summary is evaluated instead.)

Outputs: outputs/evaluation_phase6/agents/*.csv|json|png
Run:     python -m evaluation.eval_agents
"""

from __future__ import annotations

import time
from typing import List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from evaluation.common import event_from_row, load_predictions, out_dir, run_metadata, write_json  # noqa: E402
from evaluation.grounding import check_report  # noqa: E402


def select_events(df: pd.DataFrame) -> pd.DataFrame:
    t = df[(df.split == "test") & df.is_anomaly]
    picks: List[pd.Series] = []
    for b, g in t.groupby("bearing_id"):
        v = g[~g.signal_loss].sort_values("timestamp")
        for i in sorted({0, len(v) // 2, len(v) - 1}):
            picks.append(v.iloc[i].assign(case=f"{b} flagged #{i + 1}/{len(v)}") if hasattr(v.iloc[i], "assign") else v.iloc[i])
    b1 = t[t.bearing_id == "BRG-01"].sort_values("timestamp")
    clip = b1[b1.clipping_flag]
    if len(clip):
        picks.append(clip.iloc[0])
    sl = b1[b1.signal_loss]
    if len(sl):
        picks.append(sl.iloc[-1])
    out = pd.DataFrame(picks).drop_duplicates(subset=["bearing_id", "timestamp"]).reset_index(drop=True)
    return out


def case_label(r: pd.Series) -> str:
    tags = []
    if r.signal_loss:
        tags.append("signal loss")
    if r.clipping_flag:
        tags.append("clipping")
    return f"{r.bearing_id} {pd.Timestamp(r.timestamp):%m-%d %H:%M}" + (f" ({', '.join(tags)})" if tags else "")


def main() -> None:
    from agents.graph import IncidentWorkflow

    od = out_dir("agents")
    df = load_predictions("shared")
    events = select_events(df)
    wf = IncidentWorkflow()
    rows, node_rows = [], []
    for _, r in events.iterrows():
        ev = event_from_row(r)
        t0 = time.perf_counter()
        rep = wf.run(ev)
        total_ms = (time.perf_counter() - t0) * 1000
        retrieved = [c.reference for c in rep.citations if c.source_type == "document"]
        g = check_report(rep, retrieved)
        rows.append({"case": case_label(r), "bearing_id": r.bearing_id, "timestamp": r.timestamp,
                     "diagnosis": rep.diagnosis.fault_code if rep.diagnosis else None,
                     "confidence": rep.diagnosis.confidence if rep.diagnosis else None,
                     "risk_score": rep.risk_assessment.score if rep.risk_assessment else None,
                     "risk_level": rep.risk_assessment.level if rep.risk_assessment else None,
                     "n_citations": len(rep.citations), "latency_ms": round(total_ms, 1),
                     **{k: v for k, v in g.items() if k not in ("ungrounded_unit_numbers", "missing_or_invalid")},
                     "ungrounded_examples": "; ".join(g["ungrounded_unit_numbers"][:5]),
                     "missing_or_invalid": "; ".join(g["missing_or_invalid"])})
        for step in rep.workflow_trace:
            node_rows.append({"case": case_label(r), "node": step.get("node"), "ms": step.get("ms")})

    res = pd.DataFrame(rows)
    res.to_csv(od / "agent_groundedness.csv", index=False)
    nodes = pd.DataFrame(node_rows)
    nodes.to_csv(od / "agent_node_latency.csv", index=False)
    summary = {
        "n_reports": len(res),
        "groundedness_items_mean": round(float(res.groundedness_items.mean()), 4),
        "items_total": int(res.n_actionable_items.sum()),
        "items_with_valid_chunk": int(res.items_with_valid_chunk.sum()),
        "citation_page_match_mean": round(float(res.citation_page_match.dropna().mean()), 4),
        "citation_excerpt_match_mean": round(float(res.citation_excerpt_match.dropna().mean()), 4),
        "unit_numbers_checked": int(res.unit_numbers_checked.sum()),
        "ungrounded_unit_numbers_total": int(res.n_ungrounded.sum()),
        "reports_with_ungrounded": int((res.n_ungrounded > 0).sum()),
        "latency_ms_cold_first_report": float(res.latency_ms.iloc[0]),
        "latency_ms_median": round(float(res.latency_ms.median()), 1),
        "latency_ms_median_warm": round(float(res.latency_ms.iloc[1:].median()), 1),
        "latency_ms_max": round(float(res.latency_ms.max()), 1),
        "node_latency_ms_median": {k: float(v) for k, v in nodes.groupby("node")["ms"].median().round(2).items()} if len(nodes) else {},
    }
    write_json(od / "agent_summary.json", {"summary": summary, "run": run_metadata()})

    if len(nodes):
        med = nodes.groupby("node", sort=False)["ms"].median()
        fig, ax = plt.subplots(figsize=(7, 3.5))
        ax.barh(med.index[::-1], med.values[::-1], color="#6F9FD8")
        ax.set_xlabel("median ms per report"); ax.set_title(f"Workflow node latency ({len(res)} reports)")
        fig.tight_layout(); fig.savefig(od / "agent_node_latency.png", dpi=130); plt.close(fig)

    pd.set_option("display.width", 220)
    print(res[["case", "diagnosis", "confidence", "risk_score", "groundedness_items", "citation_page_match",
               "citation_excerpt_match", "unit_numbers_checked", "n_ungrounded", "latency_ms"]].to_string(index=False))
    print(summary)
    bad = res[res.n_ungrounded > 0]
    if len(bad):
        print(bad[["case", "ungrounded_examples"]].to_string(index=False))


if __name__ == "__main__":
    main()
