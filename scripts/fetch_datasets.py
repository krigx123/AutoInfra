"""
Download the raw bearing datasets used by ml/generalization into data/raw/ (gitignored).

    python -m scripts.fetch_datasets --dataset ims|cwru|femto|all

  ims    https://data.nasa.gov/docs/legacy/IMS.zip (NASA Prognostics Data Repository, ~1.06 GB,
         SHA-256 below); extracted to data/raw/ims/IMS/. The inner 1st/2nd/3rd_test.rar archives need
         `bsdtar` (Debian/Ubuntu: apt-get install libarchive-tools) or `unrar`.
  cwru   the 40 .mat files listed in docs/datasets/cwru_manifest.csv from engineering.case.edu, each
         checked against the SHA-256 recorded there.
  femto  the PHM 2012 learning set (6 bearings) from the GitHub mirror
         wkzs111/phm-ieee-2012-data-challenge-dataset (the FEMTO-ST page is no longer served; mirror
         licence unknown, cite Nectoux et al. 2012). Files are fetched until the first missing index
         and the per-bearing counts are compared with the counts the study used.

Idempotent: files already present (and matching their checksum when one is recorded) are kept.
Large raw data are never committed; see docs/datasets/README.md.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
IMS_URL = "https://data.nasa.gov/docs/legacy/IMS.zip"
IMS_SHA256 = "6cb42c263b0281c725abf99f4b9fcf49915c949f31dbd2333877dc2e06ce9ec2"
FEMTO_BASE = "https://raw.githubusercontent.com/wkzs111/phm-ieee-2012-data-challenge-dataset/master/Learning_set"
FEMTO_COUNTS = {"Bearing1_1": 2803, "Bearing1_2": 871, "Bearing2_1": 911,
                "Bearing2_2": 797, "Bearing3_1": 515, "Bearing3_2": 1637}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, timeout: int = 120) -> bool:
    """Download url to dest atomically; False on HTTP 404."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
    except urllib.error.HTTPError as e:
        tmp.unlink(missing_ok=True)
        if e.code == 404:
            return False
        raise
    tmp.replace(dest)
    return True


def fetch_ims() -> None:
    d = RAW / "ims"
    z = d / "IMS.zip"
    if not (z.exists() and sha256(z) == IMS_SHA256):
        print(f"downloading {IMS_URL} (~1.06 GB)")
        download(IMS_URL, z, timeout=600)
    if sha256(z) != IMS_SHA256:
        sys.exit("IMS.zip checksum mismatch; the archive differs from the one this study used")
    out = d / "IMS"
    if not out.exists():
        with zipfile.ZipFile(z) as zf:
            zf.extractall(d)
    tool = shutil.which("bsdtar") or shutil.which("unrar")
    for rar in ("1st_test.rar", "2nd_test.rar", "3rd_test.rar"):
        target = {"1st_test.rar": "1st_test", "2nd_test.rar": "2nd_test", "3rd_test.rar": "4th_test"}[rar]
        if (out / target).exists():
            continue
        if not tool:
            sys.exit(f"cannot extract {rar}: install bsdtar (libarchive-tools) or unrar")
        cmd = [tool, "-xf", rar] if tool.endswith("bsdtar") else [tool, "x", "-o+", rar]
        subprocess.run(cmd, cwd=out, check=True)
    print("IMS ready:", ", ".join(sorted(p.name for p in out.iterdir() if p.is_dir())))


def fetch_cwru() -> None:
    d = RAW / "cwru"
    rows = list(csv.DictReader(open(ROOT / "docs" / "datasets" / "cwru_manifest.csv", newline="")))

    def one(r):
        p = d / f"{r['file_id']}.mat"
        if not (p.exists() and sha256(p) == r["sha256"]):
            download(r["url"], p)
        return r["file_id"], sha256(p) == r["sha256"]

    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "docs" / "datasets" / "cwru_manifest.csv", d / "manifest.csv")
    with ThreadPoolExecutor(8) as ex:
        bad = [fid for fid, ok in ex.map(one, rows) if not ok]
    if bad:
        sys.exit(f"CWRU checksum mismatch: {bad}")
    print(f"CWRU ready: {len(rows)} files")


def fetch_femto() -> None:
    for bearing, expected in FEMTO_COUNTS.items():
        d = RAW / "femto" / "Learning_set" / bearing

        def one(i):
            p = d / f"acc_{i:05d}.csv"
            return p.exists() or download(f"{FEMTO_BASE}/{bearing}/{p.name}", p, timeout=60)

        i, batch = 1, 64
        while True:
            with ThreadPoolExecutor(16) as ex:
                ok = list(ex.map(one, range(i, i + batch)))
            if not all(ok):
                break
            i += batch
        n = len(list(d.glob("acc_*.csv")))
        print(f"FEMTO {bearing}: {n} files" + ("" if n == expected else f" (study used {expected})"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="all", choices=["ims", "cwru", "femto", "all"])
    a = ap.parse_args()
    for name in (["ims", "cwru", "femto"] if a.dataset == "all" else [a.dataset]):
        {"ims": fetch_ims, "cwru": fetch_cwru, "femto": fetch_femto}[name]()


if __name__ == "__main__":
    main()
