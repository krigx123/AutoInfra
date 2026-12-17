"""Standard internal representation shared by every dataset adapter."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional

import numpy as np

from services.ingest_service import compute_features

# The three model inputs, in the order the production autoencoder uses (ml/prepare_data.py).
FEATURES = ["rms", "kurtosis", "peak_to_peak"]
# Snapshots below this RMS are rig-stopped / sensor-dropout windows; the production evaluation
# (evaluation/eval_ml.py) excludes them with the same rule.
SIGNAL_LOSS_RMS = 0.01


@dataclass
class SignalRecord:
    dataset: str                    # ims_test1 | ims_test2 | ims_test3 | cwru | femto
    experiment_id: str              # IMS test / CWRU recording file / FEMTO bearing run
    bearing_id: str
    run_id: str
    seq_index: int                  # order of the snapshot inside its run
    channel: str
    fs_hz: Optional[float]          # None if the source does not state it
    signal: np.ndarray              # raw vibration samples, in the unit of the source
    unit: Optional[str] = None
    timestamp: Optional[str] = None  # ISO 8601 when the source gives an absolute time
    elapsed_s: Optional[float] = None
    rpm: Optional[float] = None
    load: Optional[float] = None
    load_unit: Optional[str] = None
    condition: Optional[str] = None  # operating condition (CWRU load, FEMTO condition)
    ground_truth: Dict[str, object] = field(default_factory=dict)
    source_file: str = ""


def feature_row(rec: SignalRecord) -> Dict[str, object]:
    """Metadata plus the production time-domain features of one snapshot."""
    f = compute_features(rec.signal)
    row = {
        "dataset": rec.dataset, "experiment_id": rec.experiment_id, "bearing_id": rec.bearing_id,
        "run_id": rec.run_id, "seq_index": rec.seq_index, "channel": rec.channel,
        "timestamp": rec.timestamp, "elapsed_s": rec.elapsed_s, "fs_hz": rec.fs_hz,
        "unit": rec.unit, "rpm": rec.rpm, "load": rec.load, "load_unit": rec.load_unit,
        "condition": rec.condition, "samples_count": f["samples_count"],
        "rms": f["rms"], "kurtosis": f["kurtosis"], "peak_to_peak": f["peak_to_peak"],
        "mean": f["mean"], "std_dev": f["std_dev"], "min_value": f["min_value"], "max_value": f["max_value"],
        "signal_loss": f["rms"] < SIGNAL_LOSS_RMS,
        "source_file": rec.source_file,
    }
    for k, v in rec.ground_truth.items():
        row[f"gt_{k}"] = v
    return row
