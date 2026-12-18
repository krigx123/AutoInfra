"""
AutoInfra Phase 1: PySpark feature engineering over raw vibration snapshots
===========================================================================

Reads raw snapshot files (one file per snapshot, one whitespace-separated column per accelerometer
channel, file name = acquisition time "YYYY.MM.DD.HH.MM.SS"), computes per-channel time-domain
features, validates the data, adds rolling (time-window) features, and writes Parquet.

Outputs under --output (HDFS or local):
  features/    one row per snapshot per channel (the schema below)
  aggregates/  the same rows plus rolling features per bearing, ordered by time:
               rms / kurtosis rolling mean and std over the last N snapshots, RMS rate of change per hour
  quality/     one JSON row: files, rows expected vs written, duplicates, non-finite values dropped,
               short snapshots, saturated (clipped) and dead channels

Nothing about the IMS rig is fixed in the job any more: paths, Spark master, machine id and the
channel -> sensor/bearing map come from command-line options or environment variables, with the IMS
2nd test as the default. Run on a cluster with spark-submit (it then uses the cluster's master):

  spark-submit spark/feature_engineering.py --input hdfs:///autoinfra/raw/sensors/2nd_test \
      --output hdfs:///autoinfra/processed/ims_dataset2

or locally:  python -m spark.feature_engineering --master "local[*]" --input data/raw/2nd_test --output /tmp/out
"""
from __future__ import annotations

import re

import argparse
import json
import math
import os
from datetime import datetime
from math import fsum
from typing import Dict, List, Tuple

from pyspark.sql.types import (
    StructType, StructField, StringType,
    TimestampType, IntegerType, DoubleType
)

DEFAULT_INPUT = os.getenv("AUTOINFRA_RAW_PATH", "hdfs://localhost:9000/autoinfra/raw/sensors/2nd_test")
DEFAULT_OUTPUT = os.getenv("AUTOINFRA_FEATURES_PATH", "hdfs://localhost:9000/autoinfra/processed/features/ims_dataset2")
# Kept for backwards compatibility with earlier imports.
INPUT_PATH, OUTPUT_PATH = DEFAULT_INPUT, DEFAULT_OUTPUT

MACHINE_ID = os.getenv("AUTOINFRA_MACHINE_ID", "IMS-RIG-01")
# "sensor:bearing" pairs in column order. IMS 2nd test: 4 channels, one per bearing.
DEFAULT_CHANNEL_MAP = "S-001:BRG-01,S-002:BRG-02,S-003:BRG-03,S-004:BRG-04"
DAQ_LIMIT_V = float(os.getenv("AUTOINFRA_DAQ_LIMIT_V", "5.0"))  # NI DAQCard-6062E input range
DEAD_RMS_G = 0.01                                               # same floor as the ISO estimator


def parse_channel_map(spec: str) -> List[Tuple[str, str]]:
    pairs = []
    for item in spec.split(","):
        sensor, _, bearing = item.strip().partition(":")
        if not sensor or not bearing:
            raise ValueError(f"Bad channel map entry {item!r}; expected sensor:bearing")
        pairs.append((sensor.strip(), bearing.strip()))
    return pairs


CHANNEL_MAP = parse_channel_map(os.getenv("AUTOINFRA_CHANNEL_MAP", DEFAULT_CHANNEL_MAP))
SENSOR_IDS = [s for s, _ in CHANNEL_MAP]
BEARING_IDS = [b for _, b in CHANNEL_MAP]

# One output row per file per channel
schema = StructType([
    StructField("timestamp", TimestampType(), False),
    StructField("machine_id", StringType(), False),
    StructField("sensor_id", StringType(), False),
    StructField("bearing_id", StringType(), False),
    StructField("channel", IntegerType(), False),
    StructField("samples_count", IntegerType(), False),
    StructField("mean", DoubleType(), False),
    StructField("std_dev", DoubleType(), False),
    StructField("rms", DoubleType(), False),
    StructField("min_value", DoubleType(), False),
    StructField("max_value", DoubleType(), False),
    StructField("peak_to_peak", DoubleType(), False),
    StructField("kurtosis", DoubleType(), False),
    StructField("invalid_count", IntegerType(), False),
])


def channel_features(signal: List[float]) -> Dict[str, float]:
    """Time-domain features of one channel. Kurtosis is excess kurtosis (Pearson minus 3)."""
    n = len(signal)
    mean = fsum(signal) / n
    variance = fsum((x - mean) ** 2 for x in signal) / n
    kurt = (fsum((x - mean) ** 4 for x in signal) / (n * variance ** 2)) - 3.0 if variance > 0 else 0.0
    lo, hi = min(signal), max(signal)
    return {
        "mean": mean, "std_dev": variance ** 0.5, "rms": (fsum(x * x for x in signal) / n) ** 0.5,
        "min_value": lo, "max_value": hi, "peak_to_peak": hi - lo, "kurtosis": kurt,
    }


def extract_features(file_record, channel_map: List[Tuple[str, str]] | None = None, machine_id: str | None = None):
    """(path, text) of one snapshot file -> one feature tuple per channel, in `schema` order.

    Lines with the wrong number of columns still raise (a corrupt file must not pass silently).
    Non-numeric or non-finite values are dropped and counted in `invalid_count`.
    """
    cmap = channel_map or CHANNEL_MAP
    mid = machine_id or MACHINE_ID
    file_path, contents = file_record
    filename = re.split(r"[\\/]", file_path.rstrip("/\\"))[-1]  # "/" in URIs, "\\" in Windows paths
    timestamp = datetime.strptime(filename, "%Y.%m.%d.%H.%M.%S")

    n_ch = len(cmap)
    channels: List[List[float]] = [[] for _ in range(n_ch)]
    invalid = [0] * n_ch
    for line_number, line in enumerate(contents.splitlines(), start=1):
        if not line.strip():
            continue
        values = line.split()
        if len(values) != n_ch:
            raise ValueError(f"{filename}, line {line_number}: expected {n_ch} columns, got {len(values)}")
        for i, value in enumerate(values):
            try:
                v = float(value)
            except ValueError:
                invalid[i] += 1
                continue
            if math.isfinite(v):
                channels[i].append(v)
            else:
                invalid[i] += 1

    results = []
    for i, signal in enumerate(channels):
        if not signal:
            raise ValueError(f"No valid samples found in {filename}, channel {i + 1}")
        f = channel_features(signal)
        sensor_id, bearing_id = cmap[i]
        results.append((
            timestamp, mid, sensor_id, bearing_id, i + 1, len(signal),
            f["mean"], f["std_dev"], f["rms"], f["min_value"], f["max_value"], f["peak_to_peak"], f["kurtosis"],
            invalid[i],
        ))
    return results


def add_rolling_features(df, window_snapshots: int = 6):
    """Rolling mean/std of RMS and kurtosis over the last N snapshots per bearing, and RMS rate of
    change per hour against the previous snapshot. Window is in snapshots (6 x 10 min = 1 h for IMS)."""
    from pyspark.sql import Window, functions as F

    w = Window.partitionBy("machine_id", "bearing_id").orderBy("timestamp")
    roll = w.rowsBetween(-(window_snapshots - 1), 0)
    prev_rms = F.lag("rms").over(w)
    hours = (F.col("timestamp").cast("long") - F.lag("timestamp").over(w).cast("long")) / 3600.0
    return (
        df.withColumn("rms_roll_mean", F.avg("rms").over(roll))
        .withColumn("rms_roll_std", F.stddev_samp("rms").over(roll))
        .withColumn("kurtosis_roll_mean", F.avg("kurtosis").over(roll))
        .withColumn("kurtosis_roll_std", F.stddev_samp("kurtosis").over(roll))
        .withColumn("rms_rate_per_hour", F.when(hours > 0, (F.col("rms") - prev_rms) / hours))
        .withColumn("rolling_window_snapshots", F.lit(window_snapshots))
    )


def quality_report(df, n_files: int, n_channels: int, daq_limit_v: float = DAQ_LIMIT_V) -> Dict[str, object]:
    """Data validation computed from the data, not assumed: expected rows = files x channels."""
    from pyspark.sql import functions as F

    rows = df.count()
    dupes = rows - df.dropDuplicates(["machine_id", "timestamp", "channel"]).count()
    mode_row = df.groupBy("samples_count").count().orderBy(F.desc("count")).first()
    typical = int(mode_row["samples_count"]) if mode_row else 0
    agg = df.agg(
        F.sum("invalid_count").alias("invalid_values"),
        F.sum(F.when(F.col("samples_count") < typical, 1).otherwise(0)).alias("short"),
        F.sum(F.when((F.col("max_value") >= daq_limit_v * 0.999) | (F.col("min_value") <= -daq_limit_v * 0.999), 1).otherwise(0)).alias("saturated"),
        F.sum(F.when(F.col("rms") < DEAD_RMS_G, 1).otherwise(0)).alias("dead"),
        F.min("timestamp").alias("first"), F.max("timestamp").alias("last"),
    ).first()
    return {
        "files": n_files, "channels": n_channels, "rows_expected": n_files * n_channels, "rows_written": rows,
        "rows_match": rows == n_files * n_channels, "duplicate_rows": dupes,
        "typical_samples_per_snapshot": typical, "short_snapshots": int(agg["short"] or 0),
        "non_finite_values_dropped": int(agg["invalid_values"] or 0),
        "saturated_channel_snapshots": int(agg["saturated"] or 0), "daq_limit_v": daq_limit_v,
        "dead_channel_snapshots": int(agg["dead"] or 0), "dead_rms_floor_g": DEAD_RMS_G,
        "first_timestamp": str(agg["first"]), "last_timestamp": str(agg["last"]),
    }


def run_job(spark, input_path: str, output_path: str, channel_map=None, machine_id: str | None = None,
            window_snapshots: int = 6, strict: bool = True) -> Dict[str, object]:
    cmap = channel_map or CHANNEL_MAP
    mid = machine_id or MACHINE_ID
    raw_files = spark.sparkContext.wholeTextFiles(input_path, minPartitions=8)
    n_files = raw_files.count()
    if n_files == 0:
        raise ValueError(f"No input files found at {input_path}")
    features_df = spark.createDataFrame(raw_files.flatMap(lambda r: extract_features(r, cmap, mid)), schema).cache()
    report = quality_report(features_df, n_files, len(cmap))
    if strict and (not report["rows_match"] or report["duplicate_rows"]):
        raise ValueError(f"Data validation failed: {json.dumps(report)}")

    features_df.write.mode("overwrite").parquet(f"{output_path.rstrip('/')}/features")
    add_rolling_features(features_df, window_snapshots).write.mode("overwrite").parquet(f"{output_path.rstrip('/')}/aggregates")
    spark.createDataFrame([(json.dumps(report),)], "report string").coalesce(1).write.mode("overwrite").text(
        f"{output_path.rstrip('/')}/quality")
    features_df.unpersist()
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--input", default=DEFAULT_INPUT)
    ap.add_argument("--output", default=DEFAULT_OUTPUT)
    ap.add_argument("--master", default=os.getenv("SPARK_MASTER"),
                    help="Spark master, e.g. local[*] or yarn. Omit under spark-submit to use the cluster's.")
    ap.add_argument("--machine-id", default=MACHINE_ID)
    ap.add_argument("--channel-map", default=os.getenv("AUTOINFRA_CHANNEL_MAP", DEFAULT_CHANNEL_MAP),
                    help='Column order as "sensor:bearing,..."')
    ap.add_argument("--rolling-window", type=int, default=6, help="Snapshots in the rolling window")
    ap.add_argument("--no-strict", action="store_true", help="Write even if validation finds problems")
    args = ap.parse_args(argv)

    from pyspark.sql import SparkSession

    builder = SparkSession.builder.appName("AutoInfra-FeatureEngineering")
    if args.master:
        builder = builder.master(args.master)
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    try:
        print(f"Reading vibration files from {args.input} ...")
        report = run_job(spark, args.input, args.output, parse_channel_map(args.channel_map), args.machine_id,
                         args.rolling_window, strict=not args.no_strict)
        print("Data quality:", json.dumps(report, indent=2))
        print(f"Wrote features, aggregates and quality report under {args.output}")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
