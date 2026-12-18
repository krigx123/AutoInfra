"""
Undo readings added through Upload data (POST /ingest/raw, /ingest/features) and put the alerts back
to what the stored readings alone produce.

The recorded IMS run (loaded by setup) is never touched: only rows whose feature_errors carry an
"ingest" stamp are removed, i.e. rows the upload service wrote.

    python scripts/undo_uploads.py               # show what would be removed (changes nothing)
    python scripts/undo_uploads.py --yes         # remove every uploaded reading and rebuild alerts
    python scripts/undo_uploads.py --batch <id>  # only one upload (id from "Recent uploads" / GET /ingest/batches)

In Docker:  docker compose --env-file .env.docker exec backend python scripts/undo_uploads.py --yes
Then restart the API (it caches fleet status in memory).

Alerts: notifications raised live by the uploads are deleted, then notification_service.backfill()
replays the remaining readings through the same rules, which restores the alerts the uploads had
updated or resolved. Acknowledge/snooze actions taken on those alerts after the upload are not kept.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from database.connection import get_session  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batch", action="append", help="upload batch id to undo (repeatable); default: all uploads")
    ap.add_argument("--yes", action="store_true", help="actually delete (without it, only report)")
    args = ap.parse_args()

    where = "feature_errors ? 'ingest'"
    params: dict = {}
    if args.batch:
        where += " AND feature_errors->'ingest'->>'batch_id' = ANY(:batches)"
        params["batches"] = args.batch

    with get_session() as s:
        rows = s.execute(text(
            f"SELECT component_id, count(*), min(event_timestamp), max(event_timestamp) FROM anomaly_events "
            f"WHERE {where} GROUP BY component_id ORDER BY component_id"), params).all()
        live = s.execute(text("SELECT count(*) FROM notifications WHERE backfilled = false")).scalar()
        batches = s.execute(text("SELECT count(*) FROM ingest_batches" + (" WHERE batch_id::text = ANY(:batches)" if args.batch else "")),
                            params).scalar()

    if not rows and not batches:
        print("No uploaded readings found. Nothing to undo.")
        return 0
    print("Uploaded readings found:")
    for comp, n, lo, hi in rows:
        print(f"  {comp}: {n} reading(s), {lo:%Y-%m-%d %H:%M} to {hi:%Y-%m-%d %H:%M} UTC")
    print(f"Upload records: {batches}.  Live (non-rebuilt) notifications: {live}.")
    if not args.yes:
        print("\nNothing changed. Run again with --yes to remove them and rebuild the alerts.")
        return 0

    bearings = sorted({r[0] for r in rows}) or ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
    with get_session() as s:
        n_ev = s.execute(text(f"DELETE FROM anomaly_events WHERE {where}"), params).rowcount
        n_nt = s.execute(text("DELETE FROM notifications WHERE backfilled = false AND component_id = ANY(:b)"),
                         {"b": bearings}).rowcount
        n_bt = s.execute(text("DELETE FROM ingest_batches" + (" WHERE batch_id::text = ANY(:batches)" if args.batch else "")),
                         params).rowcount
        s.commit()
    print(f"Removed {n_ev} reading(s), {n_nt} live notification(s), {n_bt} upload record(s).")

    from services.notification_service import backfill

    counts = backfill(bearings)
    print("Alerts rebuilt from the stored readings: " + ", ".join(f"{b} {c}" for b, c in counts.items()))
    print("Restart the API so the Overview picks this up (it caches fleet status in memory).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
