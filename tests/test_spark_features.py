"""Spark feature job: features match numpy/pandas, validation and rolling features are computed
from the data (plan step 5: "validate results against pandas on a small sample")."""
import json
import os
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from spark.feature_engineering import extract_features, parse_channel_map

T0 = datetime(2026, 1, 5, 8, 0, 0)


def _write_snapshots(folder: Path, n_files: int, n_rows: int, n_ch: int, seed: int = 0, bad_cells: int = 0,
                     clip_file: int | None = None):
    rng = np.random.default_rng(seed)
    data = {}
    for k in range(n_files):
        ts = T0 + timedelta(minutes=10 * k)
        sig = rng.normal(0, 0.05 + 0.02 * k, size=(n_rows, n_ch))  # vibration grows over time
        if clip_file == k:
            sig[0, 0], sig[1, 0] = 5.0, -5.0
        text = [" ".join(f"{v:.6f}" for v in row) for row in sig]
        for b in range(bad_cells):
            parts = text[b].split()
            parts[0] = "nan"
            text[b] = " ".join(parts)
        name = ts.strftime("%Y.%m.%d.%H.%M.%S")
        (folder / name).write_text("\n".join(text) + "\n", encoding="utf-8")
        data[ts] = sig
    return data


def test_features_match_numpy_and_pandas(tmp_path):
    data = _write_snapshots(tmp_path, n_files=2, n_rows=2048, n_ch=3, seed=7)
    cmap = parse_channel_map("A1:M1,A2:M2,A3:M3")
    for f in sorted(tmp_path.iterdir()):
        rows = extract_features((str(f), f.read_text(encoding="utf-8")), cmap, "TEST-MACHINE")
        sig = data[datetime.strptime(f.name, "%Y.%m.%d.%H.%M.%S")]
        sig = np.round(sig, 6)  # values as written to the file
        assert len(rows) == 3
        for i, r in enumerate(rows):
            x = sig[:, i]
            assert r[1] == "TEST-MACHINE" and r[2] == f"A{i + 1}" and r[3] == f"M{i + 1}"
            assert r[5] == 2048
            assert r[6] == pytest.approx(x.mean(), rel=1e-9, abs=1e-12)
            assert r[7] == pytest.approx(x.std(), rel=1e-9)
            assert r[8] == pytest.approx(np.sqrt((x ** 2).mean()), rel=1e-9)
            assert r[11] == pytest.approx(x.max() - x.min(), rel=1e-9)
            # pandas kurt() is the bias-corrected estimator; compare with the population formula
            assert r[12] == pytest.approx(pd.Series(x).kurt(), abs=0.02)
            assert r[12] == pytest.approx(((x - x.mean()) ** 4).mean() / x.var() ** 2 - 3.0, rel=1e-9)


def test_non_finite_values_are_dropped_and_counted(tmp_path):
    _write_snapshots(tmp_path, n_files=1, n_rows=100, n_ch=2, bad_cells=3)
    f = next(tmp_path.iterdir())
    rows = extract_features((str(f), f.read_text(encoding="utf-8")), parse_channel_map("S1:B1,S2:B2"), "M")
    assert rows[0][5] == 97 and rows[0][13] == 3
    assert rows[1][5] == 100 and rows[1][13] == 0


def test_wrong_column_count_raises(tmp_path):
    f = tmp_path / "2026.01.05.08.00.00"
    f.write_text("0.1 0.2\n0.1 0.2 0.3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="expected 2 columns"):
        extract_features((str(f), f.read_text(encoding="utf-8")), parse_channel_map("S1:B1,S2:B2"), "M")


@pytest.mark.skipif(shutil.which("java") is None, reason="Spark needs Java")
@pytest.mark.skipif(os.name == "nt" and not os.environ.get("HADOOP_HOME"),
                    reason="Spark on Windows needs winutils.exe and HADOOP_HOME to write Parquet")
def test_spark_job_validates_and_adds_rolling_features(tmp_path):
    pytest.importorskip("pyspark")
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    _write_snapshots(raw, n_files=8, n_rows=512, n_ch=2, seed=3, clip_file=5)
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ["PYTHONPATH"] = f"{Path(__file__).resolve().parents[1]}{os.pathsep}{os.environ.get('PYTHONPATH', '')}"
    from pyspark.sql import SparkSession
    from spark.feature_engineering import run_job

    spark = (SparkSession.builder.master("local[2]").appName("test-features")
             .config("spark.ui.enabled", "false").getOrCreate())
    try:
        report = run_job(spark, raw.as_uri(), out.as_uri(), parse_channel_map("S1:B1,S2:B2"), "M-TEST",
                         window_snapshots=3)
        agg = spark.read.parquet((out / "aggregates").as_uri()).toPandas()
        quality = json.loads((next((out / "quality").glob("part-*"))).read_text(encoding="utf-8"))
    finally:
        spark.stop()

    assert report == quality
    assert report["files"] == 8 and report["rows_expected"] == 16 and report["rows_written"] == 16
    assert report["duplicate_rows"] == 0 and report["saturated_channel_snapshots"] == 1
    assert report["typical_samples_per_snapshot"] == 512
    b1 = agg[agg.bearing_id == "B1"].sort_values("timestamp").reset_index(drop=True)
    expected = b1["rms"].rolling(3, min_periods=1).mean()
    assert np.allclose(b1["rms_roll_mean"], expected)
    assert pd.isna(b1.loc[0, "rms_rate_per_hour"])
    assert b1.loc[1, "rms_rate_per_hour"] == pytest.approx((b1.loc[1, "rms"] - b1.loc[0, "rms"]) * 6)
    assert (b1["rms"].diff().dropna() > 0).mean() > 0.5  # synthetic vibration grows over time
