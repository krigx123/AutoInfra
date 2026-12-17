"""
Read-only API over the multi-dataset generalisation study (ml/generalization/).

  GET /datasets            dataset facts from the feature-table provenance files + available runs
  GET /datasets/results    summary.json of one run (default: the newest), with the run manifest

Results are served exactly as the study wrote them; nothing is recomputed here. Every result carries
its dataset family, scenario, model source and run version, so the dashboard never mixes datasets.
Needs evaluation:read (administrators and engineers).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from auth.deps import require
from auth.permissions import P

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
