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
