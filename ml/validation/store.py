"""
Read access to stored validation / benchmark runs and a single-slot background runner.

Results are served exactly as engine.run wrote them; nothing is recomputed. Undefined metric values
(NaN in CSV) are returned as None. Errors raise StoreError(http_status, message), which the API maps
to {"detail": message} with that status - the convention of the rest of the AutoInfra API.
"""
from __future__ import annotations

import json
import math
import os
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from ml.validation import engine, models as models_mod, splits as S

OUTCOMES = ("TP", "FP", "TN", "FN")
MAX_PAGE = 5000


class StoreError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def runs_dir() -> Path:
    return Path(os.environ.get("AUTOINFRA_VALIDATION_RUNS", engine.RUNS_DIR))


def _run_path(run_id: str) -> Path:
    if not engine.RUN_ID_RE.match(run_id or ""):
        raise StoreError(404, f"No validation run '{run_id}'.")
    p = runs_dir() / run_id
    if not (p / "status.json").exists() and not (p / "manifest.json").exists():
        raise StoreError(404, f"No validation run '{run_id}'.")
    return p


def _clean(v):
    if isinstance(v, float) and math.isnan(v):
        return None
    if hasattr(v, "item"):
        v = v.item()
        if isinstance(v, float) and math.isnan(v):
            return None
    return v


def _records(df: pd.DataFrame) -> List[Dict]:
    return [{k: _clean(v) for k, v in r.items()} for r in df.to_dict(orient="records")]


# ---------------------------------------------------------------------------------- active runs
_ACTIVE: Dict[str, threading.Thread] = {}
_LOCK = threading.Lock()


def status(run_id: str) -> Dict:
    p = _run_path(run_id)
    st = json.loads((p / "status.json").read_text()) if (p / "status.json").exists() else \
        {"run_id": run_id, "status": json.loads((p / "manifest.json").read_text())["status"]}
    if st["status"] in ("queued", "running"):
        t = _ACTIVE.get(run_id)
        if t is None or not t.is_alive():
            # nobody in this process is executing it: either another process (CLI) owns it or it died
            st["note"] = ("Not executed by this API process: started from the command line, or interrupted "
                          "by a restart. The status is the last one the run wrote.")
    return st


def list_runs(kind: Optional[str] = None, status_filter: Optional[str] = None) -> List[Dict]:
    out = []
    root = runs_dir()
    if not root.exists():
        return out
    for p in sorted(root.iterdir()):
        if not p.is_dir() or not engine.RUN_ID_RE.match(p.name):
            continue
        man = json.loads((p / "manifest.json").read_text()) if (p / "manifest.json").exists() else {}
        try:
            st = status(p.name)
        except StoreError:
            continue
        cfg = man.get("config") or st.get("config") or {}
        row = {"run_id": p.name, "kind": man.get("kind", st.get("kind")), "status": st["status"],
               "created_utc": man.get("created_utc", st.get("queued_utc")), "finished_utc": man.get("finished_utc"),
               "datasets": cfg.get("datasets"), "models": cfg.get("models"), "seeds": cfg.get("seeds"),
               "threshold_method": cfg.get("threshold_method"), "progress": st.get("progress"),
               "git_commit": man.get("git_commit")}
        if (kind is None or row["kind"] == kind) and (status_filter is None or row["status"] == status_filter):
            out.append(row)
    return sorted(out, key=lambda r: r["created_utc"] or "", reverse=True)


def latest_completed(kind: str) -> str:
    runs = list_runs(kind=kind, status_filter="completed")
    if not runs:
        raise StoreError(404, f"No completed {kind} run. Start one with POST /validation"
                              f"{'/benchmark' if kind == 'benchmark' else ''}/runs or "
                              f"`python -m ml.validation.engine --kind {kind}`.")
    return runs[0]["run_id"]


def start_run(cfg: engine.RunConfig) -> Dict:
    """Queue a run and execute it in a background thread. One run at a time per API process."""
    try:
        cfg.validate()
    except ValueError as exc:
        raise StoreError(422, str(exc))
    with _LOCK:
        busy = [r for r, t in _ACTIVE.items() if t.is_alive()]
        if busy:
            raise StoreError(409, f"Run '{busy[0]}' is still running; wait for it to finish.")
        cfg.run_id = cfg.run_id or engine.new_run_id(cfg.kind)
        out = runs_dir() / cfg.run_id
        if out.exists():
            raise StoreError(409, f"Run '{cfg.run_id}' already exists; runs are never overwritten.")
        out.mkdir(parents=True)
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        st = {"run_id": cfg.run_id, "kind": cfg.kind, "status": "queued", "queued_utc": now, "updated_utc": now,
              "progress": {"done": 0, "total": None, "unit": "fold x model x seed"}, "error": None,
              "config": asdict(cfg)}
        (out / "status.json").write_text(json.dumps(st, indent=2))
        t = threading.Thread(target=_execute, args=(cfg, out), name=f"validation-{cfg.run_id}", daemon=True)
        _ACTIVE[cfg.run_id] = t
        t.start()
    return st


def _execute(cfg: engine.RunConfig, out: Path) -> None:
    try:
        engine.run(cfg, run_dir=out, feature_dir=engine.FEATURE_DIR)
    except Exception as exc:  # noqa: BLE001  (engine.run records model errors itself; this is a last resort)
        st = json.loads((out / "status.json").read_text())
        st.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        (out / "status.json").write_text(json.dumps(st, indent=2))


def wait(run_id: str, timeout: float = 600) -> Dict:
    t = _ACTIVE.get(run_id)
    if t is not None:
        t.join(timeout)
    return status(run_id)


# ---------------------------------------------------------------------------------- results
def _completed(run_id: str) -> Path:
    p = _run_path(run_id)
    st = status(run_id)["status"]
    if st != "completed":
        raise StoreError(409, f"Run '{run_id}' is {st}; results are available once it has completed.")
    return p


def run_detail(run_id: str) -> Dict:
    p = _run_path(run_id)
    man = json.loads((p / "manifest.json").read_text()) if (p / "manifest.json").exists() else None
    return {"run_id": run_id, "status": status(run_id), "manifest": man,
            "files": sorted(str(f.relative_to(engine.ROOT)) if f.is_relative_to(engine.ROOT) else f.name
                            for f in p.rglob("*") if f.is_file())}


def _check(name: str, value: Optional[str], allowed) -> None:
    if value is not None and value not in allowed:
        raise StoreError(404, f"No {name} '{value}' in this run.")


def fold_results(run_id: str, dataset: Optional[str] = None, model: Optional[str] = None,
                 fold_id: Optional[str] = None) -> List[Dict]:
    df = pd.read_csv(_completed(run_id) / "fold_metrics.csv")
    _check("dataset", dataset, set(df["dataset"]))
    _check("model", model, set(df["model"]))
    _check("fold", fold_id, set(df["fold_id"]))
    for col, v in (("dataset", dataset), ("model", model), ("fold_id", fold_id)):
        if v is not None:
            df = df[df[col] == v]
    recs = _records(df)
    for r in recs:
        for k in ("undefined_metrics", "fit_info", "threshold_params"):
            r[k] = json.loads(r[k]) if r.get(k) else ({} if k != "threshold_params" else None)
        r["caveats"] = [c for c in (r.get("caveats") or "").split("; ") if c]
    return recs


def aggregate(run_id: str, dataset: Optional[str] = None, model: Optional[str] = None) -> Dict:
    agg = json.loads((_completed(run_id) / "aggregate.json").read_text())
    res = agg["results"]
    _check("dataset", dataset, {r["dataset"] for r in res})
    _check("model", model, {r["model"] for r in res})
    agg["results"] = [r for r in res if (dataset is None or r["dataset"] == dataset)
                      and (model is None or r["model"] == model)]
    return agg


def confusion(run_id: str, dataset: str, model: str, fold_id: Optional[str] = None,
              seed: Optional[int] = None) -> Dict:
    rows = [r for r in fold_results(run_id, dataset, model, fold_id) if r["status"] == "completed"]
    if seed is not None:
        rows = [r for r in rows if r["seed"] == seed]
        if not rows:
            raise StoreError(404, f"No seed {seed} for this model in this run.")
    mats = [{"fold_id": r["fold_id"], "seed": r["seed"], "threshold": r["threshold"],
             "matrix": {"tp": r["tp"], "fp": r["fp"], "fn": r["fn"], "tn": r["tn"]},
             "layout": [["tn", "fp"], ["fn", "tp"]], "n_pos": r["n_pos"], "n_neg": r["n_neg"]} for r in rows]
    seeds = sorted({m["seed"] for m in mats})
    pooled = {}
    for s in seeds:
        ms = [m["matrix"] for m in mats if m["seed"] == s]
        pooled[str(s)] = {k: int(sum(m[k] for m in ms)) for k in ("tp", "fp", "fn", "tn")}
    return {"run_id": run_id, "dataset": dataset, "model": model, "rows": "actual (0 normal, 1 anomalous)",
            "columns": "predicted (0 normal, 1 anomalous)", "per_fold": mats, "pooled_over_folds_by_seed": pooled}


def predictions(run_id: str, dataset: str, fold_id: Optional[str] = None, model: Optional[str] = None,
                seed: Optional[int] = None, outcome: Optional[str] = None, correct: Optional[bool] = None,
                limit: int = 100, offset: int = 0) -> Dict:
    p = _completed(run_id) / "predictions" / f"{dataset}.csv.gz"
    if not engine.RUN_ID_RE.match(dataset) or not p.exists():
        raise StoreError(404, f"No predictions for dataset '{dataset}' in run '{run_id}'.")
    if outcome is not None and outcome not in OUTCOMES:
        raise StoreError(422, f"outcome must be one of {list(OUTCOMES)}")
    if not (1 <= limit <= MAX_PAGE) or offset < 0:
        raise StoreError(422, f"limit must be 1-{MAX_PAGE} and offset >= 0")
    df = pd.read_csv(p, dtype={"fault_type": str, "bearing_id": str, "source_run": str}, keep_default_na=False,
                     na_values=[""])
    _check("fold", fold_id, set(df["fold_id"]))
    _check("model", model, set(df["model"]))
    if fold_id is not None:
        df = df[df["fold_id"] == fold_id]
    if model is not None:
        df = df[df["model"] == model]
    if seed is not None:
        df = df[df["seed"] == seed]
    if outcome is not None:
        df = df[df["outcome"] == outcome]
    if correct is not None:
        df = df[df["correct"] == int(correct)]
    counts = df["outcome"].value_counts().reindex(list(OUTCOMES), fill_value=0).astype(int).to_dict()
    page = df.iloc[offset:offset + limit].copy()
    page["correct"] = page["correct"].astype(bool)
    return {"run_id": run_id, "dataset": dataset, "total": int(len(df)), "offset": offset, "limit": limit,
            "outcome_counts": counts, "items": _records(page)}


def split_manifests(run_id: str, dataset: Optional[str] = None) -> List[Dict]:
    p = _run_path(run_id) / "splits.json"
    if not p.exists():
        raise StoreError(409, f"Run '{run_id}' has not built its splits yet.")
    sp = json.loads(p.read_text())
    _check("dataset", dataset, {s["dataset"] for s in sp})
    return [s for s in sp if dataset is None or s["dataset"] == dataset]


def model_catalogue() -> List[Dict]:
    return [{**cls.describe(), "role": "autoinfra" if name == "autoinfra_autoencoder" else "baseline",
             "runs_per_fold": "one per seed" if cls.stochastic else "one (deterministic)"}
            for name, cls in models_mod.REGISTRY.items()]


def dataset_catalogue() -> List[Dict]:
    return S.describe_families(engine.FEATURE_DIR)
