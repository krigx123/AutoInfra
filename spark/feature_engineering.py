
from datetime import datetime
from math import fsum
from pathlib import PurePosixPath
from pyspark.sql import SparkSession
from pyspark.sql.types import (
    StructType, StructField, StringType,
    TimestampType, IntegerType, DoubleType
)

# HDFS locations
INPUT_PATH = (
    "hdfs://localhost:9000/"
    "autoinfra/raw/sensors/2nd_test"
)

OUTPUT_PATH = (
    "hdfs://localhost:9000/"
    "autoinfra/processed/features/ims_dataset2"
)

MACHINE_ID = "IMS-RIG-01"

SENSOR_IDS = ["S-001", "S-002", "S-003", "S-004"]
BEARING_IDS = ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]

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
])


def extract_features(file_record):
    file_path, contents = file_record

    # Extract timestamp from filename
    filename = PurePosixPath(file_path).name
    timestamp = datetime.strptime(filename, "%Y.%m.%d.%H.%M.%S")

    channels = [[], [], [], []]

    # Parse the four vibration columns
    for line_number, line in enumerate(contents.splitlines(), start=1):
        if not line.strip():
            continue

        values = line.split()

        if len(values) != 4:
            raise ValueError(
                f"{filename}, line {line_number}: "
                f"expected 4 columns, got {len(values)}"
            )

        for i, value in enumerate(values):
            channels[i].append(float(value))

    results = []

    for i, signal in enumerate(channels):
        if not signal:
            raise ValueError(f"No samples found in {filename}, channel {i + 1}")

        n = len(signal)

        mean = fsum(signal) / n
        variance = fsum((x - mean) ** 2 for x in signal) / n
        std_dev = variance ** 0.5
        rms = (fsum(x * x for x in signal) / n) ** 0.5

        min_value = min(signal)
        max_value = max(signal)
        peak_to_peak = max_value - min_value

        # Excess kurtosis (Pearson kurtosis minus 3)
        if variance > 0:
            kurtosis = (
                fsum((x - mean) ** 4 for x in signal)
                / (n * variance ** 2)
            ) - 3.0
        else:
            kurtosis = 0.0

        results.append((
            timestamp,
            MACHINE_ID,
            SENSOR_IDS[i],
            BEARING_IDS[i],
            i + 1,
            n,
            mean,
            std_dev,
            rms,
            min_value,
            max_value,
            peak_to_peak,
            kurtosis
        ))

    return results


def main():
    spark = (
        SparkSession.builder
        .appName("AutoInfra-FeatureEngineering")
        .master("local[*]")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    try:
        print("Reading IMS vibration files from HDFS...")

        raw_files = spark.sparkContext.wholeTextFiles(
            INPUT_PATH,
            minPartitions=8
        )

        feature_rdd = raw_files.flatMap(extract_features)

        print("Creating feature DataFrame...")

        features_df = spark.createDataFrame(feature_rdd, schema)

        # Materialize and validate before writing
        row_count = features_df.count()

        print(f"Generated feature rows: {row_count}")

        if row_count != 984 * 4:
            raise ValueError(
                f"Expected 3936 rows, but generated {row_count}. "
                "Check the input files and channel counts."
            )

        print("Feature schema:")
        features_df.printSchema()

        print("Sample feature records:")
        features_df.orderBy(
            "timestamp", "channel"
        ).show(8, truncate=False)

        print("Writing Parquet output to HDFS...")

        (
            features_df.write
            .mode("overwrite")
            .parquet(OUTPUT_PATH)
        )

        print("Feature engineering completed successfully.")
        print(f"Output location: {OUTPUT_PATH}")

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
