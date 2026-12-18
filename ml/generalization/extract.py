"""
Build the per-snapshot feature tables of every dataset (production RMS / excess kurtosis /
peak-to-peak formulas, services.ingest_service.compute_features).

    python -m ml.generalization.extract --dataset all [--workers 4]

Raw data are read from data/raw/{ims/IMS,cwru,femto} (see docs/datasets/README.md); the
tables are written to outputs/generalization/features/<name>.csv.gz together with a provenance
JSON (file counts, malformed files skipped, adapter facts). Malformed or unreadable files are
skipped and listed, never patched.
"""
from __future__ import annotations

import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd

from ml.generalization.adapters import cwru, femto, ims
from ml.generalization.records import feature_row

ROOT = Path(os.environ.get("AUTOINFRA_HOME", Path(__file__).resolve().parents[2]))
RAW = ROOT / "data" / "raw"
FEATURE_DIR = ROOT / "outputs" / "generalization" / "features"
DATASETS = ["ims_test1", "ims_test2", "ims_test3", "cwru_normal12k", "cwru_normal48k", "femto"]


def _ims_file(args: Tuple[str, str, int, str]) -> Tuple[List[Dict], str]:
    test, path, seq, t0 = args
    try:
        rows = [feature_row(r) for r in ims.records_for_file(test, Path(path), seq, datetime.fromisoformat(t0))]
        return rows, ""
    except Exception as e:  # noqa: BLE001 - reported in provenance
        return [], f"{Path(path).name}: {e}"


def _femto_bearing(bearing: str) -> Tuple[List[Dict], List[str]]:
    rows, bad = [], []
    try:
        for r in femto.iter_records(RAW / "femto", bearing):
            rows.append(feature_row(r))
    except Exception as e:  # noqa: BLE001
        bad.append(f"{bearing}: {e}")
    return rows, bad


def extract(name: str, workers: int) -> Path:
    FEATURE_DIR.mkdir(parents=True, exist_ok=True)
    bad: List[str] = []
    if name.startswith("ims"):
        files = ims.list_files(RAW / "ims" / "IMS", name)
        t0 = ims.parse_timestamp(files[0].name).isoformat()
        jobs = [(name, str(p), i, t0) for i, p in enumerate(files)]
        rows: List[Dict] = []
        with ProcessPoolExecutor(workers) as ex:
            for r, err in ex.map(_ims_file, jobs, chunksize=16):
                rows.extend(r)
                if err:
                    bad.append(err)
        meta = {**ims.METADATA[name], "files_found": len(files)}
    elif name.startswith("cwru"):
        fs = 12_000.0 if name.endswith("12k") else 48_000.0
        rows = [feature_row(r) for r in cwru.iter_records(RAW / "cwru", normal_fs_hz=fs)]
        meta = {**cwru.METADATA["cwru"], "normal_fs_assumed_hz": fs,
                "files_found": len(cwru.read_manifest(RAW / "cwru"))}
    elif name == "femto":
        rows = []
        with ProcessPoolExecutor(workers) as ex:
            for r, b in ex.map(_femto_bearing, femto.LEARNING):
                rows.extend(r)
                bad.extend(b)
        meta = {**femto.METADATA["femto"],
                "files_found": {b: len(femto.list_files(RAW / "femto", b)) for b in femto.LEARNING}}
    else:
        raise SystemExit(f"unknown dataset {name}")
    df = pd.DataFrame(rows).sort_values(["experiment_id", "bearing_id", "channel", "seq_index"])
    out = FEATURE_DIR / f"{name}.csv.gz"
    df.to_csv(out, index=False, compression={"method": "gzip", "mtime": 0})
    prov = {"dataset": name, "rows": len(df), "malformed_files_skipped": bad,
            "signal_loss_rows": int(df["signal_loss"].sum()),
            "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "adapter_metadata": meta}
    (FEATURE_DIR / f"{name}.provenance.json").write_text(json.dumps(prov, indent=2, default=str))
    print(f"{name}: {len(df)} rows, {len(bad)} malformed files -> {out}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="all", choices=DATASETS + ["all"])
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = ap.parse_args()
    for name in (DATASETS if a.dataset == "all" else [a.dataset]):
        extract(name, a.workers)


if __name__ == "__main__":
    main()
