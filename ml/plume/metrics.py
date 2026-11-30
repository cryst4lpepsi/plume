"""Scoring shared by every model so comparisons are like for like."""
import numpy as np
from .config import HORIZON


def score(pred, y, mask):
    """pred, y: [O, N, 24] ug/m3; mask: bool. Returns per-horizon MAE, RMSE and count."""
    out = {}
    err = np.where(mask, pred - y, 0.0).astype(np.float64)
    n = mask.sum((0, 1))
    mae = np.abs(err).sum((0, 1)) / n
    rmse = np.sqrt((err ** 2).sum((0, 1)) / n)
    return {"mae": mae.tolist(), "rmse": rmse.tolist(), "n": n.tolist()}


def add_skill(table, ref="persistence"):
    """skill = 1 - MAE / MAE_persistence, per horizon."""
    base = np.array(table[ref]["mae"])
    for m in table.values():
        m["skill"] = (1 - np.array(m["mae"]) / base).tolist()
    return table


def coverage(p10, p90, y, mask):
    inside = (y >= p10) & (y <= p90) & mask
    return (inside.sum((0, 1)) / mask.sum((0, 1))).tolist()


THRESHOLDS = (25.0, 50.0, 75.0)   # ug/m3, edges of the app's colour bands: polluted, very polluted, severe
SPIKE_Q = 0.9                      # spike hours: the top 10% of measured hours in the scored set


def exceedance(pred, y, mask, thresholds=THRESHOLDS):
    """How well a forecast warns of polluted hours. For each threshold, over every scored (origin, station,
    hour): events (measured above), hits (forecast above too), misses, false alarms (forecast above, measured
    not), probability of detection, false alarm ratio, and critical success index hits / (hits+misses+false)."""
    out = {}
    for t in thresholds:
        obs, fc = (y > t) & mask, (pred > t) & mask
        hits, misses, false = int((obs & fc).sum()), int((obs & ~fc).sum()), int((~obs & fc & mask).sum())
        out[f"{t:g}"] = dict(events=hits + misses, hits=hits, misses=misses, false_alarms=false,
                             pod=round(hits / (hits + misses), 4) if hits + misses else None,
                             far=round(false / (hits + false), 4) if hits + false else None,
                             csi=round(hits / (hits + misses + false), 4) if hits + misses + false else None)
    return out


def spike_mae(pred, y, mask, q=SPIKE_Q):
    """MAE over the hours whose measured value is in the top (1 - q) of the scored set, and that cut-off."""
    v = y[mask]
    if v.size == 0:
        return None
    cut = float(np.quantile(v, q))
    m = mask & (y >= cut)
    return dict(threshold=round(cut, 2), hours=int(m.sum()), mae=round(float(np.abs(pred - y)[m].mean()), 4))
