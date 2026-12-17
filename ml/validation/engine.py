"""
Cross-validation and benchmark engine.

    python -m ml.validation.engine --kind benchmark --run-id bench_v1 --workers 4
    python -m ml.validation.engine --kind cross_validation --datasets ims_test2 cwru_normal12k

For every fold x model x seed:
  1. scale with RobustScalers fitted on the fold's TRAIN rows (preprocess.scale_fold);
  2. fit the detector on TRAIN rows (deep models early-stop on VAL rows; no labels anywhere);
  3. score every row of the fold;
  4. pick the threshold from VAL scores only (thresholds.select_threshold);
  5. evaluate the scored TEST rows only (metrics.fold_metrics) and keep one record per test sample.
Every model of a run uses the same Fold objects, so the same partitions; each result row carries
the fold's split_sha256 so that this can be checked afterwards.

Output (outputs/validation/runs/<run_id>/, never overwritten):
  manifest.json      configuration, environment, hyper-parameters, status, timings, checksums
  status.json        live status: queued | running | completed | failed, progress
  splits.json        split manifest of every fold (sample-id hashes, runs per partition)
  fold_metrics.csv   one row per dataset x fold x model x seed
  aggregate.json     per dataset x model: mean / std / min / max over folds (+ pooled confusion)
  predictions/<dataset>.csv.gz   one row per scored test sample per model and seed
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from ml.validation import metrics as M
from ml.validation import models as models_mod
from ml.validation import splits as S
from ml.validation.preprocess import scale_fold, windows
from ml.validation.thresholds import METHODS as THRESHOLD_METHODS, select_threshold

ROOT = Path(__file__).resolve().parents[2]
FEATURE_DIR = ROOT / "outputs" / "generalization" / "features"
RUNS_DIR = ROOT / "outputs" / "validation" / "runs"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
KINDS = ("cross_validation", "benchmark")
PROTECTED = [ROOT / "outputs" / "models" / "autoencoder_SHARED.pt",
             ROOT / "data" / "processed" / "bearing_scalers.joblib",
             ROOT / "outputs" / "predictions" / "threshold_definitions.json"]
PRED_COLS = ["run_id", "dataset", "fold_id", "model", "seed", "sample_id", "bearing_id", "source_run", "seq_index",
             "label", "predicted", "score", "threshold", "correct", "outcome", "fault_type"]


@dataclass
class RunConfig:
    kind: str = "benchmark"
    datasets: List[str] = field(default_factory=lambda: list(S.FAMILIES))
    models: List[str] = field(default_factory=lambda: list(models_mod.REGISTRY))
    seeds: List[int] = field(default_factory=lambda: [42, 43, 44])
    threshold_method: str = "val_quantile"
    threshold_params: Dict[str, float] = field(default_factory=lambda: {"quantile": 99.0})
    hyperparameters: Dict[str, Dict] = field(default_factory=dict)   # per-model overrides
    run_id: Optional[str] = None
    workers: int = 1

    def validate(self) -> None:
        errs = []
        if self.kind not in KINDS:
            errs.append(f"kind must be one of {list(KINDS)}")
        bad = [d for d in self.datasets if d not in S.FAMILIES]
        if bad or not self.datasets:
            errs.append(f"unknown datasets {bad}; known: {S.FAMILIES}")
        bad = [m for m in self.models if m not in models_mod.REGISTRY]
        if bad or not self.models:
            errs.append(f"unknown models {bad}; known: {sorted(models_mod.REGISTRY)}")
        if not self.seeds or any(not isinstance(s, int) or s < 0 for s in self.seeds):
            errs.append("seeds must be a non-empty list of non-negative integers")
        if self.threshold_method not in THRESHOLD_METHODS:
            errs.append(f"threshold_method must be one of {sorted(THRESHOLD_METHODS)}")
        q = self.threshold_params.get("quantile")
        if q is not None and not 50.0 <= float(q) < 100.0:
            errs.append("threshold quantile must be in [50, 100)")
        if self.run_id is not None and not RUN_ID_RE.match(self.run_id):
            errs.append("run_id may hold letters, digits, '.', '_' and '-' only (max 64)")
        unknown_hp = [m for m in self.hyperparameters if m not in models_mod.REGISTRY]
        if unknown_hp:
            errs.append(f"hyperparameters for unknown models {unknown_hp}")
        if errs:
            raise ValueError("; ".join(errs))


def new_run_id(kind: str) -> str:
    return f"{kind}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{os.urandom(2).hex()}"


def sha256(p: Path) -> Optional[str]:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def _write_json(p: Path, obj) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, default=_json_default))
    tmp.replace(p)


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, Path):
        return str(o)
    return str(o)


def _seeds_for(model: str, seeds: List[int]) -> List[int]:
    return seeds if models_mod.REGISTRY[model].stochastic else seeds[:1]


# ------------------------------------------------------------------------------------ one fold
def evaluate_fold(fold: S.Fold, cfg: RunConfig, run_id: str) -> Dict[str, object]:
    """All models and seeds on one fold. Returns result rows and prediction records."""
    import torch
    torch.set_num_threads(1)
    d = fold.df
    split = d["split"].to_numpy()
    tr, va, te = split == "train", split == "val", split == "test"
    scored = te & (d["label"].to_numpy() >= 0) & ~d["signal_loss"].to_numpy()
    y = d["label"].to_numpy()[scored] == 1
    manifest = S.split_manifest(fold)
    sf = scale_fold(d)
    # scaler sanity: fitted on the train rows of each group and nothing else
    assert set(sum(sf.scaler_fit_rows.values(), [])) == set(d.loc[tr, "sample_id"])
    xw = None
    seq_len = d[tr | va].groupby("seq_group").size()
    rows, preds = [], []
    for model in cfg.models:
        cls = models_mod.REGISTRY[model]
        suit = models_mod.suitability(model, int(tr.sum()), int(va.sum()), int(seq_len.min()))
        for seed in _seeds_for(model, cfg.seeds):
            base = {"run_id": run_id, "dataset": fold.dataset, "fold_id": fold.fold_id, "model": model, "seed": seed,
                    "label_kind": fold.label_kind, "split_sha256": manifest["split_sha256"],
                    "n_train": int(tr.sum()), "n_val": int(va.sum()), "n_test": int(te.sum()),
                    "n_scored": int(scored.sum()), "caveats": "; ".join(suit["caveats"])}
            if not suit["suitable"]:
                rows.append({**base, "status": "skipped", "skip_reason": suit["reason"]})
                continue
            if cls.input_kind == "window":
                if xw is None:
                    xw = windows(d, sf.x, models_mod.WINDOW)
                x = xw
            else:
                x = sf.x
            det = models_mod.make(model, **cfg.hyperparameters.get(model, {}))
            t0 = time.perf_counter()
            info = det.fit(x[tr], x[va], seed)
            t_fit = time.perf_counter() - t0
            t0 = time.perf_counter()
            s_all = np.asarray(det.score(x), float)
            t_inf = time.perf_counter() - t0
            if s_all.shape != (len(d),):
                raise RuntimeError(f"{model} returned scores of shape {s_all.shape}")
            th = select_threshold(s_all[va], cfg.threshold_method, **cfg.threshold_params)
            thr = th["threshold"]
            s = s_all[scored]
            pred = s > thr
            m = M.fold_metrics(y, pred, s)
            und = m.pop("undefined")
            rows.append({**base, "status": "completed", "skip_reason": "", "threshold": thr,
                         "threshold_method": th["method"], "threshold_params": json.dumps(th["params"]),
                         "val_alarm_rate": th["val_alarm_rate"], **m,
                         "undefined_metrics": json.dumps(und) if und else "",
                         "train_time_s": t_fit, "inference_time_s": t_inf,
                         "inference_ms_per_sample": 1000 * t_inf / len(d),
                         "fit_info": json.dumps(info, default=_json_default)})
            ds = d.loc[scored]
            outcome = np.where(y & pred, "TP", np.where(~y & ~pred, "TN", np.where(pred, "FP", "FN")))
            preds.append(pd.DataFrame({
                "run_id": run_id, "dataset": fold.dataset, "fold_id": fold.fold_id, "model": model, "seed": seed,
                "sample_id": ds["sample_id"].to_numpy(), "bearing_id": ds["bearing_id"].astype(str).to_numpy(),
                "source_run": ds["run_id"].astype(str).to_numpy(), "seq_index": ds["seq_index"].astype(int).to_numpy(),
                "label": y.astype(int), "predicted": pred.astype(int), "score": s, "threshold": thr,
                "correct": (y == pred).astype(int), "outcome": outcome,
                "fault_type": ds["gt_fault_type"].astype(str).to_numpy() if "gt_fault_type" in ds else "",
            }))
    return {"rows": rows, "predictions": pd.concat(preds, ignore_index=True) if preds else pd.DataFrame(columns=PRED_COLS),
            "manifest": manifest}


def _fold_task(args):
    feature_dir, dataset, fold_id, cfg_dict, run_id = args
    cfg = RunConfig(**cfg_dict)
    fold = next(f for f in S.build_family_folds(Path(feature_dir), dataset) if f.fold_id == fold_id)
    return evaluate_fold(fold, cfg, run_id)


# ------------------------------------------------------------------------------------ aggregation
def aggregate_rows(df: pd.DataFrame, first_seed: int) -> List[Dict[str, object]]:
    """Per dataset x model: metrics averaged over seeds inside each fold, then mean / std over folds.
    seed_std_mean = mean over folds of the across-seed standard deviation (stochastic models)."""
    out = []
    ok = df[df["status"] == "completed"]
    for (ds, model), g in ok.groupby(["dataset", "model"], sort=True):
        per_fold = []
        seed_sd = {m: [] for m in M.METRICS}
        for fid, gf in g.groupby("fold_id", sort=True):
            r = {"fold_id": fid}
            for m in M.METRICS + ["train_time_s", "inference_ms_per_sample"]:
                v = gf[m].astype(float).dropna()
                r[m] = float(v.mean()) if len(v) else None
                if m in seed_sd and len(v) > 1:
                    seed_sd[m].append(float(v.std(ddof=1)))
            first = gf[gf["seed"] == first_seed]
            first = first if len(first) else gf.iloc[:1]
            for k in M.COUNTS:
                r[k] = int(first[k].iloc[0])
            per_fold.append(r)
        agg = M.aggregate(per_fold, M.METRICS + ["train_time_s", "inference_ms_per_sample"])
        skipped = df[(df["dataset"] == ds) & (df["model"] == model) & (df["status"] == "skipped")]
        out.append({"dataset": ds, "model": model, "label_kind": g["label_kind"].iloc[0],
                    "n_folds": agg.pop("n_folds"), "seeds": sorted(int(s) for s in g["seed"].unique()),
                    "metrics": {m: agg[m] for m in M.METRICS},
                    "train_time_s": agg["train_time_s"], "inference_ms_per_sample": agg["inference_ms_per_sample"],
                    "pooled_confusion": {**agg["pooled_confusion"], "seed": first_seed if
                                         first_seed in set(g["seed"]) else int(g["seed"].iloc[0])},
                    "seed_std_mean": {m: (float(np.mean(v)) if v else None) for m, v in seed_sd.items()},
                    "skipped_folds": skipped["fold_id"].tolist(),
                    "caveats": sorted({c for c in g["caveats"].fillna("") for c in c.split("; ") if c})})
    return out


# ------------------------------------------------------------------------------------ run
def run(cfg: RunConfig, runs_dir: Optional[Path] = None, feature_dir: Optional[Path] = None,
        run_dir: Optional[Path] = None) -> Path:
    cfg.validate()
    runs_dir = Path(runs_dir) if runs_dir is not None else RUNS_DIR
    feature_dir = Path(feature_dir) if feature_dir is not None else FEATURE_DIR
    run_id = cfg.run_id or new_run_id(cfg.kind)
    cfg.run_id = run_id
    out = run_dir or runs_dir / run_id
    if out.exists() and any(out.iterdir()) and not (out / "status.json").exists():
        raise FileExistsError(f"{out} exists; runs are never overwritten")
    if (out / "status.json").exists() and json.loads((out / "status.json").read_text())["status"] != "queued":
        raise FileExistsError(f"{out} exists; runs are never overwritten")
    out.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    protected_before = {str(p.relative_to(ROOT)): sha256(p) for p in PROTECTED}
    gen_runs = ROOT / "outputs" / "generalization" / "runs"
    gen_before = {str(p.relative_to(ROOT)): sha256(p) for p in sorted(gen_runs.glob("*/*")) if p.is_file()}
    manifest = {
        "run_id": run_id, "kind": cfg.kind, "status": "running", "created_utc": started, "finished_utc": None,
        "config": asdict(cfg), "git_commit": git_commit(),
        "environment": _environment(),
        "models": {m: {**models_mod.REGISTRY[m].describe(), "hyperparameters":
                       {**models_mod.REGISTRY[m].default_hyperparameters(), **cfg.hyperparameters.get(m, {})}}
                   for m in cfg.models},
        "threshold": {"method": cfg.threshold_method, "params": cfg.threshold_params,
                      "description": THRESHOLD_METHODS[cfg.threshold_method], "selected_on": "validation partition only"},
        "features": list(S.FEATURES), "feature_selection": "none (fixed production inputs)",
        "scaling": "RobustScaler per scaler group, fitted on training rows only",
        "feature_tables_sha256": {p.name: sha256(p) for p in sorted(Path(feature_dir).glob("*.csv.gz"))},
        "leakage_rules": LEAKAGE_RULES,
        "error": None,
    }
    _write_json(out / "manifest.json", manifest)
    folds = S.build_folds(feature_dir, cfg.datasets)
    total = sum(len(_seeds_for(m, cfg.seeds)) for m in cfg.models) * len(folds)
    status = {"run_id": run_id, "kind": cfg.kind, "status": "running", "started_utc": started,
              "updated_utc": started, "progress": {"done": 0, "total": total, "unit": "fold x model x seed"},
              "current": None, "error": None}
    _write_json(out / "status.json", status)
    _write_json(out / "splits.json", [S.split_manifest(f) for f in folds])
    rows, preds = [], {}
    try:
        tasks = [(str(feature_dir), f.dataset, f.fold_id, asdict(cfg), run_id) for f in folds]
        per_fold = len(tasks) and total // len(tasks)
        if cfg.workers > 1:
            with ProcessPoolExecutor(max_workers=cfg.workers) as ex:
                results = ex.map(_fold_task, tasks)
                for (_, ds, fid, _, _), res in zip(tasks, results):
                    _collect(res, rows, preds)
                    _progress(out, status, per_fold, f"{ds}/{fid}")
        else:
            for f in folds:
                status["current"] = f.key
                _write_json(out / "status.json", status)
                _collect(evaluate_fold(f, cfg, run_id), rows, preds)
                _progress(out, status, per_fold, f.key)
        fm = pd.DataFrame(rows).sort_values(["dataset", "fold_id", "model", "seed"]).reset_index(drop=True)
        fm.to_csv(out / "fold_metrics.csv", index=False)
        _write_json(out / "aggregate.json", {"run_id": run_id, "aggregation":
                    "metrics averaged over seeds within each fold, then mean / sample std (ddof=1) over folds; "
                    "undefined fold values are excluded and counted in n_defined",
                    "results": aggregate_rows(fm, cfg.seeds[0])})
        (out / "predictions").mkdir(exist_ok=True)
        for ds, parts in preds.items():
            pd.concat(parts, ignore_index=True).to_csv(out / "predictions" / f"{ds}.csv.gz", index=False,
                                                       float_format="%.8g",
                                                       compression={"method": "gzip", "mtime": 0})
        manifest["status"] = "completed"
    except Exception as exc:  # noqa: BLE001
        manifest["status"] = "failed"
        manifest["error"] = {"type": type(exc).__name__, "message": str(exc),
                             "traceback": traceback.format_exc(limit=5)}
        status["error"] = manifest["error"]["message"]
    manifest["finished_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    after = {str(p.relative_to(ROOT)): sha256(p) for p in PROTECTED}
    gen_after = {str(p.relative_to(ROOT)): sha256(p) for p in sorted(gen_runs.glob("*/*")) if p.is_file()}
    manifest["protected_artifacts_sha256"] = protected_before
    manifest["protected_artifacts_unchanged"] = after == protected_before
    manifest["generalization_runs_unchanged"] = gen_after == gen_before
    manifest["fold_split_sha256"] = {f.key: S.split_manifest(f)["split_sha256"] for f in folds}
    _write_json(out / "manifest.json", manifest)
    status.update({"status": manifest["status"], "current": None,
                   "updated_utc": manifest["finished_utc"], "finished_utc": manifest["finished_utc"]})
    _write_json(out / "status.json", status)
    return out


def _collect(res, rows, preds):
    rows.extend(res["rows"])
    if len(res["predictions"]):
        preds.setdefault(res["predictions"]["dataset"].iloc[0], []).append(res["predictions"])


def _progress(out: Path, status: Dict, n: int, key: str) -> None:
    status["progress"]["done"] += n
    status["updated_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    status["last_completed"] = key
    _write_json(out / "status.json", status)


def _environment() -> Dict[str, str]:
    import sklearn
    import torch
    return {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__,
            "sklearn": sklearn.__version__, "torch": torch.__version__, "platform": platform.platform()}


LEAKAGE_RULES = [
    "Partitions are fixed per fold before any model sees data; every model of a run uses the same folds.",
    "IMS: per-bearing chronological order - every training and validation snapshot precedes every test snapshot.",
    "CWRU: whole recordings per partition; the test load is never used for fitting; train and val use different recordings.",
    "FEMTO: the test bearing is never used for fitting; train and val come from the other bearing of the same condition.",
    "Training and validation partitions hold normal data only and carry no labels.",
    "Scalers are fitted on training rows only (per scaler group) and applied unchanged to val and test.",
    "Feature selection: none - the three production features are fixed in advance.",
    "Sequence windows are built inside one sequence of one partition; no window contains a future or cross-partition row.",
    "Thresholds are selected from validation scores only; test labels and test scores are never used for tuning.",
    "Test labels are used once, after thresholding, to compute metrics and prediction records.",
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", default="benchmark", choices=KINDS)
    ap.add_argument("--datasets", nargs="+", default=None)
    ap.add_argument("--models", nargs="+", default=None)
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    ap.add_argument("--threshold-method", default="val_quantile")
    ap.add_argument("--quantile", type=float, default=99.0)
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    models = a.models or (list(models_mod.REGISTRY) if a.kind == "benchmark" else ["autoinfra_autoencoder"])
    params = {"quantile": a.quantile} if a.threshold_method == "val_quantile" else {}
    cfg = RunConfig(kind=a.kind, datasets=a.datasets or list(S.FAMILIES), models=models, seeds=a.seeds,
                    threshold_method=a.threshold_method, threshold_params=params, run_id=a.run_id, workers=a.workers)
    out = run(cfg)
    man = json.loads((out / "manifest.json").read_text())
    print(f"{man['status']}: {out}")
    if man["error"]:
        print(man["error"]["traceback"])
        raise SystemExit(1)


if __name__ == "__main__":
    main()
