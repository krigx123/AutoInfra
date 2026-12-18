"""
Markdown report of a stored benchmark / cross-validation run plus the S1-S4 scenario comparison.

    python -m ml.validation.report --run-id benchmark_v1 [--out docs/validation/BENCHMARK_REPORT.md]

Every number is read from the run's aggregate.json / fold_metrics.csv or from the saved
generalisation run; statements about which model is better are generated from those numbers
(highest mean, fold-wise wins / losses) and say when the evidence is inconclusive.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from ml.validation import engine, scenarios
from ml.validation.metrics import fmt_mean_std
from ml.validation.models import REGISTRY

AE = "autoinfra_autoencoder"
LABELS = {"ims_test1": "IMS Test 1", "ims_test2": "IMS Test 2", "ims_test3": "IMS Test 3",
          "ims_test3_readme": "IMS Test 3 (README period)", "cwru_normal12k": "CWRU 12 kHz",
          "cwru_normal48k": "CWRU 48 kHz", "femto": "FEMTO / PRONOSTIA"}
TABLE_METRICS = ["precision", "recall", "f1", "fpr", "roc_auc", "pr_auc"]
LOWER_IS_BETTER = {"fpr"}
TIE = 0.005
WEAK_AUC = 0.75


def _agg_block(r: Dict) -> Dict:
    return {"n_folds": r["n_folds"], **r["metrics"]}


def _wins(fm: pd.DataFrame, ds: str, base: str, metric: str):
    """Fold-wise comparison of seed-averaged values; |diff| <= TIE counts as a tie."""
    g = fm[(fm["dataset"] == ds) & (fm["status"] == "completed")]
    a = g[g["model"] == AE].groupby("fold_id")[metric].mean()
    b = g[g["model"] == base].groupby("fold_id")[metric].mean()
    j = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna()
    d = (j["a"] - j["b"]) * (-1 if metric in LOWER_IS_BETTER else 1)
    return int((d > TIE).sum()), int((d.abs() <= TIE).sum()), int((d < -TIE).sum())


def render(run_id: str, runs_dir: Path = engine.RUNS_DIR, gen_version: str = None) -> str:
    rd = Path(runs_dir) / run_id
    man = json.loads((rd / "manifest.json").read_text())
    if man["status"] != "completed":
        raise SystemExit(f"run {run_id} is {man['status']}")
    agg = json.loads((rd / "aggregate.json").read_text())["results"]
    fm = pd.read_csv(rd / "fold_metrics.csv")
    cfg = man["config"]
    L: List[str] = []
    a = L.append
    a(f"# AutoInfra model validation and benchmark report — run `{run_id}`\n")
    a(f"Generated from `outputs/validation/runs/{run_id}/` (git commit `{man['git_commit'][:10]}`, "
      f"created {man['created_utc']}, finished {man['finished_utc']}). Every number below is read from that "
      f"run's `aggregate.json` / `fold_metrics.csv`; per-sample records are in `predictions/<dataset>.csv.gz`. "
      f"Methodology: [README.md](README.md). API: [API_CONTRACT.md](API_CONTRACT.md).\n")
    a("## Set-up\n")
    a(f"* Kind: **{man['kind']}**; datasets: {', '.join(LABELS.get(d, d) for d in cfg['datasets'])}.")
    a(f"* Models: {', '.join(REGISTRY[m].display_name for m in cfg['models'])}.")
    a(f"* Seeds (stochastic models): {cfg['seeds']}; deterministic models (One-Class SVM, LOF) run once.")
    a(f"* Threshold: {man['threshold']['description']} — selected on the validation partition only.")
    a(f"* Inputs: {', '.join(man['features'])} (fixed; no feature selection); {man['scaling']}.")
    a(f"* Production artefacts unchanged during the run: **{man['protected_artifacts_unchanged']}**; saved "
      f"generalisation runs unchanged: **{man['generalization_runs_unchanged']}**.")
    a(f"* Environment: Python {man['environment']['python']}, torch {man['environment']['torch']}, "
      f"scikit-learn {man['environment']['sklearn']}.\n")
    a("Aggregation: metrics are averaged over seeds inside each fold, then mean ± sample standard deviation "
      "over folds. `[k/n folds]` means the metric was undefined on n−k folds (e.g. no predicted positives → "
      "precision undefined); undefined values are excluded, never replaced by 0. IMS folds are forward-chaining "
      "origins whose test periods overlap, so their spread is not that of independent samples. Labels are "
      "real for CWRU and proxy (end-of-life windows) for IMS and FEMTO.\n")

    a("## Results per dataset\n")
    for ds in cfg["datasets"]:
        rows = [r for r in agg if r["dataset"] == ds]
        if not rows:
            continue
        rows.sort(key=lambda r: list(REGISTRY).index(r["model"]))
        n = rows[0]["n_folds"]
        a(f"### {LABELS.get(ds, ds)} — {n} folds, {rows[0]['label_kind']} labels\n")
        a("| Model | Precision | Recall | F1 | FPR | ROC-AUC | PR-AUC | Train s | Inference ms/sample |")
        a("|---|---|---|---|---|---|---|---|---|")
        for r in rows:
            b = _agg_block(r)
            name = REGISTRY[r["model"]].display_name + (" **(AutoInfra)**" if r["model"] == AE else "")
            tt, it = r["train_time_s"]["mean"], r["inference_ms_per_sample"]["mean"]
            a(f"| {name} | " + " | ".join(fmt_mean_std(b, m) for m in TABLE_METRICS) +
              f" | {tt:.2f} | {it:.4f} |")
        a("")
        a("Pooled confusion matrix over folds (first seed): " + "; ".join(
            f"{REGISTRY[r['model']].display_name}: TP {r['pooled_confusion']['tp']}, FP {r['pooled_confusion']['fp']}, "
            f"FN {r['pooled_confusion']['fn']}, TN {r['pooled_confusion']['tn']}" for r in rows) + ".\n")
        # evidence-based statements
        stm = []
        for m in ("roc_auc", "pr_auc", "f1"):
            vals = [(r["metrics"][m]["mean"], r["model"]) for r in rows if r["metrics"][m]["mean"] is not None]
            if not vals:
                continue
            best_v, best_m = max(vals)
            ae = next((v for v, mm in vals if mm == AE), None)
            rank = 1 + sum(v > ae for v, _ in vals) if ae is not None else None
            s = f"highest mean {m.upper().replace('_', '-')}: {REGISTRY[best_m].display_name} ({best_v:.3f})"
            if ae is not None:
                s += f"; AutoInfra {ae:.3f}, rank {rank} of {len(vals)}"
            stm.append(s)
        if stm:
            a("* " + "\n* ".join(stm))
        best_auc = max((r["metrics"]["roc_auc"]["mean"] for r in rows if r["metrics"]["roc_auc"]["mean"] is not None),
                       default=None)
        if best_auc is not None and best_auc < WEAK_AUC:
            a(f"* **No model separates the classes well here** (best mean ROC-AUC {best_auc:.3f} < {WEAK_AUC}); "
              "the rankings above carry no practical meaning for this dataset.")
        if any(r["model"] == AE for r in rows) and n > 1:
            h2h = []
            for r in rows:
                if r["model"] == AE:
                    continue
                w = {m: _wins(fm, ds, r["model"], m) for m in ("roc_auc", "f1")}
                h2h.append(f"{REGISTRY[r['model']].display_name} ROC-AUC {w['roc_auc'][0]}/{w['roc_auc'][1]}/"
                           f"{w['roc_auc'][2]}, F1 {w['f1'][0]}/{w['f1'][1]}/{w['f1'][2]}")
            a(f"* AutoInfra vs each baseline, folds won / tied (±{TIE}) / lost: " + "; ".join(h2h) + ".")
        cav = sorted({c for r in rows for c in r["caveats"]})
        if cav:
            a("* Caveats: " + "; ".join(cav) + ".")
        a("")

    a("## Overall reading\n")
    a(_overall(agg, cfg["datasets"]))
    a("")
    a(_scenario_section(gen_version))
    return "\n".join(L) + "\n"


def _overall(agg: List[Dict], datasets: List[str]) -> str:
    lines = []
    for m in ("roc_auc", "pr_auc", "f1"):
        ranks = []
        for ds in datasets:  # in run order
            vals = [(r["metrics"][m]["mean"], r["model"]) for r in agg if r["dataset"] == ds
                    and r["metrics"][m]["mean"] is not None]
            ae = next((v for v, mm in vals if mm == AE), None)
            if ae is not None:
                ranks.append(1 + sum(v > ae for v, _ in vals))
        if ranks:
            n_models = len({r["model"] for r in agg})
            lines.append(f"* {m.upper().replace('_', '-')}: AutoInfra's rank among {n_models} models per dataset = "
                         f"{ranks} (1 = best mean; datasets in the order {datasets}); best on "
                         f"{sum(r == 1 for r in ranks)} of {len(ranks)} datasets.")
    lines.append("* These ranks compare means only. Where fold standard deviations overlap, or the number of folds is "
                 "small (IMS: 3 overlapping origins), the ranking is not a statistically supported superiority claim, "
                 "and this report makes none.")
    return "\n".join(lines)


def _scenario_section(version=None) -> str:
    try:
        c = scenarios.compare(version)
    except FileNotFoundError as exc:
        return f"## Generalisation scenarios\n\nNot available: {exc}\n"
    L = ["## Generalisation scenarios S1–S4 (saved run `%s`)\n" % c["version"],
         f"Read-only from `{c['source']}`; the production model was trained on IMS Test 2.\n"]
    for sc, d in c["scenario_definitions"].items():
        L.append(f"* **{sc} — {d['title']}.** {d['tests']}")
    L.append("\n| Dataset | Scenario | Units | F1 | FPR | ROC-AUC | PR-AUC |")
    L.append("|---|---|---|---|---|---|---|")
    for f in c["families"]:
        for sc, r in f["scenarios"].items():
            b = {"n_folds": r["n_units"], **r["metrics"]}
            L.append(f"| {LABELS.get(f['family'], f['family'])} | {sc} | {r['n_units']} | " +
                     " | ".join(fmt_mean_std(b, m) for m in ("f1", "fpr", "roc_auc", "pr_auc")) + " |")
    L.append("")
    for f in c["families"]:
        if f["note"]:
            L.append(f"* {f['note']}")
    L.append("* S4 is within-dataset retraining (five seeds, averaged per unit); it must not be presented as "
             "zero-shot transfer. The benchmark's AutoInfra rows on the 30 % IMS origin and on the CWRU / FEMTO "
             "folds use the same protocol as S4.")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--generalization-version", default=None)
    a = ap.parse_args()
    md = render(a.run_id, gen_version=a.generalization_version)
    (engine.RUNS_DIR / a.run_id / "report.md").write_text(md)
    if a.out:
        Path(a.out).write_text(md)
    print(md[:3000])


if __name__ == "__main__":
    main()
