"""Per-station bias correction: what it learns, how far it shifts, and when it is published."""
import json
import numpy as np
from plume import bias


def test_a_station_forecast_too_low_learns_to_shift_up():
    state, ids = {}, [7, 8]
    y = np.full((2, 24), 20.0); p50 = np.full((2, 24), 20.0); p50[0] = 10.0        # station 7: forecast half the truth
    obs = np.ones((2, 24), bool)
    for _ in range(40):
        bias.update(state, "europe", ids, p50, y, obs)
    q = np.stack([p50 * 0.8, p50, p50 * 1.2], -1)
    c = bias.correct(state, "europe", ids, q)
    assert 17 < c[0, 0, 1] < 20                                # moved up toward 20; shrunk (40 of 48), so not all the way
    assert np.allclose(c[1], q[1], atol=1e-6)                  # an unbiased station is left alone
    assert np.all(np.diff(c[0, 0]) > 0)                        # quantiles keep their order
    json.dumps(state)                                          # the state is plain JSON


def test_shift_is_capped_and_shrunk_for_few_scores():
    state = {"asia": {"ids": [1], "b": [[5.0, 5.0, 5.0, 5.0]], "n": [1]}}
    q = np.full((1, 24, 3), 10.0)
    c = bias.correct(state, "asia", [1], q)
    expected = bias.unz(bias.z(10.0) + bias.CAP * 1 / (1 + bias.SHRINK))
    assert np.allclose(c, expected)


def test_unseen_hours_and_new_stations_change_nothing():
    state = {}
    bias.update(state, "asia", [3], np.full((1, 24), 10.0), np.full((1, 24), 50.0), np.zeros((1, 24), bool))
    assert state["asia"]["n"] == [0] and state["asia"]["b"] == [[0.0] * 4]
    q = np.full((1, 24, 3), 10.0)
    assert np.allclose(bias.correct(state, "asia", [99], q), q)


def entry(final, mae, corr):
    r = {"n": [100] * 24, "mae": [mae] * 24, "corrected": [corr] * 24}
    return {"final": final, "regions": {"europe": r, "asia": dict(r)}}


def test_published_only_after_enough_finals_with_a_clear_gain():
    good = {f"i{k}": entry(True, 5.0, 4.8) for k in range(bias.MIN_FINALS)}
    assert bias.decide(good)["published"]
    assert not bias.decide(dict(list(good.items())[:-1]))["published"]        # one final short
    small = {f"i{k}": entry(True, 5.0, 4.95) for k in range(bias.MIN_FINALS)}
    assert not bias.decide(small)["published"]                                 # 1% better: not enough
    prov = {f"i{k}": entry(False, 5.0, 4.0) for k in range(bias.MIN_FINALS)}
    assert not bias.decide(prov)["published"]                                  # provisional scores do not count


def test_one_score_already_gives_the_full_mean_before_the_shrink():
    state = {}
    y = np.full((1, 24), 20.0); p50 = np.full((1, 24), 10.0)
    bias.update(state, "asia", [1], p50, y, np.ones((1, 24), bool))
    assert np.allclose(state["asia"]["b"][0], bias.z(20.0) - bias.z(10.0), atol=1e-3)   # not ALPHA times it
    c = bias.correct(state, "asia", [1], np.stack([p50, p50, p50], -1))
    assert 10.5 < c[0, 0, 1] < 12                                                         # but shrunk by 1 / (1 + 8)


def test_the_test_counts_only_scores_from_its_start():
    old = {f"2026-12-0{k}T00:00Z": entry(True, 5.0, 4.8) for k in range(1, 9)}
    new = {f"2026-12-2{k}T00:00Z": entry(True, 5.0, 4.8) for k in range(0, 9)}
    v = bias.decide({**old, **new}, since="2026-12-20")
    assert v["finals"] == 9
