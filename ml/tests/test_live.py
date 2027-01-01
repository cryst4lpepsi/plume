"""Live forecasts: inputs must match what training built, and the scoring must count only fair hours."""
import numpy as np
import pytest

torch = pytest.importorskip("torch")
from plume.config import NH, L_IN
from plume.data import local_calendar
from plume.live import calendar, score, r1, inputs
from plume.live_sources import eea_key


def test_calendar_matches_training():
    tzs = ["Europe/Berlin", "Asia/Kolkata", "Asia/Tokyo"]
    full = local_calendar(tzs)                     # training: every hour from 2024-11-01
    t = np.datetime64("2025-03-29T20", "h")        # spans the March clock change in Berlin
    i = int((t - np.datetime64("2024-11-01T00", "h")).astype(int))
    assert np.allclose(calendar(tzs, t, 30), full[i:i + 30], atol=1e-6)


def test_score_uses_only_observed_hours_with_a_recent_reading():
    p = np.zeros((3, 24, 3)); p[..., 0], p[..., 1], p[..., 2] = 5, 10, 15
    y = np.full((3, 24), 12.0)
    obs = np.ones((3, 24), bool); obs[0, 0] = False
    anchor = np.array([8.0, 8.0, np.nan])          # station 2 had no reading in the 48 h before issue
    s = score(p, anchor, y, obs)
    assert s["n"][0] == 1 and s["n"][1] == 2
    assert s["mae"][1] == 2.0 and s["persistence"][1] == 4.0
    assert s["coverage"] == 1.0


def test_score_with_nothing_to_score():
    s = score(np.zeros((1, 24, 3)), np.array([np.nan]), np.zeros((1, 24)), np.ones((1, 24), bool))
    assert s["n"] == [0] * 24 and s["mae"][0] is None and s["coverage"] is None


def test_rounding_keeps_missing_values_as_null():
    assert r1([1.234, np.nan]) == [1.2, None]


def test_eea_keys_ignore_punctuation():
    assert eea_key("LU/SPO-LU0102A_06001_102") == eea_key("SPO.LU0102A-06001-102") == "SPOLU0102A06001102"


def test_inputs_anchor_and_age():
    n, hours = 2, 60
    t0 = np.datetime64("2026-11-25T00", "h")
    raw = np.full((hours, n), np.nan, np.float32)
    raw[:, 0] = 20 + np.arange(hours) % 5          # station 0 reports every hour
    raw[10, 1] = 30                                # station 1 reported once, 49 h before the last row
    meta = {"stations": [dict(lat=50, lon=10, tz="Europe/Berlin"), dict(lat=51, lon=11, tz="Europe/Berlin")]}
    wx = {k: np.full((hours, n), 1.0, np.float32) for k in ("u", "v", "t2", "td", "pr", "blh")}
    fires = (np.array([], "datetime64[h]"), np.array([], np.float32), np.array([], np.float32), np.array([], np.float32))
    D = inputs(meta, raw, t0, hours, wx, fires)
    assert D["X"].shape == (hours, n, 14) and not np.isnan(D["X"]).any()
    assert np.isfinite(D["anchor"][-1, 0]) and D["age"][-1, 0] == 0
    assert np.isnan(D["anchor"][-1, 1]) and D["age"][-1, 1] == L_IN    # too old to count


def test_issue_is_the_latest_six_hourly_hour_three_hours_back():
    from plume.live import latest_issue
    assert str(latest_issue("2026-11-29T02")) == "2026-11-28T18"
    assert str(latest_issue("2026-11-29T03")) == "2026-11-29T00"
    assert str(latest_issue("2026-11-29T09")) == "2026-11-29T06"


def test_forecast_files_from_before_the_six_hourly_change_are_found(tmp_path):
    from plume.live import forecast_file
    (tmp_path / "forecasts").mkdir()
    (tmp_path / "forecasts" / "2026-11-28.json").write_text("{}")
    (tmp_path / "forecasts" / "2026-11-29T06.json").write_text("{}")
    h = lambda s: np.datetime64(s, "h")
    assert forecast_file(tmp_path, h("2026-11-28T00")).name == "2026-11-28.json"
    assert forecast_file(tmp_path, h("2026-11-29T06")).name == "2026-11-29T06.json"
    assert not forecast_file(tmp_path, h("2026-11-28T06")).exists()


def test_cams_is_scored_on_the_same_hours():
    p = np.zeros((2, 24, 3)); p[..., 0], p[..., 1], p[..., 2] = 5, 10, 15
    y = np.full((2, 24), 12.0)
    cams = np.full((2, 24), 20.0); cams[1, 0] = np.nan                 # a gap in CAMS drops that hour for every model
    s = score(p, np.array([8.0, 8.0]), y, np.ones((2, 24), bool), cams)
    assert s["n"][0] == 1 and s["n"][1] == 2
    assert s["mae"][1] == 2.0 and s["persistence"][1] == 4.0 and s["cams"][1] == 8.0
    assert "cams" not in score(p, np.array([8.0, 8.0]), y, np.ones((2, 24), bool))


def test_live_scores_count_warnings_of_polluted_hours():
    p = np.zeros((1, 24, 3)); p[..., 1] = 60.0                         # Plume says above 50 all day
    y = np.full((1, 24), 40.0); y[0, :6] = 80.0                        # it was above 50 for six hours
    s = score(p, np.array([30.0]), y, np.ones((1, 24), bool), np.full((1, 24), 55.0))
    assert s["exceed"]["50"]["plume"] == [6, 0, 18]                  # every event caught, 18 false alarms
    assert s["exceed"]["50"]["persistence"] == [0, 6, 0]             # persistence held 30: missed them all
    assert s["exceed"]["75"]["cams"] == [0, 6, 0]


# ---- the third run's inputs: built live exactly as training built them ------------------------------

def _training_optional_inputs(monkeypatch, tmp_path, cams, lat, lon):
    """plume.data.optional_inputs on synthetic stations, with no events, site file or forecast archive."""
    import plume.data as pdata
    monkeypatch.setattr(pdata.ev, "events", lambda st, t0, nh: np.zeros((nh, len(st), 2), np.float32))
    monkeypatch.setattr(pdata, "SITE", tmp_path / "none.json")
    n = len(lat)
    st = [dict(id=i) for i in range(n)]
    z = np.zeros((NH, n), np.float32)
    return pdata.optional_inputs(st, cams, np.zeros((NH, n, 4), np.float32), z, z, z, z, z, np.asarray(lat), np.asarray(lon))


def test_live_cams_inputs_match_training(monkeypatch, tmp_path):
    from plume.live import cams_inputs, CAMS_BACK, BACK
    import plume.data as pdata
    monkeypatch.setattr(pdata, "forecast_weather", lambda lat, lon: None)
    rng = np.random.default_rng(0)
    cams = rng.gamma(2.0, 10.0, (NH, 3)).astype(np.float32)
    cams[rng.random(cams.shape) < 0.01] = np.nan                       # gaps take the median in both
    XE = _training_optional_inputs(monkeypatch, tmp_path, cams, [50.0, 51.0, 28.6], [10.0, 11.0, 77.2])["XE"]
    hours, t = BACK + 1, 9000                                           # the window ends at the issue row t
    live = cams_inputs(cams[t + 1 - hours - CAMS_BACK:t + 1], hours, float(np.nanmedian(cams)))
    assert live.shape == (hours, 3, 4)
    assert np.allclose(live[..., :2], XE[t + 1 - hours:t + 1, :, :2], atol=1e-5)


def test_live_weather_ahead_matches_training(monkeypatch, tmp_path):
    """The archived forecasts as the test set read them (plume.data.forecast_weather) against the live path
    (live_sources.weather_ahead -> live.fwx_inputs), both fed from the same synthetic archive."""
    import json
    import plume.data as pdata
    import plume_data.fcwx as fcwx
    from plume.config import T0, HORIZON
    from plume.live import fwx_inputs
    from plume.live_sources import weather_ahead
    lat, lon = np.array([50.10, 50.12, 28.61]), np.array([10.20, 10.22, 77.21])     # the first two share a cell
    cells = np.unique(np.round(np.stack([lat, lon], 1) / 0.25) * 0.25, axis=0)
    rng = np.random.default_rng(1)
    arr = {}
    for lead in (1, 2):
        t2 = rng.uniform(-5, 30, (len(cells), NH))
        a = dict(wind_speed_10m=rng.uniform(0, 12, t2.shape), wind_direction_10m=rng.uniform(0, 360, t2.shape),
                 temperature_2m=t2, dew_point_2m=t2 - rng.uniform(0, 10, t2.shape), precipitation=np.round(rng.exponential(0.3, t2.shape), 1))   # 0.1 mm, as archived
        for v, x in a.items():
            arr[lead, v] = x.astype(np.float16)
            np.save(tmp_path / f"d{lead}_{v}.npy", arr[lead, v])
    (tmp_path / "cells.json").write_text(json.dumps(cells.tolist()))
    monkeypatch.setattr(pdata, "FCWX", tmp_path)
    FX = pdata.forecast_weather(lat, lon)                               # [NH, N, 2, 5], what validation and test read

    def fake_fetch(la, lo, start, end):                                 # the previous-runs API, served from the archive
        idx = [int(np.where((cells[:, 0] == x) & (cells[:, 1] == y))[0][0]) for x, y in zip(la, lo)]
        h0 = int((np.datetime64(start, "h") - T0).astype(int))
        T = (np.datetime64(end) - np.datetime64(start)).astype(int) * 24 + 24
        names = [(k, v) for k in fcwx.LEADS for v in fcwx.VARS]
        return np.stack([[arr[k, v][i, h0:h0 + T].astype(np.float32) for k, v in names] for i in idx])
    monkeypatch.setattr(fcwx, "fetch", fake_fetch)
    for issue in ("2025-10-10T06", "2025-10-10T18"):                    # the hours ahead within one day, and across midnight
        t = int((np.datetime64(issue, "h") - T0).astype(int))
        ahead, n_req = weather_ahead(lat, lon, np.datetime64(issue, "h"))
        live, gaps = fwx_inputs(ahead, np.zeros((HORIZON, 3, 5), np.float32))
        assert n_req == 1 and gaps == 0 and live.shape == (HORIZON, 3, 2, 5)
        assert np.allclose(live, FX[t + 1:t + 1 + HORIZON].astype(np.float32), rtol=2e-3, atol=2e-3)


def test_fwx_gaps_are_filled_from_the_other_run_then_the_latest_forecast():
    from plume.live import fwx_inputs
    a = dict(wind_speed_10m=np.full((24, 2), 5.0), wind_direction_10m=np.full((24, 2), 90.0), temperature_2m=np.full((24, 2), 10.0),
             dew_point_2m=np.full((24, 2), 5.0), precipitation=np.zeros((24, 2)))
    b = {k: v.copy() for k, v in a.items()}
    a["temperature_2m"][:, 0] = np.nan                                  # a whole station missing from the one-day run
    for v in b.values():
        v[:, 1] = np.nan                                                # and from the two-day run
    c = {k: v.copy() for k, v in a.items()}
    fx, gaps = fwx_inputs({1: a, 2: b}, np.full((24, 2, 5), 7.0, np.float32))
    assert gaps > 0 and not np.isnan(fx).any()
    assert np.allclose(fx[:, 0, 0], fx[:, 0, 1]) and np.allclose(fx[:, 1, 1], fx[:, 1, 0])
    fx, _ = fwx_inputs({1: c, 2: {k: np.full((24, 2), np.nan) for k in a}}, np.full((24, 2, 5), 7.0, np.float32))
    assert (fx[:, 0, :, 2] == 7.0).all()                                # nothing at all: the latest forecast


def test_forecast_runs_second_and_third_run_models():
    """A v2 bundle (no optional inputs) and a v3 one (fwx, cams) both give finite quantiles from live inputs."""
    from plume.live import forecast, cams_inputs, CAMS_BACK, BACK
    from plume.train import build_model
    from plume.data import build_graph
    n, hours = 4, BACK + 1
    lat, lon = np.array([50.0, 50.5, 51.0, 49.5]), np.array([10.0, 10.5, 9.5, 11.0])
    src_, dst, dist, bear, _ = build_graph(lat, lon, 300.0)
    static = dict(lat=lat, lon=lon, src=src_, dst=dst, dist=dist, bear=bear)
    rng = np.random.default_rng(2)
    D = dict(X=rng.normal(0, 1, (hours, n, 14)).astype(np.float32), pm=np.full((hours, n), 10.0, np.float32),
             observed=np.ones((hours, n), bool), anchor=np.zeros((hours, n), np.float32), age=np.zeros((hours, n), np.float32),
             wind=rng.normal(0, 1, (hours, n, 6)).astype(np.float32))
    for inputs in ((), ("fwx", "cams")):
        torch.manual_seed(0)
        m = build_model(16, 1, "wind", inputs)
        meta = dict(region="europe", hidden=16, layers=1, mode="wind", inputs=list(inputs))
        w = {k: v.numpy() for k, v in m.state_dict().items()}
        d, fx = dict(D), None
        if inputs:
            d["XE"] = cams_inputs(rng.gamma(2, 10, (CAMS_BACK + hours, n)).astype(np.float32), hours, 20.0)
            fx = rng.normal(0, 1, (24, n, 2, 5)).astype(np.float32)
        q, att = forecast(meta, w, static, d, hours - 1, fx)
        assert q.shape == (n, 24, 3) and np.isfinite(q).all() and att.shape == (len(src_),)
