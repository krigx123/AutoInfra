"""
Model validation, cross-validation, prediction verification and benchmarking (ml/validation/).

  GET  /validation/models                         detectors, hyper-parameters, score orientation
  GET  /validation/datasets                       fold definitions of the seven dataset families
  POST /validation/runs                           start a cross-validation run (202)
  GET  /validation/runs                           list runs (?kind=&status=)
  GET  /validation/runs/{run_id}                  manifest: configuration, environment, checksums
  GET  /validation/runs/{run_id}/status           queued | running | completed | failed, progress
  GET  /validation/runs/{run_id}/folds            fold-wise metrics (?dataset=&model=&fold_id=)
  GET  /validation/runs/{run_id}/aggregate        mean / std over folds (?dataset=&model=)
  GET  /validation/runs/{run_id}/confusion        confusion matrices (?dataset=&model= required)
  GET  /validation/runs/{run_id}/predictions      per-sample records (?dataset= required, outcome=FP|FN|...)
  GET  /validation/runs/{run_id}/splits           split manifests
  GET  /validation/benchmark/models               the seven benchmarked detectors
  POST /validation/benchmark/runs                 start a benchmark run (202)
  GET  /validation/benchmark/results              aggregate + fold results of a benchmark (default: newest)
  GET  /validation/scenarios                      S1-S4 generalisation scenario comparison (saved run)

Results are served as the engine stored them. Reading needs evaluation:read; starting a run also
needs model:score (it trains and scores models). Contract: docs/validation/API_CONTRACT.md.
Kept separate from Fleet Overview: this router imports nothing from the fleet / telemetry code.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from auth.deps import require
from auth.permissions import P
from ml.validation import engine, models as models_mod, scenarios, splits as S, store

router = APIRouter(prefix="/validation", tags=["validation"], dependencies=[Depends(require(P.EVALUATION_READ))])
_start = [Depends(require(P.EVALUATION_READ, P.MODEL_SCORE))]


def _call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except store.StoreError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)


class Threshold(BaseModel):
    method: str = Field("val_quantile", description="val_quantile | val_robust_z")
    quantile: Optional[float] = Field(99.0, description="percentile for val_quantile, in [50, 100)")
    k: Optional[float] = Field(None, description="MAD multiplier for val_robust_z")


class RunRequest(BaseModel):
    datasets: Optional[List[str]] = Field(None, description="dataset families; default all seven")
    models: Optional[List[str]] = Field(None, description="default: autoinfra_autoencoder (CV) or all seven (benchmark)")
    seeds: List[int] = Field(default_factory=lambda: [42], description="seeds for stochastic models")
    threshold: Threshold = Field(default_factory=Threshold)
    hyperparameters: Dict[str, Dict] = Field(default_factory=dict, description="per-model overrides")
    run_id: Optional[str] = Field(None, description="optional; letters, digits, . _ - (max 64)")
    workers: int = Field(1, ge=1, le=8, description="parallel fold workers")


def _config(req: RunRequest, kind: str) -> engine.RunConfig:
    t = req.threshold
    params = {"quantile": t.quantile if t.quantile is not None else 99.0} if t.method == "val_quantile" else \
        ({"k": t.k} if t.k is not None else {})
    default_models = list(models_mod.REGISTRY) if kind == "benchmark" else ["autoinfra_autoencoder"]
    return engine.RunConfig(kind=kind, datasets=req.datasets or list(S.FAMILIES), models=req.models or default_models,
                            seeds=req.seeds, threshold_method=t.method, threshold_params=params,
                            hyperparameters=req.hyperparameters, run_id=req.run_id, workers=req.workers)


# ------------------------------------------------------------------------------- catalogue
@router.get("/models")
def list_models():
    return {"models": store.model_catalogue(), "score_orientation": "higher = more anomalous for every model",
            "threshold_methods": engine.THRESHOLD_METHODS}


@router.get("/datasets")
def list_datasets():
    try:
        return {"datasets": store.dataset_catalogue(), "leakage_rules": engine.LEAKAGE_RULES}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Feature tables missing: run `python -m ml.generalization.extract`.")


# ------------------------------------------------------------------------------- runs
@router.post("/runs", status_code=202, dependencies=_start)
def start_cross_validation(req: RunRequest):
    return _call(store.start_run, _config(req, "cross_validation"))


@router.get("/runs")
def list_runs(kind: Optional[str] = Query(None, pattern="^(cross_validation|benchmark)$"),
              status: Optional[str] = Query(None, pattern="^(queued|running|completed|failed)$")):
    return {"runs": store.list_runs(kind, status)}


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    return _call(store.run_detail, run_id)


@router.get("/runs/{run_id}/status")
def get_status(run_id: str):
    return _call(store.status, run_id)


@router.get("/runs/{run_id}/folds")
def get_folds(run_id: str, dataset: Optional[str] = None, model: Optional[str] = None, fold_id: Optional[str] = None):
    return {"run_id": run_id, "folds": _call(store.fold_results, run_id, dataset, model, fold_id)}


@router.get("/runs/{run_id}/aggregate")
def get_aggregate(run_id: str, dataset: Optional[str] = None, model: Optional[str] = None):
    return _call(store.aggregate, run_id, dataset, model)


@router.get("/runs/{run_id}/confusion")
def get_confusion(run_id: str, dataset: str, model: str, fold_id: Optional[str] = None, seed: Optional[int] = None):
    return _call(store.confusion, run_id, dataset, model, fold_id, seed)


@router.get("/runs/{run_id}/predictions")
def get_predictions(run_id: str, dataset: str, fold_id: Optional[str] = None, model: Optional[str] = None,
                    seed: Optional[int] = None, outcome: Optional[str] = None, correct: Optional[bool] = None,
                    limit: int = Query(100, ge=1, le=store.MAX_PAGE), offset: int = Query(0, ge=0)):
    return _call(store.predictions, run_id, dataset, fold_id, model, seed, outcome, correct, limit, offset)


@router.get("/runs/{run_id}/splits")
def get_splits(run_id: str, dataset: Optional[str] = None):
    return {"run_id": run_id, "splits": _call(store.split_manifests, run_id, dataset)}


# ------------------------------------------------------------------------------- benchmark
@router.get("/benchmark/models")
def benchmark_models():
    return {"models": store.model_catalogue(), "baselines": models_mod.BASELINES,
            "autoinfra": "autoinfra_autoencoder"}


@router.post("/benchmark/runs", status_code=202, dependencies=_start)
def start_benchmark(req: RunRequest):
    return _call(store.start_run, _config(req, "benchmark"))


@router.get("/benchmark/results")
def benchmark_results(run_id: Optional[str] = None, dataset: Optional[str] = None):
    rid = run_id or _call(store.latest_completed, "benchmark")
    detail = _call(store.run_detail, rid)
    if (detail["manifest"] or {}).get("kind") != "benchmark":
        raise HTTPException(status_code=404, detail=f"'{rid}' is not a benchmark run.")
    man = detail["manifest"]
    return {"run": {k: man.get(k) for k in ("run_id", "kind", "status", "created_utc", "finished_utc", "git_commit",
                                             "config", "threshold", "models", "environment",
                                             "protected_artifacts_unchanged", "generalization_runs_unchanged")},
            "aggregate": _call(store.aggregate, rid, dataset),
            "folds": _call(store.fold_results, rid, dataset),
            "source_files": [f"outputs/validation/runs/{rid}/{f}" for f in
                             ("manifest.json", "aggregate.json", "fold_metrics.csv", "splits.json")]}


# ------------------------------------------------------------------------------- scenarios
@router.get("/scenarios")
def scenario_comparison(version: Optional[str] = None):
    try:
        return scenarios.compare(version)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
