"""Validation engine: dataset-specific splits, leakage prevention, metrics, thresholds, baselines,
score orientation, reproducibility, split consistency, prediction records, retrieval and the API.

Most tests use small synthetic feature tables (built in a temp dir) with the same columns as the
committed ones, so they need no raw data and run in seconds. Tests marked `needs_features` also
check the committed feature tables and the saved generalisation run v1.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.generalization import protocol
from ml.validation import engine, metrics as M, models as MD, scenarios, splits as S, store
from ml.validation.preprocess import scale_fold, windows
from ml.validation.thresholds import select_threshold

ROOT = Path(__file__).resolve().parents[1]
FEAT = ROOT / "outputs" / "generalization" / "features"
V1 = ROOT / "outputs" / "generalization" / "runs" / "v1"
needs_features = pytest.mark.skipif(not (FEAT / "ims_test2.csv.gz").exists(), reason="feature tables not built")
FAST_HP = {"deep_svdd": {"max_epochs": 3}, "lstm_autoencoder": {"max_epochs": 2}, "usad": {"epochs": 2}}


# ------------------------------------------------------------------------------ synthetic data
def _feat(rng, n, scale=1.0):
    return {"rms": rng.normal(1.0, 0.05, n) * scale, "kurtosis": rng.normal(0.0, 0.2, n) * scale,
            "peak_to_peak": rng.normal(5.0, 0.3, n) * scale}


def make_features(tmp: Path, seed: int = 0) -> Path:
    rng = np.random.default_rng(seed)
    # IMS test 2: bearing B1 fails (ims adapter); 60 snapshots per bearing; B1 degrades in the last 15
    parts = []
    for b in ("B1", "B2", "B3", "B4"):
        n = 60
        f = _feat(rng, n)
        if b == "B1":
            f["rms"][-15:] *= np.linspace(2, 4, 15)
            f["kurtosis"][-15:] += np.linspace(2, 6, 15)
        parts.append(pd.DataFrame({"dataset": "ims_test2", "bearing_id": b, "run_id": "ims_test2",
                                   "seq_index": np.arange(n), "channel": "ch" + b[1],
                                   "timestamp": pd.date_range("2004-02-12", periods=n, freq="10min").astype(str),
                                   "signal_loss": False, **f}))
    pd.concat(parts).to_csv(tmp / "ims_test2.csv.gz", index=False)
    # CWRU: one normal recording per load (40 windows) and two fault recordings per load (15 windows)
    parts, rid = [], 100
    for load in range(4):
        for kind, n, faulty in (("normal", 40, False), ("IR", 15, True), ("OR", 15, True)):
            f = _feat(rng, n, scale=1.0 + 0.05 * load)
            if faulty:
                f["rms"] *= 3
                f["kurtosis"] += 4
            parts.append(pd.DataFrame({"dataset": "cwru", "bearing_id": "DE-6205", "run_id": rid, "seq_index": np.arange(n),
                                       "channel": "DE", "load": float(load), "gt_fault": faulty, "gt_fault_type": kind,
                                       "signal_loss": False, **f}))
            rid += 1
    pd.concat(parts).to_csv(tmp / "cwru_normal12k.csv.gz", index=False)
    # FEMTO: two bearings per condition, 100 snapshots, degradation in the last 20 %
    parts = []
    for c in (1, 2, 3):
        for i in (1, 2):
            n = 100
            f = _feat(rng, n)
            f["rms"][-20:] *= np.linspace(2, 5, 20)
            b = f"Bearing{c}_{i}"
            parts.append(pd.DataFrame({"dataset": "femto", "bearing_id": b, "run_id": b, "seq_index": np.arange(n),
                                       "channel": "horizontal", "elapsed_s": np.arange(n) * 10.0, "signal_loss": False, **f}))
    pd.concat(parts).to_csv(tmp / "femto.csv.gz", index=False)
    return tmp


@pytest.fixture()
def feat(tmp_path):
    d = tmp_path / "features"
    d.mkdir()
    return make_features(d)


def fast_cfg(**kw):
    base = dict(kind="benchmark", datasets=["cwru_normal12k"], models=["lof", "isolation_forest"], seeds=[1, 2],
                hyperparameters=FAST_HP, run_id="t_" + uuid.uuid4().hex[:8])
    base.update(kw)
    return engine.RunConfig(**base)


# ------------------------------------------------------------------------------ splits
def test_ims_folds_are_chronological_per_bearing(feat):
    folds = S.build_family_folds(feat, "ims_test2")
    assert [f.fold_id for f in folds] == ["origin20", "origin30_production", "origin40"]
    for f in folds:
        for b, g in f.df.groupby("bearing_id"):
            tr, va, te = (g.loc[g["split"] == s, "seq_index"] for s in ("train", "val", "test"))
            assert tr.max() < va.min() and va.max() < te.min()
        assert set(f.df.loc[f.df["label"] == 1, "bearing_id"]) == {"B1"}
        assert (f.df.loc[f.df["label"] >= 0, "split"] == "test").all()


def test_ims_production_origin_matches_generalization_protocol(feat):
    fo = next(f for f in S.build_family_folds(feat, "ims_test2") if f.fold_id == "origin30_production")
    u = protocol.ims_unit("ims_test2", pd.read_csv(feat / "ims_test2.csv.gz"))
    key = ["bearing_id", "seq_index"]
    a = fo.df.set_index(key)[["split", "label"]].sort_index()
    b = u.df.set_index(key)[["split", "label"]].sort_index()
    assert a.equals(b)


def test_cwru_leave_one_load_out(feat):
    folds = S.build_family_folds(feat, "cwru_normal12k")
    assert len(folds) == 4
    for L, f in enumerate(folds):
        d = f.df
        assert set(d.loc[d["split"] == "test", "load"].astype(int)) == {L}
        assert set(d.loc[d["split"] == "val", "load"].astype(int)) == {(L + 1) % 4}
        assert L not in set(d.loc[d["split"] == "train", "load"].astype(int))
        assert not d.loc[d["split"] != "test", "gt_fault"].astype(bool).any()
        per_rec = d.groupby("run_id")["split"].nunique()
        assert (per_rec == 1).all()                      # a recording never spans partitions


def test_femto_bearing_holdout_within_condition(feat):
    folds = S.build_family_folds(feat, "femto")
    assert len(folds) == 6
    for f in folds:
        d = f.df
        fit_b = set(d.loc[d["split"].isin(["train", "val"]), "bearing_id"])
        test_b = set(d.loc[d["split"] == "test", "bearing_id"])
        assert len(fit_b) == 1 and len(test_b) == 1 and not fit_b & test_b
        assert {b[7] for b in fit_b | test_b} == {str(f.meta["condition"])}   # same operating condition


@needs_features
def test_real_folds_for_all_seven_families():
    folds = S.build_folds(FEAT)                          # asserts leakage-freedom of every fold
    by = {}
    for f in folds:
        by.setdefault(f.dataset, []).append(f)
    assert set(by) == set(S.FAMILIES) and len(S.FAMILIES) == 7
    assert [len(by[k]) for k in S.FAMILIES] == [3, 3, 3, 3, 4, 4, 6]
    units = {u.name: u for u in protocol.build_units(FEAT, ["ims_test1"])}
    fo = next(f for f in by["ims_test1"] if f.fold_id == "origin30_production")
    a = fo.df.set_index(["bearing_id", "seq_index"])[["split", "label"]].sort_index()
    b = units["ims_test1"].df.set_index(["bearing_id", "seq_index"])[["split", "label"]].sort_index()
    assert a.equals(b)


# ------------------------------------------------------------------------------ leakage
def test_leakage_checks_catch_violations(feat):
    f = S.build_family_folds(feat, "femto")[0]
    bad = S.Fold(f.dataset, "x", f.df.copy(), f.label_kind, "", f.group_col)
    test_b = bad.df.loc[bad.df["split"] == "test", "bearing_id"].iloc[0]
    i = bad.df.index[bad.df["bearing_id"] == test_b][0]
    bad.df.loc[i, "split"] = "train"                     # test bearing leaks into training
    bad.df.loc[i, "label"] = -1
    with pytest.raises(S.LeakageError):
        S.assert_fold_is_leakage_free(bad)

    g = S.build_family_folds(feat, "ims_test2")[1]
    fut = S.Fold(g.dataset, "x", g.df.copy(), g.label_kind, "", g.group_col)
    j = fut.df[(fut.df["split"] == "test")].index[-1]
    fut.df.loc[j, ["split", "label"]] = ["train", -1]    # a future snapshot used for training
    with pytest.raises(S.LeakageError):
        S.assert_fold_is_leakage_free(fut)

    lab = S.Fold(g.dataset, "x", g.df.copy(), g.label_kind, "", g.group_col)
    lab.df.loc[lab.df["split"] == "val", "label"] = 0    # labels outside the test partition
    with pytest.raises(S.LeakageError):
        S.assert_fold_is_leakage_free(lab)

    c = S.build_family_folds(feat, "cwru_normal12k")[0]
    flt = S.Fold(c.dataset, "x", c.df.copy(), c.label_kind, "", c.group_col)
    k = flt.df.index[flt.df["split"] == "train"][0]
    flt.df.loc[k, "gt_fault"] = True                     # a fault recording in training
    with pytest.raises(S.LeakageError):
        S.assert_fold_is_leakage_free(flt)


def test_scalers_fitted_on_training_rows_only(feat):
    f = S.build_family_folds(feat, "ims_test2")[1]
    sf = scale_fold(f.df)
    assert set(sum(sf.scaler_fit_rows.values(), [])) == set(f.df.loc[f.df["split"] == "train", "sample_id"])
    d2 = f.df.copy()
    d2.loc[d2["split"] != "train", ["rms", "kurtosis", "peak_to_peak"]] *= 100   # change val + test only
    sf2 = scale_fold(d2)
    for g in sf.scalers:
        assert np.allclose(sf.scalers[g].center_, sf2.scalers[g].center_)
        assert np.allclose(sf.scalers[g].scale_, sf2.scalers[g].scale_)
    tr = (f.df["split"] == "train").to_numpy()
    assert np.allclose(sf.x[tr], sf2.x[tr])


def test_windows_never_cross_partitions_or_look_ahead(feat):
    f = S.build_family_folds(feat, "ims_test2")[1]
    d = f.df
    x = np.arange(len(d), dtype=float)[:, None].repeat(3, axis=1)   # value = row position
    w = windows(d, x, 5)
    for i in range(len(d)):
        rows = w[i, :, 0].astype(int)
        assert rows.max() == i                                      # ends at the row itself, nothing later
        assert (d["seq_group"].to_numpy()[rows] == d["seq_group"].iloc[i]).all()
        assert (np.diff(d["seq_index"].to_numpy()[rows]) >= 0).all()


def test_threshold_uses_validation_scores_only(feat):
    f = S.build_family_folds(feat, "cwru_normal12k")[1]
    cfg = fast_cfg(models=["lof"], seeds=[1])
    r1 = engine.evaluate_fold(f, cfg, "a")
    g = S.Fold(f.dataset, f.fold_id, f.df.copy(), f.label_kind, f.description, f.group_col)
    te = g.df["split"] == "test"
    g.df.loc[te & (g.df["label"] >= 0), "label"] = 1 - g.df.loc[te & (g.df["label"] >= 0), "label"]  # flip test labels
    g.df.loc[te, ["rms", "kurtosis", "peak_to_peak"]] *= 7                                          # and test features
    r2 = engine.evaluate_fold(g, cfg, "b")
    assert r1["rows"][0]["threshold"] == r2["rows"][0]["threshold"]
    assert r1["rows"][0]["tp"] != r2["rows"][0]["tp"]          # metrics did change, so the test data mattered there
    v = np.array([1.0, 2.0, 3.0, 4.0, 100.0])
    assert select_threshold(v, "val_quantile", quantile=50)["threshold"] == 3.0
    t = select_threshold(v, "val_robust_z", k=3)
    assert t["threshold"] == pytest.approx(3.0 + 3 * 1.4826 * 1.0)
    with pytest.raises(ValueError):
        select_threshold(np.array([np.nan]))


# ------------------------------------------------------------------------------ metrics
def test_metrics_on_known_confusion():
    y = np.array([1, 1, 1, 0, 0, 0, 0, 0])
    p = np.array([1, 1, 0, 1, 0, 0, 0, 0])
    s = np.array([.9, .8, .3, .7, .2, .1, .4, .05])
    m = M.fold_metrics(y, p, s)
    assert (m["tp"], m["fn"], m["fp"], m["tn"]) == (2, 1, 1, 4)
    assert m["accuracy"] == pytest.approx(6 / 8) and m["precision"] == pytest.approx(2 / 3)
    assert m["recall"] == pytest.approx(2 / 3) and m["f1"] == pytest.approx(2 / 3)
    assert m["fpr"] == pytest.approx(1 / 5)
    assert m["roc_auc"] == pytest.approx(13 / 15)              # 13 of 15 (pos, neg) pairs ordered correctly
    assert 0 < m["pr_auc"] <= 1 and m["undefined"] == {}


def test_missing_classes_and_undefined_metrics_are_explicit():
    m = M.fold_metrics(np.zeros(5), np.zeros(5), np.arange(5.0))
    assert m["recall"] is None and m["precision"] is None and m["f1"] is None
    assert m["roc_auc"] is None and m["pr_auc"] is None and "one class" in m["undefined"]["roc_auc"]
    assert m["fpr"] == 0.0 and m["accuracy"] == 1.0
    m = M.fold_metrics(np.ones(4), np.ones(4), np.arange(4.0))
    assert m["fpr"] is None and m["recall"] == 1.0 and "no normal" in m["undefined"]["fpr"]
    agg = M.aggregate([{"f1": 0.5, "tp": 1}, {"f1": None, "tp": 2}, {"f1": float("nan"), "tp": 3}], ["f1"])
    assert agg["f1"] == {"mean": 0.5, "std": None, "min": 0.5, "max": 0.5, "n_defined": 1}
    assert agg["pooled_confusion"]["tp"] == 6
    assert M.fmt_mean_std(agg, "f1") == "0.500 (1 fold) [1/3 folds]"


def test_missing_class_fold_runs_and_reports_reason(feat, tmp_path):
    f = S.build_family_folds(feat, "cwru_normal12k")[0]
    d = f.df[~((f.df["split"] == "test") & (f.df["label"] == 1))].reset_index(drop=True)   # no faults in test
    g = S.Fold(f.dataset, f.fold_id, d, f.label_kind, f.description, f.group_col)
    r = engine.evaluate_fold(g, fast_cfg(models=["lof"], seeds=[1]), "m")["rows"][0]
    assert r["status"] == "completed" and r["roc_auc"] is None and r["recall"] is None
    assert "one class" in json.loads(r["undefined_metrics"])["roc_auc"]


# ------------------------------------------------------------------------------ models
@pytest.mark.parametrize("name", sorted(MD.REGISTRY))
def test_score_orientation_higher_is_more_anomalous(name):
    rng = np.random.default_rng(0)
    tr, va = rng.normal(size=(300, 3)), rng.normal(size=(80, 3))
    inl, out = rng.normal(size=(50, 3)), rng.normal(size=(50, 3)) + 8.0
    det = MD.make(name, **FAST_HP.get(name, {}))
    if det.input_kind == "window":
        mk = lambda a: np.repeat(a[:, None, :], MD.WINDOW, axis=1).astype(np.float32)  # noqa: E731
        tr, va, inl, out = mk(tr), mk(va), mk(inl), mk(out)
    det.fit(tr, va, seed=0)
    si, so = det.score(inl), det.score(out)
    assert si.shape == (50,) and np.isfinite(si).all() and np.isfinite(so).all()
    assert so.mean() > si.mean() and np.median(so) > np.percentile(si, 90)


def test_every_model_trains_and_predicts_on_a_small_fold(feat):
    f = S.build_family_folds(feat, "cwru_normal12k")[2]
    res = engine.evaluate_fold(f, fast_cfg(models=list(MD.REGISTRY), seeds=[3]), "all")
    assert {r["model"] for r in res["rows"]} == set(MD.REGISTRY)
    assert all(r["status"] == "completed" for r in res["rows"])
    n_scored = res["rows"][0]["n_scored"]
    for m, g in res["predictions"].groupby("model"):
        assert len(g) == n_scored and np.isfinite(g["score"]).all()
        assert ((g["score"] > g["threshold"]).astype(int) == g["predicted"]).all()
    assert all(r["train_time_s"] >= 0 and r["inference_ms_per_sample"] >= 0 for r in res["rows"])


def test_unsuitable_combination_is_skipped_with_a_reason(feat):
    assert MD.suitability("lof", 5, 3, 5)["suitable"] is False
    f = S.build_family_folds(feat, "cwru_normal12k")[0]
    d = f.df.copy()
    keep = d[d["split"] == "train"].index[:5]
    d = d[(d["split"] != "train") | d.index.isin(keep)].reset_index(drop=True)
    g = S.Fold(f.dataset, f.fold_id, d, f.label_kind, f.description, f.group_col)
    res = engine.evaluate_fold(g, fast_cfg(models=["lof"], seeds=[1]), "s")
    assert res["rows"][0]["status"] == "skipped" and "too few rows" in res["rows"][0]["skip_reason"]
    assert len(res["predictions"]) == 0


# ------------------------------------------------------------------------------ engine runs
def _run(feat, tmp_path, **kw):
    return engine.run(fast_cfg(**kw), runs_dir=tmp_path / "runs", feature_dir=feat)


def test_reproducible_results_for_the_same_seed(feat, tmp_path):
    kw = dict(datasets=["femto"], models=["isolation_forest", "deep_svdd", "usad"], seeds=[7])
    a, b = _run(feat, tmp_path, **kw), _run(feat, tmp_path, **kw)
    fa, fb = pd.read_csv(a / "fold_metrics.csv"), pd.read_csv(b / "fold_metrics.csv")
    cols = ["dataset", "fold_id", "model", "seed", "threshold", "tp", "fp", "fn", "tn", "roc_auc", "split_sha256"]
    pd.testing.assert_frame_equal(fa[cols], fb[cols])
    pa = pd.read_csv(a / "predictions" / "femto.csv.gz").drop(columns="run_id")
    pb = pd.read_csv(b / "predictions" / "femto.csv.gz").drop(columns="run_id")
    pd.testing.assert_frame_equal(pa, pb)


def test_all_models_use_identical_splits(feat, tmp_path):
    out = _run(feat, tmp_path, datasets=["ims_test2", "cwru_normal12k"], models=["lof", "one_class_svm", "deep_svdd"],
               seeds=[1])
    fm = pd.read_csv(out / "fold_metrics.csv")
    assert (fm.groupby(["dataset", "fold_id"])["split_sha256"].nunique() == 1).all()
    man = json.loads((out / "manifest.json").read_text())
    for _, r in fm.iterrows():
        assert man["fold_split_sha256"][f"{r['dataset']}/{r['fold_id']}"] == r["split_sha256"]
    for ds in ("ims_test2", "cwru_normal12k"):
        p = pd.read_csv(out / "predictions" / f"{ds}.csv.gz")
        ids = p.groupby(["fold_id", "model"])["sample_id"].apply(lambda s: tuple(sorted(s)))
        assert ids.groupby(level=0).nunique().eq(1).all()


def test_prediction_records_and_retrieval(feat, tmp_path, monkeypatch):
    out = _run(feat, tmp_path, datasets=["cwru_normal12k"], models=["isolation_forest"], seeds=[1])
    monkeypatch.setenv("AUTOINFRA_VALIDATION_RUNS", str(tmp_path / "runs"))
    rid = out.name
    p = pd.read_csv(out / "predictions" / "cwru_normal12k.csv.gz")
    for c in ("sample_id", "label", "predicted", "score", "threshold", "correct", "fold_id", "dataset", "outcome"):
        assert c in p.columns
    assert ((p["label"] == p["predicted"]).astype(int) == p["correct"]).all()
    fm = pd.read_csv(out / "fold_metrics.csv")
    for _, r in fm.iterrows():
        g = p[p["fold_id"] == r["fold_id"]]
        assert (g["outcome"] == "FP").sum() == r["fp"] and (g["outcome"] == "FN").sum() == r["fn"]
        assert len(g) == r["n_scored"]
    fp = store.predictions(rid, "cwru_normal12k", outcome="FP", limit=5000)
    assert fp["total"] == int(fm["fp"].sum()) and all(i["outcome"] == "FP" and i["correct"] is False for i in fp["items"])
    page = store.predictions(rid, "cwru_normal12k", limit=3, offset=2)
    assert len(page["items"]) == 3 and page["total"] == len(p)
    assert sum(page["outcome_counts"].values()) == len(p)
    folds = store.fold_results(rid, dataset="cwru_normal12k")
    assert len(folds) == 4 and all(f["undefined_metrics"] == {} or isinstance(f["undefined_metrics"], dict) for f in folds)
    agg = store.aggregate(rid)
    a = agg["results"][0]
    assert a["n_folds"] == 4 and a["metrics"]["f1"]["n_defined"] <= 4
    assert a["pooled_confusion"]["tp"] == int(fm["tp"].sum())
    cm = store.confusion(rid, "cwru_normal12k", "isolation_forest")
    assert cm["pooled_over_folds_by_seed"]["1"]["fp"] == int(fm["fp"].sum())
    assert len(store.split_manifests(rid)) == 4
    assert store.list_runs()[0]["run_id"] == rid and store.status(rid)["status"] == "completed"
    assert store.latest_completed("benchmark") == rid


def test_store_errors(feat, tmp_path, monkeypatch):
    out = _run(feat, tmp_path, datasets=["femto"], models=["lof"], seeds=[1])
    monkeypatch.setenv("AUTOINFRA_VALIDATION_RUNS", str(tmp_path / "runs"))
    for bad in ("nope", "../etc", "a/b"):
        with pytest.raises(store.StoreError) as e:
            store.status(bad)
        assert e.value.status == 404
    with pytest.raises(store.StoreError) as e:
        store.predictions(out.name, "cwru_normal12k")
    assert e.value.status == 404
    with pytest.raises(store.StoreError) as e:
        store.predictions(out.name, "femto", outcome="XX")
    assert e.value.status == 422
    with pytest.raises(store.StoreError) as e:
        store.fold_results(out.name, model="usad")
    assert e.value.status == 404


def test_runs_are_never_overwritten_and_config_is_validated(feat, tmp_path):
    cfg = fast_cfg(datasets=["femto"], models=["lof"], seeds=[1])
    engine.run(cfg, runs_dir=tmp_path / "runs", feature_dir=feat)
    with pytest.raises(FileExistsError):
        engine.run(cfg, runs_dir=tmp_path / "runs", feature_dir=feat)
    for bad in (dict(models=["gpt"]), dict(datasets=["mnist"]), dict(seeds=[]), dict(run_id="../x"),
                dict(threshold_params={"quantile": 101}), dict(kind="other")):
        with pytest.raises(ValueError):
            fast_cfg(**bad).validate()


def test_run_manifest_is_reproducible_metadata(feat, tmp_path):
    out = _run(feat, tmp_path, datasets=["femto"], models=["lof", "deep_svdd"], seeds=[5])
    man = json.loads((out / "manifest.json").read_text())
    assert man["status"] == "completed" and man["protected_artifacts_unchanged"] is True
    assert man["generalization_runs_unchanged"] is True
    assert man["config"]["seeds"] == [5] and man["threshold"]["selected_on"] == "validation partition only"
    assert man["models"]["deep_svdd"]["hyperparameters"]["max_epochs"] == 3
    assert set(man["feature_tables_sha256"]) >= {"femto.csv.gz"} and man["leakage_rules"]
    sp = json.loads((out / "splits.json").read_text())
    assert len(sp) == 6 and all(s["scored"]["n_pos"] > 0 for s in sp)


# ------------------------------------------------------------------------------ scenarios
@pytest.mark.skipif(not (V1 / "metrics_per_unit.csv").exists(), reason="generalisation run v1 not present")
def test_scenario_comparison_reads_saved_run_without_changing_it():
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in V1.glob("*") if p.is_file()}
    c = scenarios.compare("v1")
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in V1.glob("*") if p.is_file()}
    assert before == after
    assert c["scenario_definitions"]["S4_retrained"]["is_transfer"] is False
    assert c["scenario_definitions"]["S1_zero_shot"]["uses_target_train"] is False
    fam = {f["family"]: f for f in c["families"]}
    assert set(fam) == set(S.FAMILIES)
    assert fam["ims_test2"]["note"] and "not transfer" in fam["ims_test2"]["note"]
    v1 = pd.read_csv(V1 / "metrics_per_unit.csv")
    exp = v1[(v1["family"] == "cwru_normal12k") & (v1["scenario"] == "S2_target_scaling")]["f1"].mean()
    assert fam["cwru_normal12k"]["scenarios"]["S2_target_scaling"]["metrics"]["f1"]["mean"] == pytest.approx(exp)
    assert fam["femto"]["scenarios"]["S4_retrained"]["n_units"] == 6


@needs_features
@pytest.mark.skipif(not (V1 / "metrics_per_unit.csv").exists(), reason="generalisation run v1 not present")
def test_autoinfra_fold_reproduces_saved_generalization_s4():
    """The benchmark's AutoInfra model on the production IMS Test 2 fold is the generalisation study's S4."""
    fo = next(f for f in S.build_family_folds(FEAT, "ims_test2") if f.fold_id == "origin30_production")
    r = engine.evaluate_fold(fo, engine.RunConfig(models=["autoinfra_autoencoder"], seeds=[42]), "repro")["rows"][0]
    v1 = pd.read_csv(V1 / "metrics_per_unit.csv")
    ref = v1[(v1["unit"] == "ims_test2") & (v1["scenario"] == "S4_retrained") & (v1["seed"] == "42")].iloc[0]
    assert r["threshold"] == pytest.approx(ref["threshold"], rel=1e-6)
    assert (r["tp"], r["fp"], r["fn"], r["tn"]) == (ref["tp"], ref["fp"], ref["fn"], ref["tn"])


# ------------------------------------------------------------------------------ API
@pytest.fixture()
def api(feat, tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.validation_router import router
    from auth.deps import Principal, get_current_user
    from auth.permissions import permissions_for

    monkeypatch.setenv("AUTOINFRA_VALIDATION_RUNS", str(tmp_path / "runs"))
    monkeypatch.setattr(engine, "FEATURE_DIR", feat)
    role = {"value": "ENGINEER"}
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: Principal(uuid.uuid4(), "T", "t@x", role["value"],
                                                                     permissions_for(role["value"]))
    return TestClient(app), role


def test_api_runs_and_results(api):
    c, _ = api
    assert {m["name"] for m in c.get("/validation/models").json()["models"]} == set(MD.REGISTRY)
    assert c.get("/validation/benchmark/models").json()["autoinfra"] == "autoinfra_autoencoder"
    ds = c.get("/validation/datasets").json()["datasets"]
    assert {d["dataset"] for d in ds if d["available"]} == {"ims_test2", "cwru_normal12k", "femto"}
    assert next(d for d in ds if d["dataset"] == "ims_test1")["reason"]
    r = c.post("/validation/benchmark/runs", json={"datasets": ["cwru_normal12k"], "models": ["lof", "isolation_forest"],
                                                   "seeds": [1], "run_id": "api_bench"})
    assert r.status_code == 202 and r.json()["status"] == "queued"
    st = store.wait("api_bench", 300)
    assert st["status"] == "completed", st
    assert c.get("/validation/runs/api_bench/status").json()["status"] == "completed"
    assert c.get("/validation/runs", params={"kind": "benchmark"}).json()["runs"][0]["run_id"] == "api_bench"
    folds = c.get("/validation/runs/api_bench/folds", params={"model": "lof"}).json()["folds"]
    assert len(folds) == 4 and all("f1" in f and "undefined_metrics" in f for f in folds)
    agg = c.get("/validation/runs/api_bench/aggregate").json()["results"]
    assert {a["model"] for a in agg} == {"lof", "isolation_forest"}
    cm = c.get("/validation/runs/api_bench/confusion", params={"dataset": "cwru_normal12k", "model": "lof"}).json()
    assert cm["per_fold"][0]["layout"] == [["tn", "fp"], ["fn", "tp"]]
    pr = c.get("/validation/runs/api_bench/predictions",
               params={"dataset": "cwru_normal12k", "outcome": "FN", "limit": 10}).json()
    assert all(i["outcome"] == "FN" for i in pr["items"]) and "outcome_counts" in pr
    assert len(c.get("/validation/runs/api_bench/splits").json()["splits"]) == 4
    br = c.get("/validation/benchmark/results").json()
    assert br["run"]["run_id"] == "api_bench" and br["run"]["protected_artifacts_unchanged"] is True
    # errors
    assert c.get("/validation/runs/missing/status").status_code == 404
    assert c.get("/validation/runs/api_bench/predictions", params={"dataset": "cwru_normal12k", "outcome": "X"}).status_code == 422
    assert c.get("/validation/runs/api_bench/predictions", params={"dataset": "x", "limit": 0}).status_code == 422
    assert c.post("/validation/runs", json={"models": ["nope"]}).status_code == 422
    dup = c.post("/validation/benchmark/runs", json={"datasets": ["femto"], "models": ["lof"], "run_id": "api_bench"})
    assert dup.status_code == 409 and "detail" in dup.json()


def test_api_permissions(api):
    c, role = api
    role["value"] = "TECHNICIAN"                      # no evaluation:read
    assert c.get("/validation/models").status_code == 403
    assert c.post("/validation/runs", json={}).status_code == 403
    role["value"] = "ENGINEER"
    assert c.get("/validation/models").status_code == 200


@pytest.mark.skipif(not (V1 / "metrics_per_unit.csv").exists(), reason="generalisation run v1 not present")
def test_api_scenarios(api):
    c, _ = api
    r = c.get("/validation/scenarios", params={"version": "v1"})
    assert r.status_code == 200 and r.json()["scenario_definitions"]["S4_retrained"]["is_transfer"] is False
    assert c.get("/validation/scenarios", params={"version": "nope"}).status_code == 404


BENCH = ROOT / "outputs" / "validation" / "runs" / "benchmark_v1"


@pytest.mark.skipif(not (BENCH / "manifest.json").exists(), reason="committed benchmark run not present")
def test_committed_benchmark_is_complete_and_consistent(monkeypatch):
    monkeypatch.setenv("AUTOINFRA_VALIDATION_RUNS", str(BENCH.parent))
    man = json.loads((BENCH / "manifest.json").read_text())
    assert man["status"] == "completed" and man["protected_artifacts_unchanged"] and man["generalization_runs_unchanged"]
    fm = pd.read_csv(BENCH / "fold_metrics.csv")
    assert set(fm["dataset"]) == set(S.FAMILIES) and set(fm["model"]) == set(MD.REGISTRY)
    assert (fm.groupby(["dataset", "fold_id"])["split_sha256"].nunique() == 1).all()   # same split for every model
    for ds in ("cwru_normal48k", "ims_test2"):
        p = pd.read_csv(BENCH / "predictions" / f"{ds}.csv.gz")
        got = p.groupby(["fold_id", "model", "seed"])["outcome"].value_counts().unstack(fill_value=0)
        ref = fm[fm["dataset"] == ds].set_index(["fold_id", "model", "seed"])
        for k in ("tp", "fp", "fn", "tn"):
            assert (got[k.upper()].sort_index() == ref[k].sort_index()).all()
    r = store.aggregate("benchmark_v1", dataset="femto", model="isolation_forest")["results"][0]
    assert r["metrics"]["precision"]["n_defined"] <= r["n_folds"]
