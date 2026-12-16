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
    assert c[0, 0, 1] > 13 and c[0, 0, 1] < 20                 # moved up toward 20, shrunk and decayed so not all the way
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
