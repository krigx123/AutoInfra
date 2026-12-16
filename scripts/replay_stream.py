"""
Live replay: stream recorded snapshots into an empty database, one 10-minute snapshot at a time,
through the same upload path a real sensor gateway would use (score -> store -> notify).

The recorded IMS run is fixed history; replay shows how AutoInfra behaves when the data arrives
live: the fleet fills in, risk rises, and notifications fire and escalate in order. It writes to a
separate database (default autoinfra_replay), so the main database is never touched.

    python scripts/replay_stream.py --create                 # make the database, migrate, seed the rig
    python scripts/replay_stream.py --speed 4                # 4 snapshots per second
    python scripts/run_app.py --db-name autoinfra_replay     # watch it in the web app (another terminal)

Sources: by default the recorded features in data/processed/ (real measurements). With
--raw-dir, raw IMS files (e.g. the NASA 2nd_test folder) are read and their features computed.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db-name", default="autoinfra_replay")
    ap.add_argument("--create", action="store_true", help="create the database (needs CREATEDB, else prints the command)")
    ap.add_argument("--speed", type=float, default=2.0, help="snapshots per second (0 = as fast as possible)")
    ap.add_argument("--start", type=int, default=0, help="skip this many snapshots")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many snapshots (0 = all)")
    ap.add_argument("--raw-dir", type=Path, help="folder of raw IMS files named YYYY.MM.DD.HH.MM.SS")
    args = ap.parse_args()

    os.environ["DB_NAME"] = args.db_name  # before any database import
    sys.path.insert(0, str(ROOT))
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")  # does not override DB_NAME
    if args.create:
        create_database(args.db_name)
    print(f"[replay] migrating {args.db_name}")
    subprocess.check_call([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env={**os.environ, "DB_NAME": args.db_name})

    from database.connection import get_session
    from database.seed_data import upsert_hierarchy

    with get_session() as session:
        upsert_hierarchy(session)
        session.commit()

    from services import ingest_service as ing

    batches = list(snapshot_batches(args.raw_dir))[args.start :]
    if args.limit:
        batches = batches[: args.limit]
    print(f"[replay] streaming {len(batches)} snapshots into {args.db_name}; Ctrl+C to stop")
    pause = 1.0 / args.speed if args.speed > 0 else 0.0
    for i, (label, rows) in enumerate(batches, 1):
        res = ing.ingest(rows, "replay", label)
        changes = [f"{n['change'].upper()} {n['title']}" for n in res.notifications if n.get("change") in ("new", "resolved")]
        flag = f"{res.flagged} flagged" if res.flagged else "normal"
        extra = "; " + "; ".join(changes) if changes else ""
        print(f"[replay] {i:4d}/{len(batches)} {label}: {res.inserted} stored, {flag}{extra}")
        if pause:
            time.sleep(pause)
    return 0


def snapshot_batches(raw_dir: Path | None):
    """Yield (label, rows) per snapshot time, oldest first."""
    from services import ingest_service as ing

    if raw_dir:
        files = sorted(p for p in raw_dir.iterdir() if ing.timestamp_from_filename(p.name))
        for f in files:
            yield f.name, ing.parse_raw_snapshot(f.read_bytes(), f.name)
        return
    import pandas as pd

    frames = [pd.read_parquet(ROOT / "data" / "processed" / f"{s}_features.parquet") for s in ("train", "val", "test")]
    df = pd.concat(frames, ignore_index=True)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    cols = ["bearing_id", "rms", "kurtosis", "peak_to_peak", "mean", "std_dev", "min_value", "max_value"]
    for ts, g in df.sort_values("timestamp").groupby("timestamp", sort=True):
        rows = [{"timestamp": ts.to_pydatetime(), **{c: (r[c] if c == "bearing_id" else float(r[c])) for c in cols}} for r in g.to_dict(orient="records")]
        yield ts.strftime("%Y.%m.%d.%H.%M.%S"), rows


def create_database(name: str) -> None:
    import psycopg2
    from psycopg2 import sql

    conn = psycopg2.connect(host=os.environ.get("DB_HOST", "localhost"), port=os.environ.get("DB_PORT", "5432"),
                            user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"], dbname="postgres")
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
        if cur.fetchone():
            print(f"[replay] database {name} exists")
            return
        try:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            print(f"[replay] created database {name}")
        except psycopg2.errors.InsufficientPrivilege:
            user = os.environ["DB_USER"]
            raise SystemExit(
                f"[replay] {user} may not create databases. As the postgres superuser run:\n"
                f'  psql -U postgres -c "CREATE DATABASE {name} OWNER {user}"\n'
                "then run this script again without --create."
            )


if __name__ == "__main__":
    raise SystemExit(main())
