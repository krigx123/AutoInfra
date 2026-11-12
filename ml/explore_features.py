
from pyspark.sql import SparkSession
from pyspark.sql.functions import col

spark = (
    SparkSession.builder
    .appName("AutoInfra-ChronologicalAnalysis")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("ERROR")

path = "hdfs://localhost:9000/autoinfra/processed/features/ims_dataset2"
df = spark.read.parquet(path)

for bearing in ["BRG-01", "BRG-03"]:
    print(f"\n--- Last 30 observations: {bearing} ---")

    df.filter(col("bearing_id") == bearing) \
        .select(
            "timestamp",
            "rms",
            "kurtosis",
            "peak_to_peak"
        ) \
        .orderBy(col("timestamp").desc()) \
        .limit(30) \
        .orderBy("timestamp") \
        .show(30, truncate=False)

spark.stop()
