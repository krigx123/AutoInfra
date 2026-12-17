"""
NASA / IMS (University of Cincinnati) bearing run-to-failure data, tests 1, 2 and 3.

Source: "Readme Document for IMS Bearing Data.pdf" shipped inside https://data.nasa.gov/docs/legacy/IMS.zip
(NASA Prognostics Data Repository). Facts below are quoted from that readme unless marked.
  * 4 Rexnord ZA-2115 double-row bearings on one shaft, 2000 RPM, 6000 lbs radial load.
  * PCB 353B33 ICP accelerometers; NI DAQ 6062E; 1-s snapshots of 20,480 points at 20 kHz.
  * Test 1: 8 channels (x and y per bearing); inner race defect bearing 3, roller defect bearing 4.
  * Test 2: 4 channels; outer race failure bearing 1.
  * Test 3: 4 channels; outer race failure bearing 3. The archive folder is "4th_test/txt"; it holds
    6,324 files ending 2004-04-18, while the readme states 4,448 files ending 2004-04-04 (not
    resolved by the source; every file present is read and the discrepancy is reported).
  * The readme does not state the unit of the samples (unit=None). The production pipeline treats
    them as acceleration in g.
Ground truth is only "which bearing failed, how, at the end of the test": there are no
per-snapshot labels, so every metric on IMS uses proxy labels (protocol.py).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

import numpy as np
import pandas as pd

from ml.generalization.records import SignalRecord

FS_HZ = 20_000.0
RPM = 2000.0
LOAD_LBS = 6000.0
READ_ME = "Readme Document for IMS Bearing Data.pdf (IMS.zip, NASA Prognostics Data Repository)"

TESTS: Dict[str, Dict] = {
    "ims_test1": {
        "folder": "1st_test", "channels": 8,
        # bearing -> (channel indices, 1-based as in the readme)
        "bearings": {"B1": (1, 2), "B2": (3, 4), "B3": (5, 6), "B4": (7, 8)},
        "failures": {"B3": "inner race defect", "B4": "roller element defect"},
        "readme_files": 2156,
    },
    "ims_test2": {
        "folder": "2nd_test", "channels": 4,
        "bearings": {"B1": (1,), "B2": (2,), "B3": (3,), "B4": (4,)},
        "failures": {"B1": "outer race failure"},
        "readme_files": 984,
    },
    "ims_test3": {
        "folder": "4th_test/txt", "channels": 4,
        "bearings": {"B1": (1,), "B2": (2,), "B3": (3,), "B4": (4,)},
        "failures": {"B3": "outer race failure"},
        "readme_files": 4448,
    },
}

METADATA = {
    name: {
        "source": READ_ME, "fs_hz": FS_HZ, "rpm": RPM, "load": LOAD_LBS, "load_unit": "lbf (radial)",
        "bearing_type": "Rexnord ZA-2115 double row", "sensor": "PCB 353B33 ICP accelerometer",
        "snapshot_samples": 20480, "unit": None, "labels": "end-of-test failure per bearing only (proxy labels)",
        **{k: v for k, v in t.items() if k != "folder"},
    }
    for name, t in TESTS.items()
}


def parse_timestamp(name: str) -> datetime:
    return datetime.strptime(name, "%Y.%m.%d.%H.%M.%S")


def list_files(root: Path, test: str) -> List[Path]:
    folder = Path(root) / TESTS[test]["folder"]
    files = [p for p in folder.iterdir() if p.is_file() and len(p.name) == 19]
    return sorted(files, key=lambda p: parse_timestamp(p.name))


def read_snapshot(path: Path, n_channels: int) -> np.ndarray:
    """(n_samples, n_channels) float64; raises ValueError on a malformed file."""
    a = pd.read_csv(path, sep=r"\s+", header=None, dtype=np.float64, engine="c").to_numpy()
    if a.ndim != 2 or a.shape[1] != n_channels:
        raise ValueError(f"{path.name}: expected {n_channels} columns, got {a.shape}")
    return a


def records_for_file(test: str, path: Path, seq: int, t0: datetime,
                     channels: Optional[Tuple[int, ...]] = None) -> Iterator[SignalRecord]:
    spec = TESTS[test]
    data = read_snapshot(path, spec["channels"])
    ts = parse_timestamp(path.name)
    for bearing, chans in spec["bearings"].items():
        for axis, ch in enumerate(chans):
            if channels is not None and ch not in channels:
                continue
            yield SignalRecord(
                dataset=test, experiment_id=test, bearing_id=bearing, run_id=test, seq_index=seq,
                channel=f"ch{ch}" + (("_x", "_y")[axis] if len(chans) == 2 else ""),
                fs_hz=FS_HZ, signal=data[:, ch - 1], unit=None,
                timestamp=ts.isoformat(), elapsed_s=(ts - t0).total_seconds(),
                rpm=RPM, load=LOAD_LBS, load_unit="lbf", condition="2000rpm_6000lbf",
                ground_truth={"failed_at_end": bearing in spec["failures"],
                              "failure_mode": spec["failures"].get(bearing)},
                source_file=f"{spec['folder']}/{path.name}",
            )


def iter_records(root: Path, test: str) -> Iterator[SignalRecord]:
    files = list_files(root, test)
    t0 = parse_timestamp(files[0].name)
    for seq, p in enumerate(files):
        yield from records_for_file(test, p, seq, t0)
