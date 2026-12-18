"""
Phase 6 / ML evaluation with proxy labels.

The IMS dataset has no per-snapshot fault labels. We use a stated proxy:
  * positives  = the last K test-split snapshots of BRG-01 (the bearing that failed, outer race),
  * negatives  = every test-split snapshot of BRG-02, BRG-03, BRG-04 ("healthy controls"),
  * the earlier BRG-01 test snapshots (before the last K) are an unlabelled transition and are
    excluded in the primary protocol; the "strict" protocol counts them as negatives.
Snapshots with near-zero signal (RMS < 0.01 g, rig stopped / sensor dropout) are excluded by
default because their alarms are not about vibration (a variant keeps them).

Detection lead time = hours between the first *persistent* alarm on BRG-01 (first run of P
consecutive anomalous snapshots) and the end of the run (last snapshot). We also report the lead
time to the first DAQ clipping event, a second, earlier reference point for "failure".

Outputs: outputs/evaluation_phase6/ml/*.csv|json|png
Run:     python -m evaluation.eval_ml
"""

from __future__ import annotations

from typing import Dict, List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from evaluation.common import load_predictions, out_dir, run_metadata, write_json  # noqa: E402

K_VALUES = [50, 100, 200, 300]
PERSISTENCE = [3, 6]
FAILED = "BRG-01"


def proxy_sets(df: pd.DataFrame, k: int, strict: bool, keep_signal_loss: bool) -> pd.DataFrame:
    test = df[df["split"] == "test"].copy()
    if not keep_signal_loss:
        test = test[~test["signal_loss"]]
    f = test[test["bearing_id"] == FAILED].sort_values("timestamp")
    pos = f.tail(k).assign(label=1)
    rest = f.iloc[: max(len(f) - k, 0)].assign(label=0)
    ctrl = test[test["bearing_id"] != FAILED].assign(label=0)
    parts = [pos, ctrl] + ([rest] if strict else [])
    return pd.concat(parts, ignore_index=True)


def scores(s: pd.DataFrame) -> Dict[str, float]:
    y, p = s["label"].astype(int), s["is_anomaly"].astype(int)
    tp = int(((y == 1) & (p == 1)).sum()); fp = int(((y == 0) & (p == 1)).sum())
    fn = int(((y == 1) & (p == 0)).sum()); tn = int(((y == 0) & (p == 0)).sum())
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    ctrl = s[s["bearing_id"] != FAILED]
    # ROC-AUC of the raw reconstruction error (threshold-free ranking quality); needs both classes.
    auc = float("nan")
    if "reconstruction_error" in s.columns and 0 < int(y.sum()) < len(y):
        from sklearn.metrics import roc_auc_score
        auc = float(roc_auc_score(y, s["reconstruction_error"].astype(float)))
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": prec, "recall": rec, "f1": f1,
            "fnr": fn / (tp + fn) if tp + fn else 0.0, "roc_auc": auc,
            "fpr_controls": float(ctrl["is_anomaly"].mean()) if len(ctrl) else float("nan"),
            "n_positive": int((y == 1).sum()), "n_negative": int((y == 0).sum())}


def first_persistent_alarm(g: pd.DataFrame, p: int):
    flags = g["is_anomaly"].to_numpy()
    run = 0
    for i, f in enumerate(flags):
        run = run + 1 if f else 0
        if run >= p:
            return g["timestamp"].iloc[i - p + 1]
    return None


def lead_times(df: pd.DataFrame) -> List[Dict]:
    end = df["timestamp"].max()
    rows = []
    for bearing, g in df.groupby("bearing_id"):
        g = g[~g["signal_loss"]].sort_values("timestamp")
        clip = g.loc[g["clipping_flag"], "timestamp"]
        first_clip = clip.min() if len(clip) else None
        for p in PERSISTENCE:
            # alarms are only meaningful after the training/validation period
            t = first_persistent_alarm(g[g["split"] == "test"], p)
            rows.append({
                "bearing_id": bearing, "persistence_windows": p,
                "first_persistent_alarm": t,
                "end_of_run": end,
                "lead_time_to_end_h": round((end - t).total_seconds() / 3600, 2) if t is not None else None,
                "first_clipping": first_clip,
                "lead_time_to_first_clipping_h": round((first_clip - t).total_seconds() / 3600, 2)
                if (t is not None and first_clip is not None) else None,
                "role": "failed bearing" if bearing == FAILED else "control (false persistent alarm if set)",
            })
    return rows


def main() -> None:
    od = out_dir("ml")
    rows = []
    for approach in ("shared", "bearingwise"):
        df = load_predictions(approach)
        for k in K_VALUES:
            for strict in (False, True):
                for keep_sl in (False, True):
                    s = scores(proxy_sets(df, k, strict, keep_sl))
                    rows.append({"approach": approach, "K": k,
                                 "protocol": "strict" if strict else "primary",
                                 "signal_loss": "kept" if keep_sl else "excluded", **s})
    res = pd.DataFrame(rows)
    res.round(4).to_csv(od / "proxy_label_metrics.csv", index=False)

    lt = pd.DataFrame([{**r, "approach": a} for a in ("shared", "bearingwise") for r in lead_times(load_predictions(a))])
    lt.to_csv(od / "detection_lead_time.csv", index=False)

    primary = res[(res.protocol == "primary") & (res.signal_loss == "excluded")]
    write_json(od / "ml_summary.json", {
        "proxy_label_definition": __doc__.split("Detection lead time")[0].strip(),
        "primary_results": primary.round(4).to_dict(orient="records"),
        "lead_time": lt.to_dict(orient="records"),
        "run": run_metadata(),
    })

    # plots: P/R/F1 vs K, confusion matrices (shared, primary), lead-time timeline
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    for ax, approach in zip(axes, ("shared", "bearingwise")):
        p = primary[primary.approach == approach]
        for m, c in (("precision", "#6F9FD8"), ("recall", "#D9A441"), ("f1", "#7FA89B"), ("fpr_controls", "#E0524F")):
            ax.plot(p["K"], p[m], marker="o", label=m, color=c)
        ax.set_title(f"{approach} autoencoder (primary protocol)"); ax.set_xlabel("K (last BRG-01 snapshots labelled faulty)")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("score"); axes[0].legend()
    fig.tight_layout(); fig.savefig(od / "metrics_vs_K.png", dpi=130); plt.close(fig)

    fig, axes = plt.subplots(1, len(K_VALUES), figsize=(3.2 * len(K_VALUES), 3.2))
    for ax, k in zip(axes, K_VALUES):
        r = primary[(primary.approach == "shared") & (primary.K == k)].iloc[0]
        cm = np.array([[r.tn, r.fp], [r.fn, r.tp]])
        ax.imshow(cm, cmap="Blues")
        for (i, j), v in np.ndenumerate(cm):
            ax.text(j, i, int(v), ha="center", va="center", color="black" if cm[i, j] < cm.max() / 2 else "white")
        ax.set_xticks([0, 1], ["pred normal", "pred anomaly"]); ax.set_yticks([0, 1], ["healthy", "faulty"])
        ax.set_title(f"shared AE, K={k}")
    fig.tight_layout(); fig.savefig(od / "confusion_matrices_shared.png", dpi=130); plt.close(fig)

    df = load_predictions("shared")
    g = df[(df.bearing_id == FAILED) & ~df.signal_loss]
    fig, ax = plt.subplots(figsize=(11, 3.5))
    ax.semilogy(g.timestamp, g.reconstruction_error, lw=0.8, color="#5A6672")
    ax.axhline(g.selected_threshold.iloc[0], color="#D9A441", ls="--", label="Q99 threshold")
    for p, c in zip(PERSISTENCE, ("#E0524F", "#9A8FBF")):
        t = lt[(lt.approach == "shared") & (lt.bearing_id == FAILED) & (lt.persistence_windows == p)]["first_persistent_alarm"].iloc[0]
        if t is not None and not pd.isna(t):
            ax.axvline(t, color=c, label=f"first persistent alarm (P={p})")
    ax.axvline(df.timestamp.max(), color="black", label="end of run")
    ax.set_title("BRG-01 reconstruction error and first persistent alarm (shared AE)"); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(od / "lead_time_BRG01.png", dpi=130); plt.close(fig)

    print(primary[["approach", "K", "precision", "recall", "f1", "fnr", "roc_auc", "fpr_controls"]].round(3).to_string(index=False))
    print(lt[["approach", "bearing_id", "persistence_windows", "first_persistent_alarm", "lead_time_to_end_h",
              "lead_time_to_first_clipping_h"]].to_string(index=False))


if __name__ == "__main__":
    main()
