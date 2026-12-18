"""
Case Western Reserve University (CWRU) Bearing Data Center, seeded-fault data.

Source: https://engineering.case.edu/bearingdatacenter (apparatus, normal-baseline and 12k
drive-end fault pages, retrieved 2026-12-17). Facts quoted from those pages:
  * 2 hp Reliance motor; accelerometers at 12 o'clock on drive end (DE) and fan end (FE) housings
    (some files also a base accelerometer, BA). Test bearing: drive end SKF 6205-2RS JEM.
  * Single-point faults by electro-discharge machining: 0.007", 0.014", 0.021" (inner race IR,
    ball B, outer race OR; OR files used here are the 6 o'clock "centred" position).
  * "Digital data was collected at 12,000 samples per second, and data was also collected at
    48,000 samples per second for drive end bearing faults."
  * Motor load 0-3 hp; approximate speed 1797 / 1772 / 1750 / 1730 rpm.
  * Files are MATLAB v5; variables X<id>_DE_time, X<id>_FE_time, X<id>_BA_time, X<id>RPM.
Not stated by the source: the sampling rate of the normal-baseline files and the unit of the
samples. The adapter therefore takes the normal-baseline rate as an explicit argument (run.py
evaluates both 12 kHz and 48 kHz) and reports unit=None.
Known quirk: 99.mat also contains the X098_* variables; variables are selected by the file id.
Not run-to-failure: labels are real (seeded fault vs. normal), but there is no degradation time.
The recordings are split into non-overlapping windows; windows never cross recordings and the
splits in protocol.py are made per recording (operating load), never per window.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, Iterator, List, Optional

import numpy as np
import scipy.io as sio
from scipy.signal import decimate

from ml.generalization.records import SignalRecord

FAULT_FS_HZ = 12_000.0          # 12k drive-end fault files (stated)
WINDOW_S = 2048 / FAULT_FS_HZ   # window duration used for every file (2048 samples at 12 kHz)
APPROX_RPM = {0: 1797.0, 1: 1772.0, 2: 1750.0, 3: 1730.0}
SOURCE = "https://engineering.case.edu/bearingdatacenter"

METADATA = {
    "cwru": {
        "source": SOURCE, "fs_hz": FAULT_FS_HZ, "normal_fs_hz": None,
        "normal_fs_note": "not stated on the normal-baseline page; evaluated as 12 kHz and as 48 kHz",
        "bearing_type": "SKF 6205-2RS JEM (drive end)", "sensor": "accelerometer, drive-end housing",
        "rpm": APPROX_RPM, "load_unit": "hp (motor load)", "unit": None,
        "window_samples_at_12k": 2048, "labels": "real seeded-fault labels (normal / IR / B / OR@6)",
    }
}


def read_manifest(root: Path) -> List[Dict[str, str]]:
    with open(Path(root) / "manifest.csv", newline="") as f:
        return list(csv.DictReader(f))


def read_channel(path: Path, file_id: str, channel: str = "DE") -> np.ndarray:
    m = sio.loadmat(path)
    key = f"X{int(file_id):03d}_{channel}_time"
    if key not in m:
        raise KeyError(f"{path.name}: no variable {key}")
    return np.asarray(m[key], dtype=np.float64).ravel()


def recorded_rpm(path: Path, file_id: str) -> Optional[float]:
    m = sio.loadmat(path)
    v = m.get(f"X{int(file_id):03d}RPM")
    return float(np.asarray(v).ravel()[0]) if v is not None else None


def iter_records(root: Path, normal_fs_hz: float = 12_000.0, channel: str = "DE") -> Iterator[SignalRecord]:
    """Yield non-overlapping windows of WINDOW_S seconds at 12 kHz.

    normal_fs_hz: assumed rate of the normal-baseline files. 48 kHz recordings are brought to 12 kHz
    with scipy.signal.decimate (order-8 Chebyshev type I anti-alias filter, zero phase), a
    resampling step only; no spectral feature is computed.
    """
    root = Path(root)
    n = int(round(WINDOW_S * FAULT_FS_HZ))
    for row in read_manifest(root):
        fid, cond = row["file_id"], row["condition"]
        path = root / f"{fid}.mat"
        x = read_channel(path, fid, channel)
        fs = FAULT_FS_HZ
        if cond == "normal":
            fs = float(normal_fs_hz)
            if fs != FAULT_FS_HZ:
                q = int(round(fs / FAULT_FS_HZ))
                x = decimate(x, q, ftype="iir", zero_phase=True)
        load = int(row["load_hp"])
        rpm = recorded_rpm(path, fid)
        for w in range(len(x) // n):
            yield SignalRecord(
                dataset="cwru", experiment_id=f"cwru_{fid}", bearing_id="DE-6205",
                run_id=f"{fid}", seq_index=w, channel=channel, fs_hz=FAULT_FS_HZ,
                signal=x[w * n:(w + 1) * n], unit=None, timestamp=None, elapsed_s=w * WINDOW_S,
                rpm=rpm if rpm is not None else None, load=float(load), load_unit="hp",
                condition=f"load{load}hp",
                ground_truth={"fault": cond != "normal", "fault_type": cond,
                              "fault_diameter_in": float(row["fault_diameter_in"]) if row["fault_diameter_in"] else None,
                              "source_fs_hz": fs, "approx_rpm": float(row["approx_rpm"]) if row["approx_rpm"] else None},
                source_file=f"{fid}.mat",
            )
