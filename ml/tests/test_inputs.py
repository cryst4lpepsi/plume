"""Third-run input groups: the forecast swap at validation and test time, the model's dimensions, and the
events calendar."""
import numpy as np
import pytest

torch = pytest.importorskip("torch")
from plume.config import L_IN, HORIZON
from plume.data import build_graph
from plume.model import PlumeNet
from plume.train import Region, build_model, dims, FC_SWITCH
from plume_data.events import events


def synthetic(n=4, T=200, seed=0):
    rng = np.random.default_rng(seed)
    lat, lon = 50 + rng.random(n), 10 + rng.random(n)
    src, dst, dist, bear, _ = build_graph(lat, lon, 300.0)
    pm = rng.gamma(2, 5, (T, n)).astype(np.float32)
    X = rng.normal(size=(T, n, 14)).astype(np.float32)
    FUT = np.zeros((T, n, 11), np.float32); FUT[..., 4:9] = 1.0        # the weather that happened: all ones
    FX = np.zeros((T, n, 2, 5), np.float16); FX[:, :, 0] = 2.0; FX[:, :, 1] = 3.0   # one day ahead: 2, two days: 3
    return dict(X=X, pm=pm, observed=np.ones((T, n), bool), anchor=np.zeros((T, n), np.float32),
                age=np.zeros((T, n), np.float32), wind=np.zeros((T, n, 6), np.float32), lat=lat, lon=lon,
                src=src, dst=dst, dist=dist, bear=bear, XE=rng.normal(size=(T, n, 4)).astype(np.float32),
                FUT=FUT, FX=FX, SITE=rng.random((n, 4)).astype(np.float32))


def test_forecast_weather_replaces_the_actual_weather_by_lead():
    R = Region("europe", d=synthetic(), inputs=("cal", "fwx"))
    t = torch.as_tensor([L_IN, L_IN + 10])
    f = R.ahead(t, forecast=True)
    wx = f[..., 4:9]
    assert torch.all(wx[:, :, :FC_SWITCH] == 2) and torch.all(wx[:, :, FC_SWITCH:] == 3)
    assert torch.all(R.ahead(t, forecast=False)[..., 4:9] == 1)            # training sees what happened


def test_gaps_in_the_forecast_stop_the_run():
    d = synthetic(); d["FX"][L_IN + 5] = np.nan
    R = Region("europe", d=d, inputs=("fwx",))
    with pytest.raises(RuntimeError):
        R.ahead(torch.as_tensor([L_IN]), forecast=True)


def test_all_groups_train_one_step():
    inputs = ("cal", "fwx", "cams", "site", "events")
    d = synthetic()
    R = Region("europe", d=d, inputs=inputs)
    f, s, u = dims(inputs)
    assert R.X.shape[-1] == f and R.static.shape[-1] == s and R.ahead(torch.as_tensor([L_IN]), False).shape[-1] == u
    model = build_model(16, 1, "wind", inputs)
    t = torch.as_tensor([L_IN, L_IN + 1])
    x, anchor, has, age, wind, y, m = R.batch(t)
    q, _ = model(x, R.static, anchor, has, age, R.g, wind, R.ahead(t, forecast=False))
    assert q.shape == (2, 4, HORIZON, 3)
    q.sum().backward()


def test_second_run_model_is_unchanged():
    keys = set(PlumeNet(64, 2, "wind").state_dict())
    assert keys == set(build_model(64, 2, "wind", ()).state_dict())
    assert not any(k.startswith("fut.") for k in keys)


def test_fireworks_night_in_local_hours():
    st = [dict(iso="GB", tz="Europe/London"), dict(iso="IN", tz="Asia/Kolkata")]
    t0 = np.datetime64("2025-11-05T00", "h")
    e = events(st, t0, 48)
    fire_gb = np.where(e[:, 0, 1] > 0)[0]
    assert fire_gb.min() == 17 and fire_gb.max() == 28                    # 17:00 on the 5th to 04:00 on the 6th (UTC = London in November)
    assert e[:, 1, 1].sum() == 0                                           # not a fireworks night in India
    hol = events([dict(iso="DE", tz="Europe/Berlin")], np.datetime64("2025-12-24T23", "h"), 26)
    assert hol[0, 0, 0] == 1 and hol[-1, 0, 0] == 1                        # 25 December, local date


def test_lightgbm_sees_the_same_hours_ahead():
    from plume.baselines import ahead_features
    d = synthetic()
    t = np.array([L_IN, L_IN + 3])
    near = ahead_features(d, t, 5, ("cal", "fwx"), forecast=True)
    far = ahead_features(d, t, 20, ("cal", "fwx"), forecast=True)
    assert near.shape == (2 * 4, 9) and np.all(near[:, 4:9] == 2) and np.all(far[:, 4:9] == 3)
    assert np.all(ahead_features(d, t, 20, ("cal", "fwx"), forecast=False)[:, 4:9] == 1)
    assert ahead_features(d, t, 5, (), forecast=True) is None


def test_forecast_arrays_split_in_halves_are_joined(tmp_path, monkeypatch):
    from plume import data as D
    monkeypatch.setattr(D, "FCWX", tmp_path)
    a = np.arange(12, dtype=np.float16).reshape(4, 3)
    np.save(tmp_path / "d1_x.part0.npy", a[:2]); np.save(tmp_path / "d1_x.part1.npy", a[2:])
    np.save(tmp_path / "d2_x.npy", a)
    assert np.array_equal(D.fc_array("d1_x"), a) and np.array_equal(D.fc_array("d2_x"), a)
