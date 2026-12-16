"""
Phase 6 / Big-data benchmark: time the PySpark feature job on 25 / 50 / 100 % of the data.

The real job (spark/feature_engineering.py) reads the raw IMS 2nd_test files from HDFS. Neither
HDFS nor the raw IMS files are available in this environment, so this benchmark:
  * generates a SYNTHETIC data set in the exact raw IMS format (984 files named
    YYYY.MM.DD.HH.MM.SS, 20,480 rows x 4 tab-separated channels, values with 3 decimals),
    i.e. the same file count and size as IMS 2nd_test, but random vibration-like signals;
  * runs the *unchanged* feature function `extract_features` and schema from
    spark/feature_engineering.py with Spark in local mode (local[*]) on the local file system;
  * times 25 / 50 / 100 % file subsets (repeats, median reported) and a single-process pure-Python
    baseline on the 25 % subset for reference.
Results are labelled "synthetic, local mode". Pass --raw-dir to point it at real IMS files.

Outputs: outputs/evaluation_phase6/spark/*.csv|json|png
Run:     python -m evaluation.bench_spark [--raw-dir DIR] [--repeats 2]
"""

from __future__ import annotations

import argparse
import os
import shutil
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from evaluation.common import REPO_ROOT, out_dir, run_metadata, write_json  # noqa: E402

SYNTH_DIR = REPO_ROOT / "data" / "raw" / "synthetic_ims_2nd_test"  # data/raw/ is git-ignored
N_FILES = 984
N_ROWS = 20480
START = datetime(2004, 2, 12, 10, 32, 39)


def _write_file(i: int) -> None:
    ts = START + timedelta(minutes=10 * i)
    path = SYNTH_DIR / ts.strftime("%Y.%m.%d.%H.%M.%S")
    if path.exists():
        return
    rng = np.random.default_rng(i)
    sig = rng.normal(0.0, 0.08, size=(N_ROWS, 4))
    # sparse impulses so kurtosis is non-trivial; amplitude grows towards the end like a degrading bearing
    hits = rng.random((N_ROWS, 4)) < 0.002
    sig += hits * rng.normal(0.0, 0.3 + 2.0 * i / N_FILES, size=(N_ROWS, 4))
    np.savetxt(path, np.clip(sig, -5, 5), fmt="%.3f", delimiter="\t")


def ensure_synthetic() -> list[Path]:
    SYNTH_DIR.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as ex:
        list(ex.map(_write_file, range(N_FILES), chunksize=16))
    return sorted(SYNTH_DIR.iterdir())


def spark_session():
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}{os.environ.get('PYTHONPATH', '')}"
    from pyspark.sql import SparkSession

    spark = (SparkSession.builder.appName("AutoInfra-Phase6-Benchmark").master("local[*]")
             .config("spark.driver.memory", "4g").config("spark.ui.enabled", "false").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def run_job(spark, files: list[Path], out_path: Path) -> tuple[float, int]:
    from spark.feature_engineering import extract_features, schema

    t0 = time.perf_counter()
    rdd = spark.sparkContext.wholeTextFiles(",".join(f"file://{p}" for p in files), minPartitions=8)
    df = spark.createDataFrame(rdd.flatMap(extract_features), schema)
    df.write.mode("overwrite").parquet(f"file://{out_path}")
    elapsed = time.perf_counter() - t0
    rows = spark.read.parquet(f"file://{out_path}").count()
    return elapsed, rows


def python_baseline(files: list[Path]) -> tuple[float, int]:
    from spark.feature_engineering import extract_features

    t0 = time.perf_counter()
    rows = [r for f in files for r in extract_features((str(f), f.read_text(encoding="utf-8")))]
    return time.perf_counter() - t0, len(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", type=Path, default=None, help="Directory of real IMS 2nd_test files")
    ap.add_argument("--repeats", type=int, default=2)
    args = ap.parse_args()

    od = out_dir("spark")
    t0 = time.perf_counter()
    if args.raw_dir:
        files, label = sorted(p for p in args.raw_dir.iterdir() if p.is_file()), "real IMS files, Spark local mode"
    else:
        files, label = ensure_synthetic(), "synthetic IMS-format files, Spark local mode"
    gen_s = time.perf_counter() - t0
    size_mb = sum(p.stat().st_size for p in files) / 1e6
    print(f"{len(files)} files, {size_mb:.0f} MB ({label}); prepared in {gen_s:.1f}s")

    scratch = Path(os.getenv("TMPDIR", "/tmp")) / "autoinfra_bench_parquet"
    t0 = time.perf_counter()
    spark = spark_session()
    startup_s = time.perf_counter() - t0
    rows = []
    try:
        run_job(spark, files[:8], scratch / "warmup")  # JVM / worker warm-up, not timed
        for frac in (0.25, 0.5, 1.0):
            subset = files[: max(1, int(round(len(files) * frac)))]
            times = []
            for r in range(args.repeats):
                el, n = run_job(spark, subset, scratch / f"f{int(frac * 100)}_{r}")
                times.append(el)
                print(f"  {int(frac * 100):>3}%  run {r + 1}: {el:.2f}s  rows={n}")
            rows.append({"fraction_pct": int(frac * 100), "files": len(subset),
                         "input_mb": round(sum(p.stat().st_size for p in subset) / 1e6, 1),
                         "feature_rows": n, "median_s": round(statistics.median(times), 2),
                         "min_s": round(min(times), 2), "max_s": round(max(times), 2), "repeats": len(times),
                         "files_per_s": round(len(subset) / statistics.median(times), 1), "engine": "spark local[*]"})
    finally:
        spark.stop()
        shutil.rmtree(scratch, ignore_errors=True)

    q = files[: int(round(len(files) * 0.25))]
    el, n = python_baseline(q)
    rows.append({"fraction_pct": 25, "files": len(q), "input_mb": round(sum(p.stat().st_size for p in q) / 1e6, 1),
                 "feature_rows": n, "median_s": round(el, 2), "min_s": round(el, 2), "max_s": round(el, 2), "repeats": 1,
                 "files_per_s": round(len(q) / el, 1), "engine": "single-process python (same function)"})
    print(f"  python baseline 25%: {el:.2f}s rows={n}")

    res = pd.DataFrame(rows)
    res.to_csv(od / "spark_benchmark.csv", index=False)
    write_json(od / "spark_benchmark.json", {"data": label, "n_files_total": len(files), "total_mb": round(size_mb, 1),
                                             "spark_startup_s": round(startup_s, 2), "results": rows, "run": run_metadata()})
    sp = res[res.engine.str.startswith("spark")]
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot(sp.fraction_pct, sp.median_s, marker="o", color="#6F9FD8", label="Spark local[*] (median)")
    py = res[~res.engine.str.startswith("spark")]
    ax.scatter(py.fraction_pct, py.median_s, color="#E0524F", label="single-process Python", zorder=3)
    ax.set_xlabel("% of files"); ax.set_ylabel("wall time (s)"); ax.set_title(f"Feature job timing\n({label})")
    ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(od / "spark_benchmark.png", dpi=130); plt.close(fig)
    print(res.to_string(index=False))


if __name__ == "__main__":
    main()
