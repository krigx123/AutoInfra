"""
Phase 6 / Comparison: what does each layer add?

The brief asks for LLM-only vs LLM+RAG vs full AutoInfra. No LLM API key was available in the
overnight run, so the default run compares the *deterministic* counterparts, on the same inputs:

  A. template (no RAG)  - anomaly interpretation + a fixed report template; no retrieval, no
                          diagnosis/history/risk. Stand-in for "LLM-only" (an answer with no evidence).
  B. RAG                - the original 4-agent sequential pipeline (interpretation + maintenance RAG +
                          compliance RAG + report): AgentOrchestrator.generate_incident_report_legacy.
  C. full AutoInfra     - LangGraph workflow: diagnosis + asset history + RAG + ISO estimate +
                          deterministic risk + RCA + citations.

Part 1  incident reports on the evaluation event set (evaluation/eval_agents.select_events):
        report elements present, groundedness, ungrounded unit numbers, latency.
Part 2  escalation quality over every test snapshot (signal loss excluded) against the ML proxy
        labels (last K=100 BRG-01 snapshots faulty, other bearings healthy):
        A/B escalate when the interpretation severity is CRITICAL (error >= 3x threshold);
        C escalates when the risk level is HIGH or CRITICAL.
Part 3  question answering on evaluation/rag_questions.json (keyword recall of the expected facts):
        extractive RAG (top-1 / top-3 chunk text) always; LLM-only and LLM+RAG only when
        OPENAI_API_KEY or GEMINI_API_KEY is set (otherwise recorded as "not run: no API key").

Outputs: outputs/evaluation_phase6/comparison/*.csv|json|png
Run:     python -m evaluation.eval_comparison
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from evaluation.common import REPO_ROOT, event_from_row, load_predictions, out_dir, run_metadata, write_json  # noqa: E402
from evaluation.eval_agents import case_label, select_events  # noqa: E402
from evaluation.eval_ml import proxy_sets  # noqa: E402
from evaluation.grounding import check_report, unit_numbers  # noqa: E402

K_PROXY = 100


def _elements(rep) -> Dict[str, bool]:
    ev = rep.telemetry_evidence or {}
    iso_p3 = any("ISO" in (c.get("citation") or "") and "Page 3" in (c.get("citation") or "")
                 for c in rep.compliance_checklist)
    return {
        "diagnosis_with_confidence": rep.diagnosis is not None,
        "iso_zone_from_acceleration": "iso_label" in ev,
        "cited_safety_requirement": iso_p3,
        "risk_score": rep.risk_assessment is not None,
        "asset_history": bool(getattr(rep, "asset_history", None)),
        "root_cause_analysis": bool(getattr(rep, "root_cause_analysis", None)),
        "source_list": bool(getattr(rep, "citations", None)),
    }


def part1_reports(events: pd.DataFrame) -> pd.DataFrame:
    from agents.graph import IncidentWorkflow
    from agents.interpretation_agent import AnomalyInterpretationAgent
    from services.agent_service import AgentOrchestrator

    interp = AnomalyInterpretationAgent()
    orch = AgentOrchestrator(provider_name="deterministic")
    wf = IncidentWorkflow(provider_name="deterministic")
    rows: List[Dict[str, Any]] = []
    for _, r in events.iterrows():
        ev = event_from_row(r)
        # A. template, no retrieval
        t0 = time.perf_counter()
        out = interp.execute({"reconstruction_error": ev.reconstruction_error, "threshold": ev.anomaly_threshold,
                              "feature_errors": ev.feature_errors, "clipping_flag": ev.clipping_flag,
                              "component_id": ev.component_id})
        template_text = (f"{ev.component_id}: {out['severity_classification']}. Inspect the bearing according to "
                         f"plant procedure and escalate if the condition persists.")
        lat_a = (time.perf_counter() - t0) * 1000
        rows.append({"case": case_label(r), "variant": "A template (no RAG)", "latency_ms": lat_a,
                     "n_actionable_items": 1, "groundedness_items": 0.0, "n_document_citations": 0,
                     "n_ungrounded": 0, "unit_numbers_checked": len(unit_numbers(template_text)),
                     "diagnosis_with_confidence": False, "iso_zone_from_acceleration": False,
                     "cited_safety_requirement": False, "risk_score": False, "asset_history": False,
                     "root_cause_analysis": False, "source_list": False})
        # B. RAG (legacy 4-agent pipeline) and C. full workflow
        for name, fn in (("B RAG", orch.generate_incident_report_legacy), ("C full AutoInfra", wf.run)):
            t0 = time.perf_counter()
            rep = fn(ev)
            lat = (time.perf_counter() - t0) * 1000
            g = check_report(rep, use_db=False)
            rows.append({"case": case_label(r), "variant": name, "latency_ms": lat,
                         "n_actionable_items": g["n_actionable_items"], "groundedness_items": g["groundedness_items"],
                         "n_document_citations": g["n_document_citations"], "n_ungrounded": g["n_ungrounded"],
                         "unit_numbers_checked": g["unit_numbers_checked"], **_elements(rep)})
    return pd.DataFrame(rows)


def part2_escalation() -> pd.DataFrame:
    from risk.risk_engine import risk_trend
    from services.history_service import load_series

    df = load_predictions("shared")
    labelled = proxy_sets(df, K_PROXY, strict=False, keep_signal_loss=False)
    labelled["ratio"] = labelled.reconstruction_error / labelled.selected_threshold
    labelled["escalate_A_B"] = labelled.ratio >= 3.0
    risk = []
    for b in sorted(df.bearing_id.unique()):
        series, source = load_series(b)
        t = risk_trend(b, step=1, series=series)
        t["bearing_id"] = b
        risk.append(t)
    risk = pd.concat(risk)
    risk["timestamp"] = pd.to_datetime(risk["timestamp"]).dt.tz_localize(None)
    labelled = labelled.merge(risk[["bearing_id", "timestamp", "score", "level"]], on=["bearing_id", "timestamp"], how="left")
    labelled["escalate_C"] = labelled.level.isin(["HIGH", "CRITICAL"])
    rows = []
    for name, col in (("A template / B RAG (severity >= 3x threshold)", "escalate_A_B"),
                      ("C full AutoInfra (risk HIGH or CRITICAL)", "escalate_C"),
                      ("model alarm only (error > threshold)", "is_anomaly")):
        y, p = labelled.label.astype(bool), labelled[col].astype(bool)
        tp, fp, fn = int((y & p).sum()), int((~y & p).sum()), int((y & ~p).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        ctrl = labelled[labelled.bearing_id != "BRG-01"]
        rows.append({"escalation_rule": name, "tp": tp, "fp": fp, "fn": fn, "precision": prec, "recall": rec,
                     "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0,
                     "fpr_controls": float(ctrl[col].mean()), "n_scored": len(labelled),
                     "unmatched_risk_rows": int(labelled.level.isna().sum())})
    return pd.DataFrame(rows)


def part3_questions() -> pd.DataFrame:
    from agents.provider import llm_complete
    from services.rag_service import get_rag_engine

    qs = json.loads((REPO_ROOT / "evaluation" / "rag_questions.json").read_text(encoding="utf-8"))["questions"]
    eng = get_rag_engine()
    probe = llm_complete("Reply with OK.", max_tokens=5)
    rows = []
    for q in qs:
        kws = [k.lower() for k in q["answer_keywords"]]
        hits = eng.query_knowledge_base(q["question"], top_k=3, min_similarity=-1)
        ctx = "\n\n".join(f"[{h.document_code} p.{h.page_number}] {h.content}" for h in hits)

        def score(text):
            if text is None:
                return None
            return sum(k in text.lower() for k in kws) / len(kws)

        row = {"id": q["id"], "extractive_rag_top1": score(hits[0].content if hits else ""),
               "extractive_rag_top3": score(" ".join(h.content for h in hits))}
        if probe is not None:
            only = llm_complete(f"Answer briefly from your own knowledge.\nQuestion: {q['question']}")
            rag = llm_complete("Answer briefly using ONLY the context; cite [document p.page]. If the context does "
                               f"not contain the answer, say so.\nContext:\n{ctx}\n\nQuestion: {q['question']}")
            row.update({"llm_only": score(only), "llm_rag": score(rag), "llm_only_text": only, "llm_rag_text": rag})
        else:
            row.update({"llm_only": None, "llm_rag": None})
        rows.append(row)
    return pd.DataFrame(rows)


def main() -> None:
    od = out_dir("comparison")
    events = select_events(load_predictions("shared"))

    p1 = part1_reports(events)
    p1.round(3).to_csv(od / "report_variants_per_event.csv", index=False)
    elem_cols = ["diagnosis_with_confidence", "iso_zone_from_acceleration", "cited_safety_requirement", "risk_score",
                 "asset_history", "root_cause_analysis", "source_list"]
    agg = p1.groupby("variant").agg(
        reports=("case", "count"), latency_ms_median=("latency_ms", "median"),
        actionable_items_mean=("n_actionable_items", "mean"), groundedness_items_mean=("groundedness_items", "mean"),
        document_citations_mean=("n_document_citations", "mean"), ungrounded_unit_numbers=("n_ungrounded", "sum"),
        **{c: (c, "mean") for c in elem_cols}).round(3)
    agg.to_csv(od / "report_variants_summary.csv")

    p2 = part2_escalation()
    p2.round(4).to_csv(od / "escalation_vs_proxy_labels.csv", index=False)

    p3 = part3_questions()
    p3.to_csv(od / "qa_keyword_recall.csv", index=False)
    llm_ran = p3["llm_only"].notna().any()
    qa = {"extractive_rag_top1": float(p3.extractive_rag_top1.mean()), "extractive_rag_top3": float(p3.extractive_rag_top3.mean()),
          "llm_only": float(p3.llm_only.mean()) if llm_ran else "not run: no API key",
          "llm_rag": float(p3.llm_rag.mean()) if llm_ran else "not run: no API key"}

    write_json(od / "comparison_summary.json", {
        "llm_variants_run": bool(llm_ran),
        "report_variants": agg.reset_index().to_dict(orient="records"),
        "escalation": p2.round(4).to_dict(orient="records"),
        "qa_keyword_recall": qa, "run": run_metadata()})

    fig, ax = plt.subplots(figsize=(9, 3.8))
    m = agg[elem_cols].T
    colors = {"A template (no RAG)": "#8995A1", "B RAG": "#6F9FD8", "C full AutoInfra": "#7FA89B"}
    w = 0.27
    for i, v in enumerate(m.columns):
        ax.bar([x + (i - 1) * w for x in range(len(m))], m[v], width=w, label=v, color=colors.get(v))
    ax.set_xticks(range(len(m)), [c.replace("_", " ") for c in m.index], rotation=20, ha="right", fontsize=8)
    ax.set_ylabel("share of reports"); ax.set_ylim(0, 1.05); ax.legend(fontsize=8)
    ax.set_title(f"Report elements present ({int(agg.reports.iloc[0])} events)")
    fig.tight_layout(); fig.savefig(od / "report_elements.png", dpi=130); plt.close(fig)

    pd.set_option("display.width", 220)
    print(agg.to_string())
    print(p2.round(3).to_string(index=False))
    print(qa)


if __name__ == "__main__":
    main()
