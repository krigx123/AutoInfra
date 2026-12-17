"""
Telemetry for the industrial demonstration facility (services/industrial/facility.py).

Two kinds of rows, never mixed within a sensor:

* Real rows (origin "real_public_dataset"): copied from saved AutoInfra outputs on public bearing datasets.
  The value is the recorded vibration RMS; score, threshold and flag are the saved outputs of the AutoInfra
  model named in the sensor's RealSource. Nothing is rescaled, resampled, re-labelled or re-scored here.
* Synthetic rows (origin "synthetic"): generated from each sensor's profile with a fixed random seed:

      value(t) = base + daily * sin(2π (h - 8) / 24) + drift * ramp(t) + noise * N(0, 1)
      ramp(t)  = max(0, (t - drift_start) / (1 - drift_start)) ** 1.5,   t = h / (hours - 1) in [0, 1]

  with two physical couplings: pump flow follows discharge pressure along the pump curve
  (Q = Q0 * sqrt(p / p0)), and compressor discharge temperature follows its discharge pressure
  (+25 °C per bar). Assumptions are listed in docs/INDUSTRIAL_DEMO.md.

Build the file with:  python -m services.industrial.telemetry
It writes outputs/industrial/telemetry.csv.gz and outputs/industrial/manifest.json and is deterministic:
running it again gives byte-identical data (the manifest records the hashes).
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from services.industrial.facility import (
    ORIGIN_REAL,
    ORIGIN_SYNTHETIC,
    SENSORS,
    SYNTHETIC_HOURS,
    SYNTHETIC_START,
    SensorDef,
)

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs" / "industrial"
TELEMETRY_PATH = OUT_DIR / "telemetry.csv.gz"
MANIFEST_PATH = OUT_DIR / "manifest.json"
GENERATOR_VERSION = "industrial-demo-v1"

COLUMNS = ["sensor_id", "origin", "seq", "segment", "timestamp", "elapsed_h", "value", "score", "threshold",
           "model_flag", "label", "label_detail", "split", "signal_loss", "source_ref"]

# IMS snapshots below this RMS are signal loss (services/iso_estimator.SIGNAL_LOSS_RMS_G)
SIGNAL_LOSS_RMS_G = 0.01
CWRU_UNIT = "cwru_normal12k_test_load2"
CWRU_RUNS = ["99", "107", "120", "132"]     # normal, then IR, B and OR@6 seeded faults (0.007 in)
FEMTO_UNIT = "femto_c1_ref2_test1"
FEMTO_BEARING = "Bearing1_1"
GEN_RUN = ROOT / "outputs" / "generalization" / "runs" / "v1"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------------------------------
# Synthetic
# --------------------------------------------------------------------------------------------------
def _base_signal(p: Dict[str, float], n: int, rng: np.random.Generator) -> np.ndarray:
    h = np.arange(n, dtype=float)
    t = h / (n - 1)
    start = float(p.get("drift_start", 0.0))
    ramp = np.clip((t - start) / (1.0 - start), 0.0, None) ** 1.5 if p.get("drift") else np.zeros(n)
    daily = float(p.get("daily", 0.0)) * np.sin(2 * math.pi * (h - 8.0) / 24.0)
    return float(p["base"]) + daily + float(p.get("drift", 0.0)) * ramp + float(p.get("noise", 0.0)) * rng.standard_normal(n)


def synthetic_frame(sensor: SensorDef, n: int = SYNTHETIC_HOURS, coupled: Dict[str, np.ndarray] | None = None) -> pd.DataFrame:
    """Hourly synthetic readings for one sensor. `coupled` holds already generated values of other sensors."""
    p = sensor.profile
    rng = np.random.default_rng(int(p["seed"]))
    if sensor.sensor_id == "PMP-101-FT-DIS" and coupled and "PMP-101-PT-DIS" in coupled:
        pres = coupled["PMP-101-PT-DIS"]
        values = p["base"] * np.sqrt(np.clip(pres, 0.1, None) / 4.2) + float(p["noise"]) * rng.standard_normal(n)
    elif sensor.sensor_id == "CMP-301-TT-DIS" and coupled and "CMP-301-PT-DIS" in coupled:
        pres = coupled["CMP-301-PT-DIS"]
        values = _base_signal({**p, "daily": 0.0}, n, rng) + 25.0 * (pres - 2.5) \
            + float(p["daily"]) * np.sin(2 * math.pi * (np.arange(n) - 8.0) / 24.0)
    else:
        values = _base_signal(p, n, rng)
    values = np.clip(values, 0.0, None)
    ts = pd.date_range(pd.Timestamp(SYNTHETIC_START), periods=n, freq="h")
    return pd.DataFrame({
        "sensor_id": sensor.sensor_id, "origin": ORIGIN_SYNTHETIC, "seq": np.arange(n), "segment": "simulated",
        "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%S+00:00"), "elapsed_h": np.arange(n, dtype=float),
        "value": np.round(values, 4), "score": np.nan, "threshold": np.nan, "model_flag": pd.NA, "label": pd.NA,
        "label_detail": "", "split": "", "signal_loss": False, "source_ref": f"generator {GENERATOR_VERSION}, seed {int(p['seed'])}",
    })


# --------------------------------------------------------------------------------------------------
# Real (copied, never altered)
# --------------------------------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _gen_predictions() -> pd.DataFrame:
    return pd.read_csv(GEN_RUN / "predictions.csv.gz", dtype={"run_id": str, "seed": str, "fault_type": str},
                       low_memory=False)


def _ims_test2_brg1(sensor: SensorDef) -> pd.DataFrame:
    src = pd.read_csv(ROOT / "outputs" / "predictions" / "anomaly_predictions_shared.csv")
    d = src[src["bearing_id"] == "BRG-01"].sort_values("timestamp").reset_index(drop=True)
    ts = pd.to_datetime(d["timestamp"], utc=True)
    return pd.DataFrame({
        "sensor_id": sensor.sensor_id, "origin": ORIGIN_REAL, "seq": np.arange(len(d)), "segment": "ims_test2/BRG-01",
        "timestamp": ts.dt.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
        "elapsed_h": ((ts - ts.iloc[0]).dt.total_seconds() / 3600.0).round(4),
        "value": d["rms"], "score": d["reconstruction_error"], "threshold": d["selected_threshold"],
        "model_flag": d["anomaly_status"].eq("POTENTIAL_ANOMALY"),
        # Proxy: the dataset only says bearing 1 failed (outer race) at the end of the test.
        "label": pd.NA, "label_detail": "bearing 1 failed at end of test (outer race); no per-snapshot label",
        "split": d["split"], "signal_loss": d["rms"] < SIGNAL_LOSS_RMS_G,
        "source_ref": "outputs/predictions/anomaly_predictions_shared.csv, bearing_id=BRG-01",
    })


def _cwru_de(sensor: SensorDef) -> pd.DataFrame:
    p = _gen_predictions()
    d = p[(p["unit"] == CWRU_UNIT) & (p["scenario"] == "S4_retrained") & (p["seed"] == "42") & (p["split"] == "test")
          & (p["run_id"].isin(CWRU_RUNS))].copy()
    feats = pd.read_csv(ROOT / "outputs" / "generalization" / "features" / "cwru_normal12k.csv.gz", dtype={"run_id": str})
    d = d.merge(feats[["run_id", "seq_index", "rms", "signal_loss"]].rename(columns={"signal_loss": "sl"}),
                on=["run_id", "seq_index"], how="left", validate="one_to_one")
    if d["rms"].isna().any():
        raise ValueError("CWRU windows without a feature row")
    d["run_order"] = d["run_id"].map({r: i for i, r in enumerate(CWRU_RUNS)})
    d = d.sort_values(["run_order", "seq_index"]).reset_index(drop=True)
    detail = d.apply(lambda r: "normal" if r["fault_type"] == "normal"
                     else f"{r['fault_type']} seeded fault, {r['fault_diameter_in']:.3f} in", axis=1)
    return pd.DataFrame({
        "sensor_id": sensor.sensor_id, "origin": ORIGIN_REAL, "seq": np.arange(len(d)),
        "segment": "cwru/" + d["run_id"] + ".mat", "timestamp": "", "elapsed_h": np.nan,
        "value": d["rms"], "score": d["error"], "threshold": d["threshold"], "model_flag": d["flag"].astype(bool),
        "label": d["label"].astype(int), "label_detail": detail, "split": d["split"], "signal_loss": d["sl"].astype(bool),
        "source_ref": "outputs/generalization/runs/v1/predictions.csv.gz, unit=" + CWRU_UNIT + ", run_id=" + d["run_id"],
    })


def _femto_b11(sensor: SensorDef) -> pd.DataFrame:
    p = _gen_predictions()
    d = p[(p["unit"] == FEMTO_UNIT) & (p["scenario"] == "S4_retrained") & (p["seed"] == "42") & (p["split"] == "test")
          & (p["bearing_id"] == FEMTO_BEARING)].copy()
    feats = pd.read_csv(ROOT / "outputs" / "generalization" / "features" / "femto.csv.gz", dtype={"run_id": str})
    feats = feats[feats["bearing_id"] == FEMTO_BEARING]
    d = d.merge(feats[["seq_index", "rms", "signal_loss"]].rename(columns={"signal_loss": "sl"}), on="seq_index",
                how="left", validate="one_to_one").sort_values("seq_index").reset_index(drop=True)
    if d["rms"].isna().any():
        raise ValueError("FEMTO snapshots without a feature row")
    label_text = {1: "proxy positive: end of run-to-failure", 0: "proxy negative: early life", -1: "not scored (middle of life)"}
    return pd.DataFrame({
        "sensor_id": sensor.sensor_id, "origin": ORIGIN_REAL, "seq": np.arange(len(d)), "segment": "femto/Bearing1_1",
        "timestamp": "", "elapsed_h": d["time_h"].round(6), "value": d["rms"], "score": d["error"],
        "threshold": d["threshold"], "model_flag": d["flag"].astype(bool), "label": d["label"].astype(int),
        "label_detail": d["label"].map(label_text), "split": d["split"], "signal_loss": d["sl"].astype(bool),
        "source_ref": "outputs/generalization/runs/v1/predictions.csv.gz, unit=" + FEMTO_UNIT + ", bearing_id=Bearing1_1",
    })


REAL_EXTRACTORS = {"ims_test2": _ims_test2_brg1, "cwru_normal12k": _cwru_de, "femto": _femto_b11}


def build_frame() -> pd.DataFrame:
    frames: List[pd.DataFrame] = []
    generated: Dict[str, np.ndarray] = {}
    # Pressure sensors first, so the flow and temperature that follow them can use their values.
    order = sorted(SENSORS, key=lambda s: 0 if s.sensor_id.endswith("PT-DIS") else 1)
    for s in order:
        if s.origin == ORIGIN_REAL:
            frames.append(REAL_EXTRACTORS[s.real.dataset_family](s))
        else:
            f = synthetic_frame(s, coupled=generated)
            generated[s.sensor_id] = f["value"].to_numpy()
            frames.append(f)
    by_id = {f["sensor_id"].iloc[0]: f for f in frames}
    out = pd.concat([by_id[s.sensor_id][COLUMNS] for s in SENSORS], ignore_index=True)
    return out


def build(out_dir: Path = OUT_DIR) -> dict:
    df = build_frame()
    out_dir.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    # mtime=0 and a fixed float format make the gzip byte-identical on every run.
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(df.to_csv(index=False, float_format="%.10g", lineterminator="\n").encode())
    (out_dir / TELEMETRY_PATH.name).write_bytes(buf.getvalue())
    sources = sorted({f for s in SENSORS if s.real for f in s.real.source_files})
    manifest = {
        "generator_version": GENERATOR_VERSION,
        "note": "Demonstration telemetry. Synthetic rows are generated; real rows are copied unaltered from the "
                "listed AutoInfra outputs on public bearing datasets and are measurements of those test rigs, "
                "not of the demonstration machines. No row is live telemetry.",
        "synthetic": {"start_utc": SYNTHETIC_START, "hours": SYNTHETIC_HOURS, "sampling": "hourly",
                      "formula": "base + daily*sin(2*pi*(h-8)/24) + drift*max(0,(t-drift_start)/(1-drift_start))**1.5 + noise*N(0,1)",
                      "couplings": {"PMP-101-FT-DIS": "Q0*sqrt(p/4.2) from PMP-101-PT-DIS",
                                    "CMP-301-TT-DIS": "+25 °C per bar of CMP-301-PT-DIS above 2.5 bar(g)"},
                      "profiles": {s.sensor_id: s.profile for s in SENSORS if s.origin == ORIGIN_SYNTHETIC}},
        "real_sources": {f: _sha256(ROOT / f) for f in sources},
        "rows": {s.sensor_id: int((df["sensor_id"] == s.sensor_id).sum()) for s in SENSORS},
        "telemetry_sha256": hashlib.sha256(buf.getvalue()).hexdigest(),
    }
    (out_dir / MANIFEST_PATH.name).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


@lru_cache(maxsize=1)
def load() -> pd.DataFrame:
    """The built telemetry file (read once per process)."""
    if not TELEMETRY_PATH.exists():
        raise FileNotFoundError(f"{TELEMETRY_PATH.relative_to(ROOT)} is missing: run `python -m services.industrial.telemetry`.")
    df = pd.read_csv(TELEMETRY_PATH, dtype={"sensor_id": str, "segment": str, "timestamp": str, "label_detail": str,
                                            "split": str, "source_ref": str, "origin": str},
                     keep_default_na=False, na_values={"score": [""], "threshold": [""], "elapsed_h": [""],
                                                       "label": [""], "model_flag": [""]})
    df["model_flag"] = df["model_flag"].map({"True": True, "False": False, True: True, False: False})
    df["signal_loss"] = df["signal_loss"].astype(str).eq("True")
    return df


def sensor_frame(sensor_id: str) -> pd.DataFrame:
    df = load()
    return df[df["sensor_id"] == sensor_id].reset_index(drop=True)


if __name__ == "__main__":
    m = build()
    print(json.dumps({"rows": sum(m["rows"].values()), "sensors": len(m["rows"]), "sha256": m["telemetry_sha256"]}))
