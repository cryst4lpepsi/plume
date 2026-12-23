"""Per-station bias correction for the live forecasts (DECISIONS.md, "Bias correction").

Some stations are forecast consistently too high or too low: a sensor that reads high, a street the model
cannot see. Each final live score updates, for every station, a running average of how far the median
forecast missed (in the model's log scale), separately for 1-6, 7-12, 13-18 and 19-24 hours ahead. A new
forecast is then shifted by that average, shrunk for stations with few scores and capped, and all three
quantiles move together.

The corrected forecast is issued and scored alongside the uncorrected one. It replaces the published forecast
only once the rule in decide() says so; until then it is a test.

State, in live/bias.json: {region: {"ids": [...], "b": [[4 buckets] per station], "w": [[4 buckets]], "n": [...]},
"since": issue}. b is a decaying weighted mean, kept exact from the first score (w is its weight), so a new
station's bias is not dragged toward zero by the decay; the shrink n / (n + SHRINK) is what holds back a station
with few scores. A test counts only final scores issued from "since" on."""
import json
import numpy as np
from .config import HORIZON, MU

BUCKET = np.arange(HORIZON) // 6           # hours ahead 1-6, 7-12, 13-18, 19-24
HALF_LIFE = 28                              # issues: a week of 6-hourly forecasts weighs half
ALPHA = 1 - 0.5 ** (1 / HALF_LIFE)
SHRINK = 8                                  # a station with n scores gets n / (n + SHRINK) of its bias
CAP = 0.7                                   # largest shift, log scale (a factor of about 2)
MIN_FINALS, MIN_GAIN = 56, 0.02            # the switch-over rule: two weeks of finals, 2% lower MAE in each region


def z(v):
    return np.log1p(np.maximum(v, 0)) - MU


def unz(v):
    return np.expm1(v + MU)


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def _region(state, region, ids):
    """The region's state aligned to `ids`; a station new to the list starts with no bias."""
    r = state.get(region, {"ids": [], "b": [], "w": [], "n": []})
    pos = {i: j for j, i in enumerate(r["ids"])}
    b = np.array([r["b"][pos[i]] if i in pos else [0.0] * 4 for i in ids], np.float64)
    w = np.array([r["w"][pos[i]] if i in pos and "w" in r else [0.0] * 4 for i in ids], np.float64)
    n = np.array([r["n"][pos[i]] if i in pos else 0 for i in ids], np.float64)
    return b, w, n


def update(state, region, ids, p50, y, observed):
    """Learn from one final score: p50, y, observed [N, 24] for the stations `ids`."""
    b, w, n = _region(state, region, ids)
    res = np.where(observed, z(y) - z(p50), np.nan)
    seen = np.zeros(len(ids), bool)
    for k in range(4):
        cols = BUCKET == k
        cnt = np.isfinite(res[:, cols]).sum(1)
        mean = np.where(cnt > 0, np.nansum(res[:, cols], 1) / np.maximum(cnt, 1), 0.0)
        w_new = (1 - ALPHA) * w[:, k] + ALPHA
        b[:, k] = np.where(cnt > 0, ((1 - ALPHA) * w[:, k] * b[:, k] + ALPHA * mean) / w_new, b[:, k])
        w[:, k] = np.where(cnt > 0, w_new, w[:, k])
        seen |= cnt > 0
    n = n + seen
    state[region] = {"ids": list(ids), "b": np.round(b, 4).tolist(), "w": np.round(w, 6).tolist(), "n": n.astype(int).tolist()}
    return state


def correct(state, region, ids, q):
    """q [N, 24, 3] ug/m3 -> the same forecast shifted by each station's learned bias."""
    b, _, n = _region(state, region, ids)
    shift = np.clip(b, -CAP, CAP) * (n / (n + SHRINK))[:, None]          # [N, 4]
    return unz(z(q) + shift[:, BUCKET][..., None])


def decide(scores, since=""):
    """Whether the corrected forecast is published: at least MIN_FINALS final scores issued from `since` on carry
    both, and over them the corrected MAE is at least MIN_GAIN lower than the uncorrected in Europe and in Asia."""
    pooled = {}
    finals = [e for k, e in scores.items() if k >= since and e.get("final")
              and all("corrected" in e["regions"].get(r, {}) for r in ("europe", "asia"))]
    for r in ("europe", "asia"):
        m = c = w = 0.0
        for e in finals:
            s = e["regions"][r]
            for h, k in enumerate(s["n"]):
                if k and s["mae"][h] is not None and s["corrected"][h] is not None:
                    m += s["mae"][h] * k; c += s["corrected"][h] * k; w += k
        pooled[r] = dict(plume=round(m / w, 3) if w else None, corrected=round(c / w, 3) if w else None)
    on = len(finals) >= MIN_FINALS and all(v["corrected"] is not None and v["corrected"] <= v["plume"] * (1 - MIN_GAIN) for v in pooled.values())
    return dict(published=bool(on), finals=len(finals), needed=MIN_FINALS, min_gain=MIN_GAIN, pooled=pooled)
