"""
Figures and tables of the IEEE paper, generated only from the saved study outputs.

    python research/ieee_paper/make_figures.py [--version v1]

Inputs : outputs/generalization/runs/<version>/{summary.json,predictions.csv.gz,lead_times.csv,training_runs.csv}
         outputs/generalization/features/*.provenance.json, outputs/evaluation_phase6/rag_kb_v2*/rag_summary.json
Outputs: research/ieee_paper/figures/*.pdf, research/ieee_paper/tables/*.tex, tables/numbers.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIG, TAB = HERE / "figures", HERE / "tables"
SC = [("S1_zero_shot", "Zero-shot"), ("S2_target_scaling", "Target scaling"),
      ("S3_target_threshold", "Target threshold"), ("S4_retrained", "Retrained")]
SC_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]  # validated categorical slots 1-4 (adjacent bars)
NEG, POS = "#257de0", "#f47230"
FAM = [("ims_test1", "IMS-1"), ("ims_test2", "IMS-2"), ("ims_test3", "IMS-3"), ("ims_test3_readme", "IMS-3r"),
       ("cwru_normal12k", "CWRU-12k"), ("cwru_normal48k", "CWRU-48k"), ("femto", "FEMTO")]
TICK = {"CWRU-12k": "CWRU\n12k", "CWRU-48k": "CWRU\n48k"}
plt.rcParams.update({"font.family": "serif", "font.size": 7.5, "axes.titlesize": 7.5, "axes.labelsize": 7.5,
                     "xtick.labelsize": 6.5, "ytick.labelsize": 6.5, "legend.fontsize": 6.5, "axes.linewidth": 0.5,
                     "xtick.major.width": 0.5, "ytick.major.width": 0.5, "axes.spines.top": False,
                     "axes.spines.right": False, "pdf.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": 0.02})


def f3(v, d=2):
    return "--" if v is None or (isinstance(v, float) and not np.isfinite(v)) else f"{v:.{d}f}"


def fig_transfer(S):
    fams = S["families"]
    fig, axes = plt.subplots(1, 2, figsize=(7.16, 1.85), sharey=True)
    x = np.arange(len(FAM))
    w = 0.2
    for ax, metric, title in zip(axes, ("roc_auc", "f1"), ("(a) ROC-AUC (threshold-free)", "(b) F1 at the operating threshold")):
        for i, (sc, lab) in enumerate(SC):
            vals = [fams[f]["scenarios"][sc]["metrics"][metric] or 0 for f, _ in FAM]
            err = None
            if sc == "S4_retrained":  # mean and standard deviation over the five seeds
                vals = [fams[f]["scenarios"][sc]["seed_mean"][metric] or 0 for f, _ in FAM]
                err = [fams[f]["scenarios"][sc]["seed_std"][metric] or 0 for f, _ in FAM]
            ax.bar(x + (i - 1.5) * w, vals, w * 0.9, color=SC_COLORS[i], label=lab, yerr=err,
                   error_kw={"elinewidth": 0.6, "capsize": 1.2, "ecolor": "#333333"})
        ax.set_xticks(x, [TICK.get(l, l) for _, l in FAM])
        ax.set_ylim(0, 1.05)
        ax.set_title(title, loc="left")
        ax.grid(axis="y", lw=0.3, alpha=0.5)
        ax.axhline(0.5 if metric == "roc_auc" else 0, color="#888888", lw=0.5, ls=":")
    axes[0].set_ylabel("score")
    axes[1].legend(ncol=4, loc="upper center", bbox_to_anchor=(-0.05, 1.32), frameon=False)
    fig.savefig(FIG / "fig_transfer.pdf")
    plt.close(fig)


def fig_errors(run, S):
    p = pd.read_csv(run / "predictions.csv.gz", low_memory=False)
    fams = [("ims_test1", "IMS-1"), ("ims_test2", "IMS-2"), ("ims_test3", "IMS-3"), ("cwru_normal12k", "CWRU-12k"), ("femto", "FEMTO")]
    fig, axes = plt.subplots(2, 5, figsize=(7.16, 2.6), sharex=True)
    bins = np.linspace(-4, 4, 49)
    for c, (fam, lab) in enumerate(fams):
        for r, (sc, slab) in enumerate((("S1_zero_shot", "zero-shot"), ("S4_retrained", "retrained"))):
            ax = axes[r, c]
            d = p[(p["family"] == fam) & (p["scenario"] == sc) & (p["label"] >= 0) & (~p["signal_loss"])]
            for y, col, name in ((0, NEG, "negatives"), (1, POS, "positives")):
                e = np.log10(np.clip(d.loc[d["label"] == y, "error"], 1e-6, None))
                ax.hist(e, bins=bins, density=True, histtype="step", lw=1.0, color=col, label=name)
            ths = np.unique(d["threshold"].round(6))
            for t in ths:
                ax.axvline(np.log10(t), color="#222222", lw=0.6, ls="--")
            ax.set_yticks([])
            ax.spines["left"].set_visible(False)
            if r == 0:
                ax.set_title(lab + (" (real labels)" if fam.startswith("cwru") else ""))
            if c == 0:
                ax.set_ylabel(slab)
            if r == 1:
                ax.set_xticks([-4, -2, 0, 2, 4], ["$10^{-4}$", "$10^{-2}$", "$10^{0}$", "$10^{2}$", "$10^{4}$"])
    h, l = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, ["test negatives", "test positives"], ncol=2, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.07))
    fig.supxlabel("reconstruction error $e$ (log scale); dashed: threshold $\\tau$ (one per fold where folds differ)", fontsize=7, y=-0.06)
    fig.savefig(FIG / "fig_errors.pdf")
    plt.close(fig)


def fig_ims3(run):
    p = pd.read_csv(run / "predictions.csv.gz", low_memory=False)
    fig, ax = plt.subplots(figsize=(3.45, 1.45))
    for unit, col, lab in (("ims_test3", NEG, "target scaling"),):
        d = p[(p["unit"] == unit) & (p["scenario"] == "S2_target_scaling") & (p["bearing_id"] == "B3") & (~p["signal_loss"])]
        d = d.sort_values("time_h")
        ax.plot(d["time_h"] / 24, np.log10(d["error"].clip(1e-6)), lw=0.6, color=col, label=f"bearing B3 (failed), {lab}")
    end = (pd.Timestamp("2004-04-04 19:01:57") - pd.Timestamp("2004-03-04 09:27:46")).total_seconds() / 86400
    ax.axvline(end, color="#222222", lw=0.6, ls=":")
    ax.text(end - 0.5, -5.6, "readme end", ha="right", fontsize=6)
    thr = json.loads((ROOT / "outputs/predictions/threshold_definitions.json").read_text())["shared_pooled"]["quantile_99.0"]
    ax.axhline(np.log10(thr), color="#222222", lw=0.6, ls="--")
    ax.set_xlabel("time since start of IMS Test 3 (days)")
    ax.set_ylabel("$\\log_{10} e$")
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), fontsize=6)
    ax.grid(lw=0.3, alpha=0.4)
    fig.savefig(FIG / "fig_ims3.pdf")
    plt.close(fig)


def tab_results(S):
    fams = S["families"]
    lines = []
    for f, lab in FAM:
        e = fams[f]
        cells = [lab, "R" if e["label_kind"] == "real" else "P"]
        for sc, _ in SC:
            m = e["scenarios"][sc]["metrics"]
            cells += [f3(m["f1"]), f3(m["fpr"]), f3(m["roc_auc"]), f3(m["pr_auc"])]
        lines.append(" & ".join(cells) + r" \\")
    (TAB / "results_rows.tex").write_text("\n".join(lines) + "\n")
    seeds = []
    for f, lab in FAM:
        s = fams[f]["scenarios"]["S4_retrained"]
        seeds.append(f"{lab} & {f3(s['seed_mean']['f1'])}$\\pm${f3(s['seed_std']['f1'])} & "
                     f"{f3(s['seed_mean']['roc_auc'])}$\\pm${f3(s['seed_std']['roc_auc'])} \\\\")
    (TAB / "seed_rows.tex").write_text("\n".join(seeds) + "\n")


def tab_lead(run):
    lt = pd.read_csv(run / "lead_times.csv")
    lt = lt[lt["seed"].astype(str).isin(["source", "42"])]
    rows = []
    for unit, lab in (("ims_test1", "IMS-1"), ("ims_test2", "IMS-2"), ("ims_test3", "IMS-3"), ("ims_test3_readme", "IMS-3r")):
        cells = [lab]
        for sc, _ in SC:
            d = lt[(lt["unit"] == unit) & (lt["scenario"] == sc)]
            fl = d[d["role"] == "failed"]
            parts = [f"{b}:{f3(v, 0) if pd.notna(v) else '--'}" for b, v in zip(fl["bearing_id"], fl["lead_time_h"])]
            fa = int(d.loc[d["role"] == "control", "false_persistent_alarm"].sum())
            cells.append(", ".join(parts) + f" / {fa}")
        rows.append(" & ".join(cells) + r" \\")
    femto = lt[lt["unit"].str.startswith("femto")]
    cells = ["FEMTO"]
    for sc, _ in SC:
        d = femto[(femto["scenario"] == sc) & (femto["role"] == "failed")]
        frac = d["first_persistent_alarm_h"] / d["end_of_run_h"]
        early = int((frac < 0.5).sum())   # first persistent alarm inside the proxy-negative first half of life
        late = int((frac >= 0.5).sum())
        cells.append(f"{early} early, {late} late, {int(frac.isna().sum())} none")
    rows.append(" & ".join(cells) + r" \\")
    (TAB / "lead_rows.tex").write_text("\n".join(rows) + "\n")


def numbers(run, S):
    """Every number quoted in the text, so main.tex and the outputs can be cross-checked."""
    fams = S["families"]
    out = {f: {sc: fams[f]["scenarios"][sc]["metrics"] for sc, _ in SC} for f, _ in FAM}
    for f, _ in FAM:
        out[f]["S4_seed_mean"] = fams[f]["scenarios"]["S4_retrained"]["seed_mean"]
        out[f]["S4_seed_std"] = fams[f]["scenarios"]["S4_retrained"]["seed_std"]
    out["cwru_recall_by_fault"] = {f: fams[f]["recall_by_fault"] for f in ("cwru_normal12k", "cwru_normal48k")}
    out["training_runs"] = pd.read_csv(run / "training_runs.csv")[["unit", "seed", "best_epoch", "best_val_loss", "n_train", "n_val"]].to_dict(orient="records")
    out["compat"] = pd.read_csv(run / "distribution_compatibility.csv").to_dict(orient="records")
    for k in ("rag_kb_v2", "rag_kb_v2_dense_only"):
        out[k] = json.loads((ROOT / f"outputs/evaluation_phase6/{k}/rag_summary.json").read_text())["summary"]
    out["reproduction_max_abs_error_deviation_seed42"] = S["reproduction_max_abs_error_deviation_seed42"]
    (TAB / "numbers.json").write_text(json.dumps(out, indent=1, default=str))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v1")
    a = ap.parse_args()
    run = ROOT / "outputs/generalization/runs" / a.version
    S = json.loads((run / "summary.json").read_text())
    FIG.mkdir(exist_ok=True); TAB.mkdir(exist_ok=True)
    fig_transfer(S); fig_errors(run, S); fig_ims3(run)
    tab_results(S); tab_lead(run); numbers(run, S)
    print("figures:", sorted(p.name for p in FIG.glob("*.pdf")), "tables:", sorted(p.name for p in TAB.glob("*")))


if __name__ == "__main__":
    main()
