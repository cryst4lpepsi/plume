"""The third run end to end on a tiny synthetic data set with the real time axis: training with every input
group (forecast weather swapped in for validation and test), saved predictions, and the run-3 evaluation."""
import json, sys
import numpy as np
import pytest

torch = pytest.importorskip("torch")
from plume.config import NH, REGIONS
from plume.data import build_graph


def write_region(root, region, n, rng):
    lat, lon = 50 + rng.random(n), 10 + rng.random(n)
    src, dst, dist, bear, _ = build_graph(lat, lon, 300.0)
    pm = rng.gamma(2, 5, (NH, n)).astype(np.float32)
    z = np.log1p(pm) - 2.5
    X = rng.normal(size=(NH, n, 14)).astype(np.float32); X[..., 0], X[..., 1] = z, 1
    FUT = rng.normal(size=(NH, n, 11)).astype(np.float32); FUT[..., 9:11] = rng.random((NH, n, 2)) < 0.05
    FX = rng.normal(size=(NH, n, 2, 5)).astype(np.float16)
    np.savez(root / "data/tensors" / f"{region}.npz", X=X, pm=pm, observed=np.ones((NH, n), bool), anchor=z, age=np.zeros((NH, n), np.float32),
             wind=rng.normal(size=(NH, n, 6)).astype(np.float32), cams=pm * 1.1, lat=lat, lon=lon, src=src, dst=dst, dist=dist, bear=bear,
             XE=rng.normal(size=(NH, n, 4)).astype(np.float32), FUT=FUT, FX=FX, SITE=rng.random((n, 4)).astype(np.float32))
    st = [dict(id=i, name=f"S{i}", city="C", iso="IN" if (region == "asia" and i % 2) else "DE", country="X", lat=float(lat[i]),
               lon=float(lon[i]), tz="Asia/Kolkata" if region == "asia" else "Europe/Berlin", type="background") for i in range(n)]
    (root / "data/processed" / f"{region}_stations.json").write_text(json.dumps(st))


def test_third_run_end_to_end(tmp_path, monkeypatch):
    rng = np.random.default_rng(0)
    for p in ("data/tensors", "data/processed", "data/runs", "data/preds", "results"):
        (tmp_path / p).mkdir(parents=True)
    for region in REGIONS:
        write_region(tmp_path, region, 4, rng)
    monkeypatch.chdir(tmp_path)
    from plume import data as D, train, evaluate
    D._cache.clear()
    monkeypatch.setattr(train, "RUNS", tmp_path / "data/runs"); monkeypatch.setattr(train, "PRED", tmp_path / "data/preds")
    common = ["--regions", "europe", "asia", "--epochs", "1", "--stride", "600", "--hidden", "8", "--layers", "1"]
    for tag, extra in (("r3_sh_s0", ["--inputs", "cal,fwx,cams,site,events"]),
                       ("r3_shw_s0", ["--inputs", "cal,fwx,cams,site,events", "--scheme", "winter"]),
                       ("r3_ref_s0", ["--preds", "test"])):
        monkeypatch.setattr(sys, "argv", ["train", "--tag", tag, *common, *extra])
        train.main()
    for f in ("europe_test_r3_sh_s0.npy", "europe_test_r3_sh_s0_actualwx.npy", "asia_wtest_r3_shw_s0_actualwx.npy", "asia_test_r3_ref_s0.npy"):
        assert (tmp_path / "data/preds" / f).exists(), f
    cfg = json.loads((tmp_path / "data/runs/r3_sh_s0.json").read_text())
    assert cfg["inputs"] == "cal,fwx,cams,site,events"
    (tmp_path / "data/runs/inputs.json").write_text(json.dumps({"kept": ["cal", "fwx", "cams", "site", "events"]}))
    monkeypatch.setattr(evaluate, "RUNS", tmp_path / "data/runs"); monkeypatch.setattr(evaluate, "PRED", tmp_path / "data/preds")
    monkeypatch.setattr(evaluate, "RES", tmp_path / "results")
    evaluate.main3()
    res = json.loads((tmp_path / "results/run3.json").read_text())
    t = res["asia"]["test"]
    assert {"plume", "plume_second_run_inputs", "plume_with_actual_weather", "persistence"} <= set(t)
    assert res["asia"]["slices"]["india"]["test"]["plume"]["seeds"] == 1
    assert res["europe"]["events"]["test"]["fireworks_nights"]["hours"] > 0
    ex = res["asia"]["extremes"]["test"]
    assert {"plume", "persistence", "cams"} <= set(ex) and ex["plume"]["exceedance"]["25"]["events"] > 0
    assert ex["plume"]["spike"]["hours"] > 0 and "india" in res["asia"]["extremes"]


def test_third_run_bundle_round_trip(tmp_path, monkeypatch):
    """A bundle of a model with every input group carries those inputs and forecasts one station."""
    test_third_run_end_to_end(tmp_path, monkeypatch)
    from plume import bundle, predict
    monkeypatch.setattr(bundle, "git_commit", lambda: "test")
    f = bundle.pack("asia", "r3_sh_s0", out=tmp_path / "bundle")
    meta, d, w = predict.read(f)
    assert meta["inputs"] == ["cal", "fwx", "cams", "site", "events"] and {"XE", "FUT", "FX", "SITE"} <= set(d)
    q = predict.forecast(meta, d, w, 1, 100)
    assert q.shape == (24, 3) and np.isfinite(q).all()
