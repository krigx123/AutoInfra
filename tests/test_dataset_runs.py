"""Dataset evaluation mode of Fleet Overview: catalog, run orchestration and its API
(services/generalization_jobs.py, api/datasets_router.py).

No model is trained: jobs run tests/fake_generalization_runner.py in place of
`python -m ml.generalization.run` / `summarize`, against a temporary results folder. Read-only
tests also run against the committed run v1 (outputs/generalization/runs/v1). Needs no PostgreSQL.
"""
import ast
import json
import shutil
import sys
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import datasets_router
from api.main import app
from auth.deps import Principal, get_current_user
from auth.permissions import permissions_for
from ml.generalization import protocol
from services import generalization_jobs as gj

ROOT = Path(__file__).resolve().parents[1]
FAKE = Path(__file__).resolve().parent / "fake_generalization_runner.py"
V1 = ROOT / "outputs" / "generalization" / "runs" / "v1"
needs_v1 = pytest.mark.skipif(not (V1 / "summary.json").exists(), reason="run v1 not present")


def fake_commands(gen):
    return lambda version, family, seeds: [
        [sys.executable, str(FAKE), "run", str(gen), version, family],
        [sys.executable, str(FAKE), "summarize", str(gen), version, family],
    ]


@pytest.fixture
def gen(tmp_path):
    g = tmp_path / "generalization"
    shutil.copytree(ROOT / "outputs" / "generalization" / "features", g / "features",
                    ignore=shutil.ignore_patterns("*.csv.gz"))
    for p in (g / "features").glob("*.provenance.json"):
        (g / "features" / p.name.replace(".provenance.json", ".csv.gz")).write_bytes(b"")
    (g / "runs").mkdir()
    return g


@pytest.fixture
def mgr(gen):
    return gj.JobManager(gen_dir=gen, root=ROOT, commands=fake_commands(gen), preflight=False)


def wait_done(m, job_id, timeout=60):
    t = time.time()
    while time.time() - t < timeout:
        j = m.get(job_id)
        if j["status"] not in gj.ACTIVE:
            m.wait(5)
            return m.get(job_id)
        time.sleep(0.05)
    raise AssertionError("job did not finish")


# ------------------------------------------------------------------ catalog consistency with the pipeline
def test_seven_families_and_four_scenarios_match_the_pipeline():
    assert gj.FAMILIES == protocol.FAMILIES and len(gj.FAMILIES) == 7
    tree = ast.parse((ROOT / "ml" / "generalization" / "run.py").read_text())
    run_scen = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                    and getattr(n.targets[0], "id", "") == "SCENARIOS")
    assert gj.SCENARIOS == run_scen
    tree = ast.parse((ROOT / "ml" / "generalization" / "summarize.py").read_text())
    labels = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                  and getattr(n.targets[0], "id", "") == "FAMILY_LABEL")
    assert {f: gj.FAMILY_INFO[f]["label"] for f in gj.FAMILIES} == labels
    # S4 is retraining on the target, never presented as transfer
    assert gj.SCENARIO_INFO["S4_retrained"]["kind"] == "within-dataset"
    assert {gj.SCENARIO_INFO[s]["kind"] for s in gj.SCENARIOS[:3]} == {"transfer"}
    assert gj.SCENARIO_INFO["S1_zero_shot"]["uses_target_data"] is False


def test_label_kinds_and_lead_time_rules():
    for f in gj.FAMILIES:
        info = gj.FAMILY_INFO[f]
        if f.startswith("cwru"):
            assert info["label_kind"] == "real" and info["lead_time_applicable"] is False
        else:
            assert info["label_kind"] == "proxy" and info["lead_time_applicable"] is True
    assert "not verified" in gj.LABEL_NOTE["proxy"]


@needs_v1
def test_catalog_reads_committed_run_v1():
    m = gj.JobManager(preflight=False)
    fams = {f["family"]: f for f in m.families()}
    assert list(fams) == gj.FAMILIES
    man = json.loads((V1 / "manifest.json").read_text())
    for f, e in fams.items():
        units = [u for u in man["units"] if u["family"] == f]
        assert e["status"]["state"] == "evaluated" and e["evaluation"]["version"] == "v1"
        assert e["evaluation"]["scored_positives"] == sum(u["scored_pos"] for u in units)
        assert e["evaluation"]["scored_negatives"] == sum(u["scored_neg"] for u in units)
        assert e["scenarios_available"] == gj.SCENARIOS
    assert fams["femto"]["sampling_hz"] == 25600.0 and fams["ims_test2"]["sampling_hz"] == 20000.0
    assert fams["cwru_normal48k"]["normal_sampling_assumed_hz"] == 48000.0


def test_prerequisites_report_missing_source_model(tmp_path):
    m = gj.JobManager(gen_dir=tmp_path, root=tmp_path)
    reasons = m.prerequisites("femto")
    assert any("autoencoder_SHARED.pt" in r for r in reasons)
    assert any("Feature table" in r for r in reasons)
    with pytest.raises(gj.NotRunnable):
        m.start(["femto"], [42], "single", "t@x")
    assert not (tmp_path / "jobs").exists() or not list((tmp_path / "jobs").glob("j*.json"))


# ------------------------------------------------------------------ execution
def test_single_dataset_run_completes_into_its_own_run_folder(mgr, gen):
    j = mgr.start(["femto"], [42], "single", "eng@x")
    assert j["status"] == "queued" and j["datasets"][0]["version"] == f"{j['job_id']}-femto"
    j = wait_done(mgr, j["job_id"])
    d = j["datasets"][0]
    assert j["status"] == "completed" and d["status"] == "completed"
    assert d["units_done"] == d["units_total"] == 6 and d["progress"] == 1.0 and j["progress"] == 1.0
    assert (gen / "runs" / d["version"] / "summary.json").exists()
    assert d["commands"][0][:3] == ["python", str(FAKE), "run"]  # recorded for reproducibility
    assert j["git_commit"] and j["seeds"] == [42]
    # the result is now the dataset's latest evaluation, and no other family changed
    e = {f["family"]: f for f in mgr.families()}
    assert e["femto"]["evaluation"]["version"] == d["version"] and e["femto"]["status"]["last_attempt"]["status"] == "completed"
    assert e["ims_test1"]["evaluation"] is None
    assert mgr.active() is None and not (gen / "jobs" / ".active.lock").exists()


def test_all_seven_with_partial_failure_keeps_other_results(mgr, gen, monkeypatch):
    monkeypatch.setenv("FAKE_FAIL", "ims_test3,cwru_normal48k")
    j = wait_done(mgr, mgr.start(list(gj.FAMILIES), [1], "all", "eng@x")["job_id"])
    st = {d["family"]: d for d in j["datasets"]}
    assert j["status"] == "partial"
    assert [d["family"] for d in j["datasets"]] == gj.FAMILIES
    assert st["ims_test3"]["status"] == "failed" and "exited with code 1" in st["ims_test3"]["error"]
    assert "synthetic failure" in st["ims_test3"]["error"]
    assert st["cwru_normal48k"]["status"] == "failed" and st["cwru_normal48k"]["units_done"] == 3
    done = [f for f, d in st.items() if d["status"] == "completed"]
    assert sorted(done) == sorted(set(gj.FAMILIES) - {"ims_test3", "cwru_normal48k"})
    assert j["counts"]["completed"] == 5 and j["counts"]["failed"] == 2
    for f in done:
        assert (gen / "runs" / st[f]["version"] / "summary.json").exists()
    # a failed dataset never shows as evaluated
    assert {f["family"]: f["evaluation"] for f in mgr.families()}["ims_test3"] is None
    assert (gen / "jobs" / j["job_id"] / "ims_test3.log").exists()


def test_all_fail_is_failed_and_bad_manifest_is_not_success(mgr, monkeypatch):
    monkeypatch.setenv("FAKE_FAIL", "femto")
    assert wait_done(mgr, mgr.start(["femto"], [1], "single", "x")["job_id"])["status"] == "failed"
    monkeypatch.setenv("FAKE_FAIL", "")
    monkeypatch.setenv("FAKE_BAD_MANIFEST", "ims_test2")
    j = wait_done(mgr, mgr.start(["ims_test2"], [1], "single", "x")["job_id"])
    assert j["status"] == "failed" and "no completed manifest" in j["datasets"][0]["error"]


def test_duplicate_concurrent_run_is_refused_and_progress_is_visible(mgr, monkeypatch):
    monkeypatch.setenv("FAKE_SLEEP", "0.4")
    j = mgr.start(["femto", "ims_test1"], [1], "multiple", "x")
    with pytest.raises(gj.JobConflict):
        mgr.start(["ims_test2"], [1], "single", "x")
    # a second manager on the same folder (another API worker) is refused by the lock file
    other = gj.JobManager(gen_dir=mgr.gen, root=ROOT, commands=mgr.commands, preflight=False)
    with pytest.raises(gj.JobConflict):
        other.start(["ims_test2"], [1], "single", "x")
    seen = set()
    t = time.time()
    while time.time() - t < 30:
        cur = mgr.get(j["job_id"])
        d = cur["datasets"][0]
        if d["status"] == "running":
            seen.add((d["phase"], d["units_done"]))
        if cur["status"] not in gj.ACTIVE:
            break
        time.sleep(0.05)
    assert any(0 < u < 6 for _, u in seen), seen   # partial progress observed while femto ran
    assert wait_done(mgr, j["job_id"])["status"] == "completed"
    assert wait_done(mgr, mgr.start(["ims_test2"], [1], "single", "x")["job_id"])["status"] == "completed"


def test_cancel_stops_current_and_skips_remaining(mgr, monkeypatch):
    monkeypatch.setenv("FAKE_SLEEP", "0.5")
    j = mgr.start(["femto", "ims_test1"], [1], "multiple", "x")
    t = time.time()
    while mgr.get(j["job_id"])["datasets"][0]["status"] != "running" and time.time() - t < 10:
        time.sleep(0.05)
    mgr.cancel(j["job_id"])
    j = wait_done(mgr, j["job_id"])
    assert j["status"] == "cancelled"
    assert [d["status"] for d in j["datasets"]] == ["cancelled", "cancelled"]
    assert all(d["status"] != "completed" for d in j["datasets"])


def test_job_left_running_by_a_dead_server_is_interrupted(gen):
    jobs = gen / "jobs"
    jobs.mkdir()
    jid = "j20261217T000000-abcd"
    (jobs / f"{jid}.json").write_text(json.dumps({
        "job_id": jid, "kind": "single", "families": ["femto"], "seeds": [1], "created_utc": "2026-12-17T00:00:00+00:00",
        "status": "running", "finished_utc": None,
        "datasets": [{"family": "femto", "version": f"{jid}-femto", "status": "running", "phase": "run",
                      "units_total": 6, "units_done": 0, "log": str(jobs / jid / "femto.log")}]}))
    (jobs / ".active.lock").write_text(json.dumps({"job_id": jid, "pid": 2**22 + 12345}))  # no such process
    m = gj.JobManager(gen_dir=gen, root=ROOT, commands=fake_commands(gen), preflight=False)
    j = m.get(jid)
    assert j["status"] == "interrupted" and j["datasets"][0]["status"] == "interrupted"
    assert m.active() is None
    assert wait_done(m, m.start(["femto"], [1], "single", "x")["job_id"])["status"] == "completed"


def test_existing_run_folder_is_never_overwritten(mgr, gen):
    j = wait_done(mgr, mgr.start(["ims_test2"], [1], "single", "x")["job_id"])
    folder = gen / "runs" / j["datasets"][0]["version"]
    before = (folder / "manifest.json").read_bytes()
    j2 = wait_done(mgr, mgr.start(["ims_test2"], [1], "single", "x")["job_id"])
    assert j2["datasets"][0]["version"] != j["datasets"][0]["version"]
    assert (folder / "manifest.json").read_bytes() == before


# ------------------------------------------------------------------ API
def principal(role):
    return Principal(user_id=uuid.uuid4(), full_name=f"Test {role}", email=f"{role.lower()}@autoinfra.test",
                     role=role, permissions=permissions_for(role))


@pytest.fixture
def api(mgr):
    app.dependency_overrides[datasets_router.manager] = lambda: mgr
    app.dependency_overrides[get_current_user] = lambda: principal("ENGINEER")
    yield TestClient(app)
    app.dependency_overrides.pop(datasets_router.manager, None)


def test_api_catalog_scenarios_and_validation(api):
    r = api.get("/datasets/families")
    assert r.status_code == 200
    b = r.json()
    assert [f["family"] for f in b["families"]] == gj.FAMILIES
    assert [s["id"] for s in b["scenarios"]] == gj.SCENARIOS and b["default_seeds"] == gj.DEFAULT_SEEDS
    assert "not live telemetry" in b["notice"]
    assert [s["id"] for s in api.get("/datasets/scenarios").json()["scenarios"]] == gj.SCENARIOS
    assert api.post("/datasets/jobs", json={"families": ["c-mapss"]}).status_code == 422
    assert api.post("/datasets/jobs", json={"families": []}).status_code == 422
    assert api.post("/datasets/jobs", json={"families": ["femto"], "seeds": [1, 1]}).status_code == 422
    assert api.get("/datasets/families/nope/results").status_code == 404
    assert api.get("/datasets/families/femto/results").status_code == 404   # empty temp folder: not evaluated
    assert api.get("/datasets/jobs/../../etc").status_code == 404
    assert api.get("/datasets/jobs/j20990101T000000-ffff").status_code == 404


def test_api_run_single_then_all_and_read_results(api, mgr, monkeypatch):
    r = api.post("/datasets/jobs", json={"families": ["femto"], "seeds": [7]})
    assert r.status_code == 202 and r.json()["kind"] == "single"
    jid = r.json()["job_id"]
    assert api.get("/datasets/jobs/active").json()["active_job"]["job_id"] in (jid, None)
    j = wait_done(mgr, jid)
    assert api.get(f"/datasets/jobs/{jid}").json()["status"] == "completed" == j["status"]
    res = api.get("/datasets/families/femto/results").json()
    assert res["run"]["version"] == f"{jid}-femto" and set(res["result"]["scenarios"]) == set(gj.SCENARIOS)
    assert res["family"]["label_kind"] == "proxy"

    monkeypatch.setenv("FAKE_FAIL", "cwru_normal12k")
    r = api.post("/datasets/jobs/all", json={"seeds": [7]})
    assert r.status_code == 202 and r.json()["kind"] == "all" and len(r.json()["datasets"]) == 7
    all_id = r.json()["job_id"]
    j = wait_done(mgr, all_id)
    assert j["status"] == "partial"
    agg = api.get("/datasets/aggregate", params={"job_id": all_id}).json()
    rows = {x["family"]: x for x in agg["rows"]}
    assert rows["cwru_normal12k"]["version"] is None and rows["cwru_normal12k"]["scenarios"] == {}
    assert rows["femto"]["version"] == f"{all_id}-femto"
    # newest per family when no job/version is named: each row names its own run
    latest = {x["family"]: x["version"] for x in api.get("/datasets/aggregate").json()["rows"]}
    assert latest["femto"] == f"{all_id}-femto" and latest["cwru_normal12k"] is None
    hist = api.get("/datasets/jobs").json()["jobs"]
    assert [h["job_id"] for h in hist[:2]] == [all_id, jid]
    runs = api.get("/datasets/runs").json()["runs"]
    assert {x["version"] for x in runs} >= {f"{jid}-femto", f"{all_id}-femto"}
    assert all(x["job_id"] for x in runs)
    assert api.get("/datasets/families/femto/results", params={"version": f"{jid}-femto"}).json()["run"]["version"] == f"{jid}-femto"


def test_api_conflict_and_cancel(api, mgr, monkeypatch):
    monkeypatch.setenv("FAKE_SLEEP", "0.4")
    jid = api.post("/datasets/jobs", json={"families": ["femto"]}).json()["job_id"]
    r = api.post("/datasets/jobs/all", json={})
    assert r.status_code == 409 and jid in r.json()["detail"]
    assert api.post(f"/datasets/jobs/{jid}/cancel").status_code == 200
    assert wait_done(mgr, jid)["status"] == "cancelled"


def test_api_permissions(api):
    app.dependency_overrides[get_current_user] = lambda: principal("TECHNICIAN")
    assert api.get("/datasets/families").status_code == 403
    assert api.post("/datasets/jobs/all", json={}).status_code == 403
    app.dependency_overrides[get_current_user] = lambda: principal("ENGINEER")
    assert api.get("/datasets/families").status_code == 200


def test_api_start_refused_when_environment_cannot_run(api, tmp_path):
    app.dependency_overrides[datasets_router.manager] = lambda: gj.JobManager(gen_dir=tmp_path, root=tmp_path)
    r = api.post("/datasets/jobs/all", json={})
    assert r.status_code == 422 and "autoencoder_SHARED.pt" in r.json()["detail"]
    b = api.get("/datasets/families").json()
    assert b["blocked_reasons"] and all(f["blocked_reasons"] for f in b["families"])


@needs_v1
def test_api_results_v1_for_every_family_and_existing_route_unchanged(api):
    app.dependency_overrides[datasets_router.manager] = lambda: gj.JobManager(preflight=False)
    for f in gj.FAMILIES:
        r = api.get(f"/datasets/families/{f}/results", params={"version": "v1"})
        assert r.status_code == 200, f
        b = r.json()
        assert set(b["result"]["scenarios"]) == set(gj.SCENARIOS)
        m = b["result"]["scenarios"]["S1_zero_shot"]["metrics"]
        assert {"precision", "recall", "f1", "fpr", "roc_auc", "pr_auc", "tp", "fp", "fn", "tn"} <= set(m)
        assert b["result"]["label_kind"] == gj.FAMILY_INFO[f]["label_kind"]
    # values are served exactly as summary.json holds them
    s = json.loads((V1 / "summary.json").read_text())
    agg = {x["family"]: x for x in api.get("/datasets/aggregate", params={"version": "v1"}).json()["rows"]}
    for f in gj.FAMILIES:
        for sc in gj.SCENARIOS:
            assert agg[f]["scenarios"][sc]["metrics"] == s["families"][f]["scenarios"][sc]["metrics"]
    assert api.get("/datasets/results").status_code == 200   # original route still served
