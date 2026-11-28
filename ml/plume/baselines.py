"""Baselines: persistence, seasonal naive, CAMS (via Open-Meteo open data), LightGBM per horizon.

python -m plume.baselines [--inputs cal,fwx,...]  ->  results/baselines.json, data/preds/{region}_{split}_{name}.npy

--inputs gives LightGBM the same optional input groups as the graph model it is compared with (plume.train).
The hours ahead enter per horizon: the model for horizon h sees what is known about hour t+h, with the
forecast weather swapped in for validation and test exactly as for the graph model."""
import argparse, json, sys, time
from pathlib import Path
import numpy as np
import lightgbm as lgb
from .config import *
from .data import load, eval_mask, targets, git_commit
from .metrics import score, add_skill

PRED = Path("data/preds"); PRED.mkdir(parents=True, exist_ok=True)
# LightGBM saves each finished piece here (inside data/preds, so it is checkpointed with the rest): a run cut
# off by a time limit resumes from the last finished horizon instead of starting over
CACHE = PRED / "lgb_cache"
LAGS = (0, 1, 2, 3, 5, 8, 11, 17, 23, 35, 47)


def persistence(d, t):
    return np.repeat(from_z(d["anchor"][t])[:, :, None], HORIZON, 2)


def seasonal_naive(d, t):
    """Same hour yesterday: value at t+h-24. Falls back to persistence where that hour is missing."""
    idx = t[:, None] + np.arange(1, HORIZON + 1)[None, :] - 24
    sn = d["pm"][idx].transpose(0, 2, 1)
    return np.where(np.isnan(sn), persistence(d, t), sn)


def cams(d, t):
    idx = t[:, None] + np.arange(1, HORIZON + 1)[None, :]
    return d["cams"][idx].transpose(0, 2, 1)


def ahead_features(d, t, h, inputs, forecast):
    """[O*N, F] what is known about hour t+h (calendar, weather, events), or None without such inputs."""
    from .train import FC_SWITCH
    cols = [c for g, cs in (("cal", range(0, 4)), ("fwx", range(4, 9)), ("events", range(9, 11))) if g in inputs for c in cs]
    if not cols:
        return None
    f = d["FUT"][t + h][..., cols].copy()
    if forecast and "fwx" in inputs:
        at = 4 if "cal" in inputs else 0
        f[..., at:at + 5] = d["FX"][t + h][:, :, 0 if h <= FC_SWITCH else 1].astype(np.float32)
        assert not np.isnan(f).any(), "forecast weather has gaps at these origins"
    return f.reshape(len(t) * f.shape[1], -1).astype(np.float32)


def with_ahead(X, d, t, h, inputs, forecast):
    a = ahead_features(d, t, h, inputs, forecast)
    return X if a is None else np.hstack([X, a])


def lgb_features(d, t, inputs=()):
    """Tabular features for (origin, station): the same inputs the graph model sees, flattened, no neighbours."""
    X, n = d["X"], d["X"].shape[1]
    zv = np.where(X[..., 1] > 0, X[..., 0], np.nan)                       # [T, N] z with NaN
    cols = [zv[t - k] for k in LAGS]
    for w in (6, 24, 48):
        win = np.stack([zv[t - k] for k in range(w)], 0)
        with np.errstate(all="ignore"):
            cols += [np.nanmean(win, 0), np.nanmin(win, 0), np.nanmax(win, 0), np.nanstd(win, 0)]
    cols += [d["anchor"][t], d["age"][t]]
    cols += [X[t][..., k] for k in range(2, X.shape[-1])]                 # weather now, calendar, fires
    cols += [d["wind"][t][..., k] for k in range(2, 6)]                   # 6 h and 24 h mean wind
    cols += [np.broadcast_to(d["lat"][None, :], (len(t), n)), np.broadcast_to(d["lon"][None, :], (len(t), n))]
    if "cams" in inputs:
        cols += [d["XE"][t][..., 0], d["XE"][t][..., 1]]
    if "events" in inputs:
        cols += [d["XE"][t][..., 2], d["XE"][t][..., 3]]
    if "site" in inputs:
        cols += [np.broadcast_to(d["SITE"][None, :, k], (len(t), n)) for k in range(d["SITE"].shape[1])]
    return np.stack(cols, -1).reshape(len(t) * n, -1).astype(np.float32)


# LightGBM settings tried on validation (horizons 1, 6 and 24 h); the first is the original setting
LGB_GRID = (dict(n_estimators=200, learning_rate=0.12, num_leaves=63, min_child_samples=100),
            dict(n_estimators=500, learning_rate=0.06, num_leaves=127, min_child_samples=100),
            dict(n_estimators=500, learning_rate=0.06, num_leaves=255, min_child_samples=200))
TUNE_H = (1, 6, 24)


def lgb_model(params, seed=0):
    # two threads: the queue runs four jobs on four cores, and LightGBM is the longest of them
    return lgb.LGBMRegressor(objective="l1", subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                             n_jobs=2, random_state=seed, verbose=-1, **params)


def lgb_split(d, pre="", inputs=()):
    """(features, anchor, origins) for the training and validation origins of a scheme, every 6th origin."""
    return [(lgb_features(d, t, inputs), d["anchor"][t].ravel(), t) for t in (origins(pre + "train")[::6], origins(pre + "val")[::6])]


def lgb_fit(d, split, h, params, seed=0, inputs=()):
    """One horizon: predicts the change from the anchor in z space. Returns the model and the validation set.
    Training sees the weather that happened; validation the forecast (with fwx)."""
    def xy(X, a, t, forecast):
        ok = d["observed"][t + h].ravel() & ~np.isnan(a)
        return with_ahead(X, d, t, h, inputs, forecast)[ok], (to_z(d["pm"][t + h]).ravel() - a)[ok]
    (xa, ya), (xb, yb) = xy(*split[0], False), xy(*split[1], True)
    m = lgb_model(params, seed).fit(xa, ya, eval_set=[(xb, yb)], callbacks=[lgb.early_stopping(25, verbose=False)])
    return m, xb, yb


def lgb_tune(region, d, split, inputs=()):
    """Validation MAE (z space, mean over TUNE_H) of each grid entry; returns (best, scores)."""
    f = CACHE / f"{region}_tune.json"
    if f.exists():
        best, scores = json.loads(f.read_text())
        return best, scores
    scores = []
    for params in LGB_GRID:
        err = []
        for h in TUNE_H:
            m, xb, yb = lgb_fit(d, split, h, params, inputs=inputs)
            err.append(float(np.abs(m.predict(xb) - yb).mean()))
        scores.append(float(np.mean(err)))
        print(region, "lgb tune", params, round(scores[-1], 4), flush=True)
    best = LGB_GRID[int(np.argmin(scores))]
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps([best, scores]))
    return best, scores


def lgb_fit_predict(region, d, params, pre="", split=None, seed=0, inputs=()):
    split = split or lgb_split(d, pre, inputs)
    ev = {s: origins(s) for s in (pre + "val", pre + "test")}
    Xev = {s: lgb_features(d, t, inputs) for s, t in ev.items()}
    out = {s: np.zeros((len(t), d["X"].shape[1], HORIZON), np.float32) for s, t in ev.items()}
    CACHE.mkdir(parents=True, exist_ok=True)
    for h in range(1, HORIZON + 1):
        f = CACHE / f"{region}_{pre or 'm'}_h{h:02d}.npz"
        if not f.exists():
            m, _, _ = lgb_fit(d, split, h, params, seed, inputs)
            tmp = f.with_name(f.name + ".part")
            with open(tmp, "wb") as fh:
                np.savez(fh, **{s: from_z(d["anchor"][t] + m.predict(with_ahead(Xev[s], d, t, h, inputs, True)).reshape(len(t), -1)).astype(np.float32)
                                for s, t in ev.items()})
            tmp.replace(f)
            print(region, pre + "lgb h", h, "trees", m.best_iteration_, flush=True)
        z = np.load(f)
        for s in ev:
            out[s][:, :, h - 1] = z[s]
    return out


def main():
    global CACHE
    ap = argparse.ArgumentParser(); ap.add_argument("--inputs", default="")
    inputs = tuple(g for g in ap.parse_args().inputs.split(",") if g)
    if inputs:     # a separate cache, so a run with other inputs never resumes from these pieces
        CACHE = PRED / ("lgb_cache_" + "_".join(sorted(inputs)))
    res = {"script": "ml/plume/baselines.py", "commit": git_commit(), "units": "ug/m3",
           "horizons_h": list(range(1, HORIZON + 1)), "lightgbm_inputs": list(inputs)}
    for region in REGIONS:
        d = load(region)
        main_split = lgb_split(d, inputs=inputs)
        params, tune = lgb_tune(region, d, main_split, inputs)
        lg = {**lgb_fit_predict(region, d, params, split=main_split, inputs=inputs), **lgb_fit_predict(region, d, params, "w", inputs=inputs)}
        res[region] = {"lightgbm_params": params, "lightgbm_tuning": [dict(p, val_mae_z=s) for p, s in zip(LGB_GRID, tune)]}
        for split in ("val", "test", "wval", "wtest"):
            t = origins(split)
            y, mask = targets(d, t), eval_mask(d, t)
            preds = {"persistence": persistence(d, t), "seasonal_naive": seasonal_naive(d, t),
                     "cams": cams(d, t), "lightgbm": lg[split]}
            np.save(PRED / f"{region}_{split}_lightgbm.npy", lg[split].astype(np.float16))
            res[region][split] = add_skill({k: score(np.nan_to_num(p), np.nan_to_num(y), mask) for k, p in preds.items()})
            print(region, split, {k: [round(v["mae"][h - 1], 2) for h in REPORT_H] for k, v in res[region][split].items()}, flush=True)
    Path("results/baselines.json").write_text(json.dumps(res))
    if inputs:       # the third run's queue waits for this
        Path("data/runs").mkdir(parents=True, exist_ok=True); Path("data/runs/baselines_r3.done").write_text(",".join(inputs))

if __name__ == "__main__":
    main()
