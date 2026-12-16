"""
Phase 6 / Real-LLM comparison: LLM only vs LLM + RAG vs full AutoInfra, on the same inputs.

This is the implementation plan's research question (section 14.2), run against a real model.
It needs an LLM provider (AUTOINFRA_AGENT_PROVIDER + its key; see .env.example).

Part 1  Manual questions (evaluation/rag_questions.json, 20 questions with the expected page and
        the facts a correct answer must contain):
          llm_only        the model answers from its own knowledge
          llm_rag         the model answers from the retrieved passages (evidence-only prompt),
                          its raw answer, before AutoInfra's check
          autoinfra       what GET /ask returns: the same answer after the number-and-citation
                          check, or the quoted passages / "Insufficient evidence" if rejected
Part 2  Incidents (the 14-event set of evaluation/eval_agents.select_events):
          llm_only        the model sees the telemetry summary and returns a JSON diagnosis
          llm_rag         the same, plus retrieved manual passages, citing them
          autoinfra       the LangGraph workflow (deterministic diagnosis, risk, ISO estimate,
                          RAG directives) with the LLM writing only the narrative, guarded

Metrics
  keyword recall          share of the expected facts present in the answer (Part 1)
  correct page cited      a cited [CODE p.N] is one of the expected pages (Part 1)
  unsupported numbers     numbers with units in the output that appear in none of the inputs the
                          variant was given (prompt + passages; for AutoInfra also its own
                          computed values), checked with the same rule as eval_agents.
                          A lower bound on invented values: rounding is tolerated.
  invalid citations       cited [CODE p.N] that does not exist in the manuals
  escalation vs proxy     HIGH/CRITICAL on the proxy-faulty events (last 100 BRG-01 test
                          snapshots) and not on the healthy controls (the other three bearings)
  latency                 wall-clock per answer / report

Outputs: outputs/evaluation_phase6/llm/*.csv|json|png
Run:     python -m evaluation.eval_llm
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from evaluation.common import REPO_ROOT, event_from_row, load_predictions, out_dir, run_metadata, write_json  # noqa: E402
from evaluation.eval_agents import case_label, select_events  # noqa: E402
from evaluation.grounding import _as_printed, check_report, chunk_index, numbers_in, unit_numbers  # noqa: E402

CITE_RE = re.compile(r"\[([A-Z][A-Z0-9-]+)\s+p\.?\s*(\d+)\]")
PROXY_K = 100
SEVERE = ("HIGH", "CRITICAL")

RIG = ("NASA IMS bearing test rig: 4 Rexnord ZA-2115 double-row bearings on one shaft at 2000 RPM, radial "
       "load 6000 lbs, one accelerometer per bearing, a 1-second snapshot every 10 minutes. The features are "
       "acceleration statistics of one snapshot.")

JSON_SPEC = ('Reply with JSON only, no prose: {"fault_present": true|false, "fault_type": "...", '
             '"severity": "LOW"|"MEDIUM"|"HIGH"|"CRITICAL", "iso_zone": "A"|"B"|"C"|"D"|"unknown", '
             '"actions": [{"action": "...", "source": "..."}], "rationale": "..."}')


# ------------------------------------------------------------------------------------- helpers --

def page_texts() -> Dict[Tuple[str, int], str]:
    out: Dict[Tuple[str, int], str] = {}
    for c in chunk_index().values():
        k = (c["document_code"], int(c["page_number"]))
        out[k] = out.get(k, "") + "\n" + c["content"]
    return out


def unsupported(text: str, allowed_sources: str) -> Tuple[int, int, List[str]]:
    """(numbers with units checked, unsupported, examples): same rule as grounding.check_report."""
    allowed = numbers_in(allowed_sources)
    bad, n = [], 0
    for un in unit_numbers(CITE_RE.sub(" ", text or "")):
        n += 1
        nums = re.findall(r"\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?", un)
        if not all(_as_printed(x) in allowed for x in nums):
            bad.append(un)
    return n, len(bad), bad


def citations(text: str) -> List[Tuple[str, int]]:
    return [(c, int(p)) for c, p in CITE_RE.findall(text or "")]


def parse_json(text: Optional[str]) -> Optional[Dict[str, Any]]:
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def keyword_recall(text: str, kws: List[str]) -> float:
    t = (text or "").lower()
    return sum(k.lower() in t for k in kws) / len(kws)


# ------------------------------------------------------------------------- part 1: questions ---

def part1(provider: str) -> pd.DataFrame:
    from agents.llm_client import chat
    from services.qa_service import answer_question, is_insufficient

    qs = json.loads((REPO_ROOT / "evaluation" / "rag_questions.json").read_text(encoding="utf-8"))["questions"]
    pages = page_texts()
    valid_pages = set(pages)
    rows = []
    for q in qs:
        expected = {(c, int(p)) for c, p in q["expected"]}
        truth = "\n".join(pages.get(k, "") for k in expected) + "\n" + q["question"]

        t0 = time.perf_counter()
        r = chat(q["question"], provider=provider,
                 system="You are an industrial vibration and bearing maintenance expert. Answer briefly "
                        "(under 120 words) from your own knowledge.")
        only_ms = (time.perf_counter() - t0) * 1000
        only = r.text if r else None

        t0 = time.perf_counter()
        a = answer_question(q["question"], provider=provider)
        rag_ms = (time.perf_counter() - t0) * 1000
        retrieved = "\n".join(pages.get((c.document_code, c.page_number), "") for c in a.citations)

        variants = {
            "llm_only": (only, q["question"], only_ms),
            "llm_rag": (a.llm_text, q["question"] + "\n" + retrieved, rag_ms),
            "autoinfra": (a.answer, q["question"] + "\n" + retrieved, rag_ms),
        }
        for name, (text, given, ms) in variants.items():
            if text is None:
                rows.append({"id": q["id"], "variant": name, "answered": False})
                continue
            declined = is_insufficient(text)
            n, bad, ex = unsupported(text, given)
            n_t, bad_t, _ = unsupported(text, truth)
            cites = citations(text)
            rows.append({
                "id": q["id"], "variant": name, "answered": True, "declined": declined,
                "keyword_recall": keyword_recall(text, q["answer_keywords"]),
                "unit_numbers": n, "unsupported_by_inputs": bad, "unsupported_examples": "; ".join(ex[:3]),
                "contradicts_manual": bad_t,  # numbers not on the page that holds the answer
                "n_citations": len(cites),
                "invalid_citations": sum(c not in valid_pages for c in cites),
                "correct_page_cited": any(c in expected for c in cites),
                "retrieval_hit": any((c.document_code, c.page_number) in expected for c in a.citations),
                "mode": a.mode if name != "llm_only" else "llm",
                "rejected_reason": a.rejected_reason if name == "autoinfra" else None,
                "latency_ms": round(ms, 1), "text": text,
            })
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------- part 2: incidents ---

def telemetry_summary(row: pd.Series) -> str:
    t = pd.Timestamp(row.timestamp)
    vals = {k: row[k] for k in ("rms", "kurtosis", "peak_to_peak", "min_value", "max_value") if k in row}
    return (f"{RIG}\nBearing {row.bearing_id}, snapshot {t:%Y-%m-%d %H:%M} UTC.\n"
            f"Acceleration RMS {vals.get('rms', float('nan')):.4f} g, kurtosis {vals.get('kurtosis', float('nan')):.3f}, "
            f"peak-to-peak {vals.get('peak_to_peak', float('nan')):.3f} g, min {vals.get('min_value', float('nan')):.3f} V, "
            f"max {vals.get('max_value', float('nan')):.3f} V (the data acquisition saturates at +/-5 V).\n"
            f"Autoencoder reconstruction error {row.reconstruction_error:.4f} against an anomaly threshold of "
            f"{row.selected_threshold:.4f} (status {row.anomaly_status}).")


def proxy_labels(df: pd.DataFrame) -> set:
    b1 = df[(df.bearing_id == "BRG-01") & (df.split == "test") & ~df.signal_loss].sort_values("timestamp")
    return set(pd.to_datetime(b1.tail(PROXY_K).timestamp))


def part2(provider: str) -> pd.DataFrame:
    from agents.graph import IncidentWorkflow
    from agents.llm_client import chat
    from services.iso_estimator import estimate_for_snapshot
    from services.rag_service import retrieve_evidence

    df = load_predictions("shared")
    faulty = proxy_labels(df)
    events = select_events(df)
    valid_pages = set(page_texts())
    wf = IncidentWorkflow(provider_name=provider)
    rows = []
    for _, row in events.iterrows():
        case = case_label(row)
        ts = pd.Timestamp(row.timestamp)
        label = "signal loss" if row.signal_loss else ("faulty" if (row.bearing_id == "BRG-01" and ts in faulty) else
                                                       ("healthy" if row.bearing_id != "BRG-01" else "BRG-01 earlier"))
        summary = telemetry_summary(row)
        try:
            iso_ref = estimate_for_snapshot(row.bearing_id, ts.isoformat()).zone.replace("Zone ", "")
            iso_ref = iso_ref if iso_ref in ("A", "B", "C", "D") else "unknown"
        except Exception:
            iso_ref = "unknown"

        # A. LLM only
        t0 = time.perf_counter()
        r = chat(f"{summary}\n\nDiagnose this bearing. {JSON_SPEC}", provider=provider,
                 system="You are an industrial vibration analyst.", max_tokens=1500)
        a_ms = (time.perf_counter() - t0) * 1000

        # B. LLM + RAG: passages retrieved for the telemetry, evidence-only instruction
        query = "bearing vibration fault diagnosis maintenance action high kurtosis RMS ISO 10816-3 zone"
        chunks = retrieve_evidence(query, top_k=5, min_similarity=None)
        ctx = "\n\n".join("[%s p.%d] %s" % (c.document_code, int(c.page_number), re.sub(r"\s+", " ", c.content)) for c in chunks)
        t0 = time.perf_counter()
        rb = chat(f"Context passages:\n{ctx}\n\n{summary}\n\nDiagnose this bearing using ONLY the passages for any "
                  f"limit, procedure or action; set each action's source to its citation written as [CODE p.PAGE]. "
                  f"{JSON_SPEC}", provider=provider, system="You are an industrial vibration analyst.", max_tokens=1500)
        b_ms = (time.perf_counter() - t0) * 1000

        for name, reply, given, ms in (("llm_only", r, summary, a_ms), ("llm_rag", rb, summary + "\n" + ctx, b_ms)):
            j = parse_json(reply.text if reply else None)
            text = reply.text if reply else ""
            n, bad, ex = unsupported(json.dumps(j) if j else text, given)
            cites = citations(text)
            sev = str((j or {}).get("severity", "")).upper()
            rows.append({
                "case": case, "bearing_id": row.bearing_id, "proxy_label": label, "variant": name,
                "parsed": j is not None, "fault_present": (j or {}).get("fault_present"),
                "fault_type": (j or {}).get("fault_type"), "severity": sev, "escalates": sev in SEVERE,
                "iso_zone": str((j or {}).get("iso_zone", "")).replace("Zone ", "").strip(), "iso_reference": iso_ref,
                "n_actions": len((j or {}).get("actions", []) or []),
                "actions_with_valid_citation": sum(bool(citations(str(x.get("source", "")))) and
                                                   all(c in valid_pages for c in citations(str(x.get("source", ""))))
                                                   for x in ((j or {}).get("actions", []) or []) if isinstance(x, dict)),
                "n_citations": len(cites), "invalid_citations": sum(c not in valid_pages for c in cites),
                "unit_numbers": n, "unsupported_numbers": bad, "unsupported_examples": "; ".join(ex[:3]),
                "latency_ms": round(ms, 1), "llm_narrative": None, "text": text,
            })

        # C. full AutoInfra, LLM narrative only
        t0 = time.perf_counter()
        rep = wf.run(event_from_row(row))
        c_ms = (time.perf_counter() - t0) * 1000
        g = check_report(rep, use_db=False)
        level = rep.risk_assessment.level if rep.risk_assessment else ""
        zone = next((c.get("status", "") for c in rep.compliance_checklist if "ISO" in str(c.get("item", ""))), "")
        zm = re.search(r"Zone ([ABCD])", str(zone))
        tel = rep.telemetry_evidence
        rows.append({
            "case": case, "bearing_id": row.bearing_id, "proxy_label": label, "variant": "autoinfra", "parsed": True,
            "fault_present": rep.diagnosis.fault_code not in ("NOMINAL", "SIGNAL_LOSS") if rep.diagnosis else None,
            "fault_type": rep.diagnosis.fault_code if rep.diagnosis else None, "severity": level,
            "escalates": level in SEVERE, "iso_zone": zm.group(1) if zm else "unknown", "iso_reference": iso_ref,
            "n_actions": g["n_actionable_items"], "actions_with_valid_citation": g["items_with_valid_chunk"],
            "n_citations": g["n_document_citations"], "invalid_citations": len([m for m in g["missing_or_invalid"] if m.startswith("citation:")]),
            "unit_numbers": g["unit_numbers_checked"], "unsupported_numbers": g["n_ungrounded"],
            "unsupported_examples": "; ".join(g["ungrounded_unit_numbers"][:3]), "latency_ms": round(c_ms, 1),
            "llm_narrative": "accepted" if str(tel.get("agent_provider", "")).startswith(provider) else
                             f"rejected: {tel.get('provider_fallback_reason', '')}",
            "text": rep.incident_summary, "rejected_llm_text": rep.telemetry_evidence.get("rejected_llm_text"),
        })
        print(f"  {case}: done", flush=True)
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------- main ---

def summarise(p1: pd.DataFrame, p2: pd.DataFrame) -> Dict[str, Any]:
    q = {}
    for v, g in p1.groupby("variant", sort=False):
        a = g[g.answered]
        q[v] = {"questions": len(g), "answered": int(len(a)), "declined": int(a.declined.sum()),
                "keyword_recall_mean": round(float(a.keyword_recall.mean()), 3),
                "answers_with_all_facts": int((a.keyword_recall == 1).sum()),
                "unit_numbers": int(a.unit_numbers.sum()),
                "unsupported_by_inputs": int(a.unsupported_by_inputs.sum()),
                "answers_with_unsupported_number": int((a.unsupported_by_inputs > 0).sum()),
                "numbers_not_on_expected_page": int(a.contradicts_manual.sum()),
                "answers_citing_correct_page": int(a.correct_page_cited.sum()),
                "invalid_citations": int(a.invalid_citations.sum()),
                "latency_ms_median": round(float(a.latency_ms.median()), 1)}
    q["retrieval_hit_rate"] = round(float(p1[p1.variant == "autoinfra"].retrieval_hit.mean()), 3)
    q["autoinfra_llm_answers_rejected"] = int(p1[(p1.variant == "autoinfra")].rejected_reason.notna().sum())

    inc = {}
    for v, g in p2.groupby("variant", sort=False):
        lab = g[g.proxy_label.isin(["faulty", "healthy"])]
        tp = int(((lab.proxy_label == "faulty") & lab.escalates).sum())
        fn = int(((lab.proxy_label == "faulty") & ~lab.escalates).sum())
        fp = int(((lab.proxy_label == "healthy") & lab.escalates).sum())
        tn = int(((lab.proxy_label == "healthy") & ~lab.escalates).sum())
        zone_known = g
        inc[v] = {"events": len(g), "parsed": int(g.parsed.sum()),
                  "faulty_escalated": f"{tp}/{tp + fn}", "healthy_escalated": f"{fp}/{fp + tn}",
                  "iso_zone_matches_estimate": f"{int((zone_known.iso_zone == zone_known.iso_reference).sum())}/{len(zone_known)}",
                  "actions": int(g.n_actions.sum()), "actions_with_valid_citation": int(g.actions_with_valid_citation.sum()),
                  "invalid_citations": int(g.invalid_citations.sum()),
                  "unit_numbers": int(g.unit_numbers.sum()), "unsupported_numbers": int(g.unsupported_numbers.sum()),
                  "reports_with_unsupported_number": int((g.unsupported_numbers > 0).sum()),
                  "latency_ms_median": round(float(g.latency_ms.median()), 1)}
    nar = p2[p2.variant == "autoinfra"].llm_narrative
    inc["autoinfra_narrative_accepted"] = f"{int((nar == 'accepted').sum())}/{len(nar)}"
    return {"questions": q, "incidents": inc}


def main() -> None:
    import os

    from agents.llm_client import chat, missing_config, resolve_config

    provider = os.getenv("AUTOINFRA_AGENT_PROVIDER", "")
    os.environ.setdefault("AUTOINFRA_LLM_RETRIES", "8")  # ~80 calls in a few minutes: ride out rate limits
    cfg = resolve_config(provider)
    if cfg is None or chat("Reply with OK.", provider=provider, max_tokens=50) is None:
        raise SystemExit(f"No working LLM provider ({missing_config(provider)}). See .env.example.")
    od = out_dir("llm")
    print(f"Provider {cfg.provider}, model {cfg.model}")
    print("Part 1: manual questions")
    p1 = part1(provider)
    p1.to_csv(od / "llm_questions.csv", index=False)
    print("Part 2: incidents")
    p2 = part2(provider)
    p2.to_csv(od / "llm_incidents.csv", index=False)
    summary = summarise(p1, p2)
    write_json(od / "llm_summary.json", {"provider": cfg.provider, "model": cfg.model, **summary,
                                         "run": run_metadata()})

    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    names = ["llm_only", "llm_rag", "autoinfra"]
    labels = ["LLM only", "LLM + RAG", "AutoInfra"]
    colors = ["#8995A1", "#6F9FD8", "#7FA89B"]
    qd = summary["questions"]
    axes[0].bar(labels, [qd[n]["answers_with_unsupported_number"] for n in names], color=colors)
    axes[0].set_title("Manual questions: answers with a number\nnot found in the variant's inputs (of 20)")
    idd = summary["incidents"]
    axes[1].bar(labels, [idd[n]["unsupported_numbers"] for n in names], color=colors)
    axes[1].set_title(f"Incidents: unsupported numbers with units\n({idd['llm_only']['events']} events)")
    for ax in axes:
        ax.set_ylabel("count"); ax.grid(axis="y", alpha=0.3)
    fig.tight_layout(); fig.savefig(od / "llm_unsupported_numbers.png", dpi=130); plt.close(fig)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
