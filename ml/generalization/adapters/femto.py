"""
FEMTO-ST PRONOSTIA accelerated bearing degradation data (IEEE PHM 2012 Data Challenge).

Reference: P. Nectoux et al., "PRONOSTIA: An experimental platform for bearings accelerated
degradation tests," IEEE Int. Conf. on Prognostics and Health Management (PHM), Denver, 2012.
The original FEMTO-ST download page is no longer served; the files were obtained from the GitHub
mirror wkzs111/phm-ieee-2012-data-challenge-dataset, whose README states the licence is unknown
and asks users to cite the paper above. Facts (challenge documentation, reproduced by the mirror):
  * Learning set: 6 bearings run to failure, 2 per operating condition:
      condition 1: 1800 rpm, 4000 N; condition 2: 1650 rpm, 4200 N; condition 3: 1500 rpm, 5000 N.
  * acc_*.csv: hour, minute, second, microsecond, horizontal acc., vertical acc.; 2560 samples
    (0.1 s at 25.6 kHz) recorded every 10 s. Tests stop when the vibration amplitude exceeds 20 g.
  * Accelerations in g. No failure mode is given for the learning set.
The horizontal channel is used (column 5).
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterator, List

import numpy as np
import pandas as pd

from ml.generalization.records import SignalRecord

FS_HZ = 25_600.0
SNAPSHOT_PERIOD_S = 10.0
CONDITIONS = {1: (1800.0, 4000.0), 2: (1650.0, 4200.0), 3: (1500.0, 5000.0)}
LEARNING = ["Bearing1_1", "Bearing1_2", "Bearing2_1", "Bearing2_2", "Bearing3_1", "Bearing3_2"]
METADATA = {
    "femto": {
        "source": "Nectoux et al., PHM 2012 (PRONOSTIA); files from GitHub mirror "
                  "wkzs111/phm-ieee-2012-data-challenge-dataset (licence unknown)",
        "fs_hz": FS_HZ, "snapshot_samples": 2560, "snapshot_period_s": SNAPSHOT_PERIOD_S,
        "conditions": {f"condition{k}": {"rpm": v[0], "load_N": v[1]} for k, v in CONDITIONS.items()},
        "bearings": LEARNING, "unit": "g", "channel": "horizontal",
        "labels": "run to failure (stop at 20 g), no failure mode; proxy labels",
    }
}


def list_files(root: Path, bearing: str) -> List[Path]:
    return sorted((Path(root) / "Learning_set" / bearing).glob("acc_*.csv"))


def read_snapshot(path: Path) -> np.ndarray:
    a = pd.read_csv(path, header=None, sep=None, engine="python").to_numpy(dtype=np.float64)
    if a.shape[1] != 6:
        raise ValueError(f"{path}: expected 6 columns, got {a.shape}")
    return a


def iter_records(root: Path, bearing: str) -> Iterator[SignalRecord]:
    cond = int(bearing[len("Bearing")])
    rpm, load = CONDITIONS[cond]
    for seq, p in enumerate(list_files(root, bearing)):
        a = read_snapshot(p)
        yield SignalRecord(
            dataset="femto", experiment_id=f"femto_{bearing}", bearing_id=bearing, run_id=bearing,
            seq_index=seq, channel="horizontal", fs_hz=FS_HZ, signal=a[:, 4], unit="g",
            timestamp=None, elapsed_s=seq * SNAPSHOT_PERIOD_S, rpm=rpm, load=load, load_unit="N",
            condition=f"condition{cond}",
            ground_truth={"run_to_failure": True, "failure_mode": None},
            source_file=f"Learning_set/{bearing}/{p.name}",
        )
