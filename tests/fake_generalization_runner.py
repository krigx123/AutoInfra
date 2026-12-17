"""Stand-in for `python -m ml.generalization.run` / `summarize` in tests/test_dataset_runs.py.

It trains nothing. It writes the same files the real commands write (manifest.json, summary.json)
with clearly synthetic placeholder values, so the orchestration can be tested in seconds.

    python fake_generalization_runner.py run|summarize <gen_dir> <version> <family>

Environment: FAKE_FAIL=<family,...> makes `run` exit 1 for those families; FAKE_SLEEP=<s> sleeps
between units; FAKE_BAD_MANIFEST=<family,...> writes a manifest whose status is not "completed".
"""
import json
import os
import sys
import time
from pathlib import Path

UNITS = {"cwru_normal12k": 4, "cwru_normal48k": 4, "femto": 6}
LABEL_KIND = {"cwru_normal12k": "real", "cwru_normal48k": "real"}
SCENARIOS = ["S1_zero_shot", "S2_target_scaling", "S3_target_threshold", "S4_retrained"]


def metrics():
    return {"tp": 1, "fp": 1, "fn": 1, "tn": 1, "n_pos": 2, "n_neg": 2, "precision": 0.5, "recall": 0.5,
            "f1": 0.5, "fpr": 0.5, "roc_auc": None, "pr_auc": None}


def main():
    phase, gen, version, family = sys.argv[1:5]
    run = Path(gen) / "runs" / version
    if phase == "run":
        if run.exists() and any(run.iterdir()):
            print(f"{run} exists; choose a new --version (runs are never overwritten)")
            sys.exit(1)
        (run / "models").mkdir(parents=True, exist_ok=True)
        n = UNITS.get(family, 1)
        for i in range(n):
            time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
            if family in os.environ.get("FAKE_FAIL", "").split(",") and i == n - 1:
                print("Traceback: synthetic failure for the test")
                sys.exit(1)
            print(f"{family}_u{i}: done (10 rows)", flush=True)
        status = "broken" if family in os.environ.get("FAKE_BAD_MANIFEST", "").split(",") else "completed"
        units = [{"name": f"{family}_u{i}", "family": family, "label_kind": LABEL_KIND.get(family, "proxy"),
                  "protocol": "synthetic", "n_rows": 10, "splits": {"train": 3, "val": 2, "test": 5},
                  "scored_pos": 2, "scored_neg": 2} for i in range(n)]
        (run / "manifest.json").write_text(json.dumps({
            "version": version, "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
            "git_commit": "test", "seeds": [1], "scenarios": SCENARIOS, "units": units, "status": status,
            "protected_artifacts_unchanged": True, "threshold_quantile": 99.0, "persistence_windows": 3,
            "source_model": {"checkpoint": "synthetic", "scaler": "GLOBAL", "threshold": 1.0}}))
    else:
        man = json.loads((run / "manifest.json").read_text())
        sc = {s: {"metrics": metrics(), "histogram": {"val": [], "test_normal": [], "test_anomalous": []},
                  "lead_times": []} for s in SCENARIOS}
        sc["S4_retrained"].update(seed_mean={"f1": 0.5}, seed_std={"f1": 0.0})
        (run / "summary.json").write_text(json.dumps({
            "version": version, "seeds": man["seeds"], "histogram_log10_bins": [],
            "families": {family: {"label": family, "label_kind": LABEL_KIND.get(family, "proxy"),
                                  "units": man["units"], "scenarios": sc}}}))


if __name__ == "__main__":
    main()
