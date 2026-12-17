"""
Read-only API over the multi-dataset generalisation study (ml/generalization/).

  GET /datasets            dataset facts from the feature-table provenance files + available runs
  GET /datasets/results    summary.json of one run (default: the newest), with the run manifest

Dataset evaluation mode of Fleet Overview (services/generalization_jobs.py; contract in
docs/api/dataset_evaluation.md):
  GET  /datasets/families                     the seven families: facts, evaluation counts, status
  GET  /datasets/scenarios                    the four scenarios and what each means
  GET  /datasets/families/{family}/results    one family's results from its newest (or ?version=) run
  GET  /datasets/aggregate                    every family x scenario metric, each row naming its run
  GET  /datasets/runs                         previous run folders (newest first)
  GET  /datasets/jobs, /datasets/jobs/active, /datasets/jobs/{job_id}   run history and progress
  POST /datasets/jobs        {"families": [...], "seeds": [...]}       run one or more datasets
  POST /datasets/jobs/all    {"seeds": [...]}                         run all seven datasets
  POST /datasets/jobs/{job_id}/cancel
Starting or cancelling a run needs model:score as well (it trains models); everything else evaluation:read.

Results are served exactly as the study wrote them; nothing is recomputed here. Every result carries
its dataset family, scenario, model source and run version, so the dashboard never mixes datasets.
Needs evaluation:read (administrators and engineers).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from auth.deps import Principal, require
from auth.permissions import P
from services import generalization_jobs as gj

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "outputs" / "generalization"
VERSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")

router = APIRouter(prefix="/datasets", tags=["datasets"], dependencies=[Depends(require(P.EVALUATION_READ))])


def _runs():
    runs = []
    for m in sorted((GEN / "runs").glob("*/manifest.json")):
        man = json.loads(m.read_text())
        runs.append({"version": man["version"], "generated_utc": man["generated_utc"], "status": man["status"],
                     "has_summary": (m.parent / "summary.json").exists()})
    return sorted(runs, key=lambda r: r["generated_utc"], reverse=True)


@router.get("")
def datasets():
    out = []
    for p in sorted((GEN / "features").glob("*.provenance.json")):
        prov = json.loads(p.read_text())
        out.append({"family": prov["dataset"], "rows": prov["rows"], "signal_loss_rows": prov["signal_loss_rows"],
                    "malformed_files_skipped": len(prov["malformed_files_skipped"]),
                    "generated_utc": prov["generated_utc"], "metadata": prov["adapter_metadata"]})
    if not out:
        raise HTTPException(status_code=404, detail="Run `python -m ml.generalization.extract` to build the feature tables.")
    return {"datasets": out, "runs": _runs(), "documentation": "docs/datasets/README.md"}


@router.get("/results")
def results(version: Optional[str] = None):
    runs = [r for r in _runs() if r["has_summary"]]
    if not runs:
        raise HTTPException(status_code=404, detail="Run `python -m ml.generalization.run` and `python -m ml.generalization.summarize`.")
    if version is None:
        version = runs[0]["version"]
    if not VERSION_RE.match(version) or version not in {r["version"] for r in runs}:
        raise HTTPException(status_code=404, detail=f"No summarised run '{version}'.")
    run = GEN / "runs" / version
    man = json.loads((run / "manifest.json").read_text())
    summary = json.loads((run / "summary.json").read_text())
    keep = ("version", "generated_utc", "git_commit", "seeds", "scenarios", "threshold_quantile", "source_model",
            "model_config", "features", "persistence_windows", "protected_artifacts_unchanged", "status")
    return {"run": {k: man.get(k) for k in keep}, "runs": runs, "summary": summary,
            "source_files": [f"outputs/generalization/runs/{version}/manifest.json",
                             f"outputs/generalization/runs/{version}/summary.json"]}


# ----------------------------------------------------------------------------- dataset evaluation mode
def manager() -> gj.JobManager:
    return gj.get_manager()


def _family(family: str) -> str:
    if family not in gj.FAMILY_INFO:
        raise HTTPException(status_code=404, detail=f"Unknown dataset family '{family}'. Known: {', '.join(gj.FAMILIES)}.")
    return family


def _version(version: Optional[str]) -> Optional[str]:
    if version is not None and not VERSION_RE.match(version):
        raise HTTPException(status_code=404, detail=f"No run '{version}'.")
    return version


def _check_seeds(v: List[int]) -> List[int]:
    if any(s < 0 or s > 2**31 - 1 for s in v):
        raise ValueError("seeds must be between 0 and 2147483647")
    if len(set(v)) != len(v):
        raise ValueError("seeds must be distinct")
    return v


class RunRequest(BaseModel):
    families: List[str] = Field(..., min_length=1, max_length=len(gj.FAMILIES))
    seeds: List[int] = Field(default_factory=lambda: list(gj.DEFAULT_SEEDS), min_length=1, max_length=10)

    @field_validator("families")
    @classmethod
    def _known(cls, v: List[str]) -> List[str]:
        bad = [f for f in v if f not in gj.FAMILY_INFO]
        if bad:
            raise ValueError(f"unknown dataset families {bad}; known: {gj.FAMILIES}")
        return list(dict.fromkeys(v))

    @field_validator("seeds")
    @classmethod
    def _seeds(cls, v: List[int]) -> List[int]:
        return _check_seeds(v)


class RunAllRequest(BaseModel):
    seeds: List[int] = Field(default_factory=lambda: list(gj.DEFAULT_SEEDS), min_length=1, max_length=10)

    @field_validator("seeds")
    @classmethod
    def _seeds(cls, v: List[int]) -> List[int]:
        return _check_seeds(v)


@router.get("/families")
def families(m: gj.JobManager = Depends(manager)):
    return {"families": m.families(), "scenarios": [{"id": s, **gj.SCENARIO_INFO[s]} for s in gj.SCENARIOS],
            "default_seeds": gj.DEFAULT_SEEDS, "blocked_reasons": m.prerequisites(), "active_job": m.active(),
            "notice": "Offline benchmark datasets. These results are not live telemetry and are never combined with "
                      "the industrial fleet's figures."}


@router.get("/scenarios")
def scenarios():
    return {"scenarios": [{"id": s, **gj.SCENARIO_INFO[s]} for s in gj.SCENARIOS],
            "note": "Every run evaluates all four scenarios together; choosing a scenario chooses which result to view."}


@router.get("/families/{family}/results")
def family_results(family: str, version: Optional[str] = None, m: gj.JobManager = Depends(manager)):
    _family(family)
    _version(version)
    run = m.latest_run_for(family, version)
    if run is None:
        raise HTTPException(status_code=404, detail=(f"Run '{version}' has no completed results for {family}." if version
                                                     else f"{family} has not been evaluated yet."))
    man, summ = m.load_run(run["version"])
    keep = ("version", "generated_utc", "git_commit", "seeds", "scenarios", "threshold_quantile", "source_model",
            "persistence_windows", "protected_artifacts_unchanged", "status")
    return {"family": m.family_entry(family), "run": {k: man.get(k) for k in keep},
            "histogram_log10_bins": summ.get("histogram_log10_bins"),
            "result": summ["families"][family],
            "versions": [r["version"] for r in m.runs() if r["status"] == "completed" and r["has_summary"] and family in r["families"]],
            "source_files": [f"outputs/generalization/runs/{run['version']}/manifest.json",
                             f"outputs/generalization/runs/{run['version']}/summary.json"]}


@router.get("/aggregate")
def aggregate(version: Optional[str] = None, job_id: Optional[str] = None, m: gj.JobManager = Depends(manager)):
    """One row per family; each row names the run it comes from, so results of different runs are never blended."""
    _version(version)
    pick = {}
    if job_id is not None:
        job = m.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"No evaluation job '{job_id}'.")
        pick = {d["family"]: d["version"] for d in job["datasets"] if d["status"] == "completed"}
    rows = []
    for fam in gj.FAMILIES:
        want = pick.get(fam) if job_id is not None else version
        run = m.latest_run_for(fam, want) if (job_id is None or want) else None
        row = {"family": fam, "label": gj.FAMILY_INFO[fam]["label"], "label_kind": gj.FAMILY_INFO[fam]["label_kind"],
               "version": None, "generated_utc": None, "scenarios": {}}
        if run:
            _, summ = m.load_run(run["version"])
            e = summ["families"][fam]
            row.update(version=run["version"], generated_utc=run["generated_utc"],
                       scenarios={s: {"metrics": v["metrics"], **({"seed_mean": v["seed_mean"], "seed_std": v["seed_std"]}
                                                                 if "seed_mean" in v else {})}
                                  for s, v in e["scenarios"].items()})
        rows.append(row)
    return {"rows": rows, "scenarios": gj.SCENARIOS, "selection": {"version": version, "job_id": job_id},
            "note": "Each dataset is evaluated on its own. Proxy-label and real-label scores are not directly comparable."}


@router.get("/runs")
def runs(m: gj.JobManager = Depends(manager)):
    return {"runs": m.runs()}


@router.get("/jobs")
def jobs(limit: int = Query(50, ge=1, le=200), m: gj.JobManager = Depends(manager)):
    return {"jobs": m.list_jobs(limit), "active_job": m.active()}


@router.get("/jobs/active")
def active_job(m: gj.JobManager = Depends(manager)):
    return {"active_job": m.active()}


@router.get("/jobs/{job_id}")
def job(job_id: str, m: gj.JobManager = Depends(manager)):
    j = m.get(job_id)
    if j is None:
        raise HTTPException(status_code=404, detail=f"No evaluation job '{job_id}'.")
    return j


def _start(m: gj.JobManager, families_: List[str], seeds: List[int], kind: str, user: Principal):
    try:
        return m.start(families_, seeds, kind, requested_by=user.email)
    except gj.JobConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    except gj.NotRunnable as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/jobs", status_code=202)
def start_job(body: RunRequest, m: gj.JobManager = Depends(manager),
              user: Principal = Depends(require(P.EVALUATION_READ, P.MODEL_SCORE))):
    return _start(m, body.families, body.seeds, "all" if set(body.families) == set(gj.FAMILIES) else
                  ("single" if len(body.families) == 1 else "multiple"), user)


@router.post("/jobs/all", status_code=202)
def start_all(body: Optional[RunAllRequest] = None, m: gj.JobManager = Depends(manager),
              user: Principal = Depends(require(P.EVALUATION_READ, P.MODEL_SCORE))):
    return _start(m, list(gj.FAMILIES), (body or RunAllRequest()).seeds, "all", user)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, m: gj.JobManager = Depends(manager),
               user: Principal = Depends(require(P.EVALUATION_READ, P.MODEL_SCORE))):
    j = m.cancel(job_id)
    if j is None:
        raise HTTPException(status_code=404, detail=f"No evaluation job '{job_id}'.")
    return j
