"""
Upload path (services/ingest_service.py, POST /ingest/*): feature formulas, parsing, scoring that reproduces
the stored predictions, and one storing round trip at a far-future time that is removed again afterwards.
Requires the shared model checkpoint (python -m ml.reproduce_checkpoint) and, for storing, PostgreSQL.
"""

import io
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from services import ingest_service as ing

ROOT = ing.ROOT
PRED = ROOT / "outputs" / "predictions" / "anomaly_predictions_shared.csv"
client = None


def _client():
    global client
    if client is None:
        from api.main import app

        client = TestClient(app)
    return client


def _needs_checkpoint():
    try:
        ing._model_bundle()
    except ing.IngestError as exc:
        pytest.skip(str(exc))


# --------------------------------------------------------------------------- features and parsing

def test_compute_features_matches_spark_formulas():
    x = np.array([1.0, -1.0, 2.0, -2.0, 0.5, 3.0])
    f = ing.compute_features(x)
    mean = x.mean()
    var = ((x - mean) ** 2).mean()  # population variance, as in spark/feature_engineering.py
    assert f["rms"] == pytest.approx(np.sqrt((x**2).mean()))
    assert f["peak_to_peak"] == pytest.approx(5.0)
    assert f["kurtosis"] == pytest.approx(((x - mean) ** 4).mean() / var**2 - 3.0)  # excess kurtosis
    assert f["std_dev"] == pytest.approx(np.sqrt(var))


def test_constant_signal_has_zero_kurtosis_not_nan():
    f = ing.compute_features(np.zeros(2048))
    assert f["kurtosis"] == 0.0 and f["rms"] == 0.0


def _raw_file(cols: int, rows: int = 2048, seed: int = 0) -> bytes:
    rng = np.random.default_rng(seed)
    arr = rng.normal(0, 0.07, size=(rows, cols))
    buf = io.StringIO()
    np.savetxt(buf, arr, delimiter="\t", fmt="%.4f")
    return buf.getvalue().encode()


def test_raw_snapshot_four_columns_and_timestamp_from_filename():
    rows = ing.parse_raw_snapshot(_raw_file(4), "2004.02.19.06.32.39")
    assert [r["bearing_id"] for r in rows] == ing.BEARINGS
    assert rows[0]["timestamp"] == datetime(2004, 2, 19, 6, 32, 39, tzinfo=timezone.utc)
    assert all(0.05 < r["rms"] < 0.09 for r in rows)


def test_raw_snapshot_eight_columns_uses_first_channel_of_each_bearing():
    content = _raw_file(8)
    arr = np.loadtxt(io.BytesIO(content))
    rows = ing.parse_raw_snapshot(content, "x.txt", timestamp="2004-02-19T06:32:39")
    for r, ch in zip(rows, [0, 2, 4, 6]):
        assert r["rms"] == pytest.approx(np.sqrt((arr[:, ch] ** 2).mean()))


@pytest.mark.parametrize(
    "content,name,match",
    [
        (_raw_file(4), "no_time.txt", "No timestamp"),
        (_raw_file(3), "2004.02.19.06.32.39", "Expected 4 columns"),
        (_raw_file(4, rows=100), "2004.02.19.06.32.39", "at least 1,024"),
        (b"a\tb\tc\td\n", "2004.02.19.06.32.39", "Could not read"),
    ],
)
def test_raw_snapshot_errors_say_what_to_fix(content, name, match):
    with pytest.raises(ing.IngestError, match=match):
        ing.parse_raw_snapshot(content, name)


def test_feature_csv_errors():
    with pytest.raises(ing.IngestError, match="missing columns: kurtosis"):
        ing.parse_feature_csv(b"timestamp,bearing_id,rms,peak_to_peak\n2004-02-19,BRG-01,0.1,1\n")
    with pytest.raises(ing.IngestError, match="Unknown bearing"):
        ing.parse_feature_csv(b"timestamp,bearing_id,rms,kurtosis,peak_to_peak\n2004-02-19,BRG-09,0.1,0,1\n")


# --------------------------------------------------------------------------- scoring

def test_feature_csv_scoring_reproduces_stored_predictions():
    _needs_checkpoint()
    pred = pd.read_csv(PRED)
    sample = pd.concat([pred[pred.bearing_id == b].iloc[[0, 500, 980]] for b in ing.BEARINGS])
    csv = sample[["timestamp", "bearing_id", "rms", "kurtosis", "peak_to_peak"]].to_csv(index=False).encode()
    scored = ing.score_rows(ing.parse_feature_csv(csv))
    for s, (_, ref) in zip(scored, sample.iterrows()):
        assert s.reconstruction_error == pytest.approx(ref.reconstruction_error, rel=1e-3)
        assert s.anomaly_status == ref.anomaly_status


def test_dry_run_via_api_scores_without_storing():
    _needs_checkpoint()
    r = _client().post(
        "/ingest/raw",
        files={"file": ("2004.02.19.06.32.39", _raw_file(4), "text/plain")},
        data={"dry_run": "true"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["dry_run"] is True and body["inserted"] == 0
    assert len(body["snapshots"]) == 4 and not any(s["stored"] for s in body["snapshots"])


def test_api_rejects_unreadable_upload_with_422():
    r = _client().post("/ingest/features", files={"file": ("f.csv", b"nope\n1\n", "text/csv")}, data={"dry_run": "true"})
    assert r.status_code == 422 and "missing columns" in r.json()["detail"]


# --------------------------------------------------------------------------- storing round trip

FUTURE = pd.Timestamp("2099-01-01T00:00:00Z")


def _cleanup(batch_ids):
    from sqlalchemy import delete

    from database.connection import get_session
    from database.models.models import AnomalyEvent, IngestBatch, Notification
    from services import notification_service

    with get_session() as s:
        s.execute(delete(AnomalyEvent).where(AnomalyEvent.component_id == "BRG-03", AnomalyEvent.event_timestamp >= FUTURE.to_pydatetime()))
        s.execute(delete(Notification).where(Notification.component_id == "BRG-03", Notification.first_event_at >= FUTURE.to_pydatetime()))
        for b in batch_ids:
            s.execute(delete(IngestBatch).where(IngestBatch.batch_id == b))
        s.commit()
    notification_service.backfill(["BRG-03"])  # restore BRG-03's notification state from the recorded run
    ing.invalidate_caches()


def test_store_flagged_readings_is_idempotent_and_raises_a_notification():
    _needs_checkpoint()
    pred = pd.read_csv(PRED)
    # Three strongly anomalous BRG-01 feature vectors from the end of the run, replayed as BRG-03 in 2099.
    late = pred[(pred.bearing_id == "BRG-01") & (pred.anomaly_status == "POTENTIAL_ANOMALY") & (pred.rms > 0.05)].tail(3)
    rows = [
        {"timestamp": (FUTURE + pd.Timedelta(minutes=10 * i)).isoformat(), "bearing_id": "BRG-03",
         "rms": r.rms, "kurtosis": r.kurtosis, "peak_to_peak": r.peak_to_peak}
        for i, r in enumerate(late.itertuples())
    ]
    csv = pd.DataFrame(rows).to_csv(index=False).encode()
    batches = []
    try:
        first = ing.ingest_feature_csv(csv, "test_future.csv")
        batches.append(first.batch_id)
        assert first.inserted == 3 and first.flagged == 3
        kinds = {(n["priority"], n.get("change")) for n in first.notifications}
        assert any(p in {"P1", "P2", "P3"} for p, _ in kinds), first.notifications
        again = ing.ingest_feature_csv(csv, "test_future.csv")
        batches.append(again.batch_id)
        assert again.inserted == 0 and again.skipped_existing == 3
        assert any(b["batch_id"] == first.batch_id for b in ing.list_batches())
    finally:
        _cleanup(batches)
