"""Live forecasts from the released models every 6 hours, and the scoring of earlier live forecasts.

python -m plume.live --bundles data/bundle --out live [--issue 2026-11-28T06]

Each run issues a forecast at 00, 06, 12 or 18 UTC (by default the latest such hour at least three hours
ago, so late readings have arrived) from the last 48 h of PM2.5, weather and fires, and scores the forecasts
issued 24 and 48 hours earlier against what has since been measured. The score of the forecast 48 hours back
is final; the one from 24 hours back is provisional, because some feeds deliver late. Persistence (the last
reading before the issue, held for 24 h) is scored on the same hours, and so is
CAMS: the newest CAMS run (Europe 0.1 degree, global 0.4 degree) that started before the issue and was
published by the time Plume's forecast is made, so CAMS is scored on a forecast it really had.

Writes into --out:
  forecasts/{issue}.json  the issued forecasts of the last three days (what the scores and the globe read)
  scores.json             one entry per scored issue: MAE of the P50 by horizon, persistence MAE, P10-P90 coverage
  latest.json             what the app shows: the newest forecast, recent readings and the recent scores
  bias.json               each station's learned bias (plume.bias); a corrected forecast is issued and scored
                          alongside, and published only once plume.bias.decide() says it has earned it
  globe/{region}/*        the live window in the replay's binary format (obs, wind, fc, att), so the Globe and
                          the Terminal can show it: 72 h measured and 24 h ahead, with every issue of the last
                          48 hours
Needs OPENAQ_API_KEY and FIRMS_MAP_KEY. ml/plume/live_stations.json says where each station's readings come from.

A bundle records the optional input groups its model was trained with (meta "inputs"; none for the second
run). Of those, live forecasts support the third run's two:
  fwx   the weather of each hour ahead, as ECMWF IFS forecast it one day before the valid hour for the first
        17 hours and two days before beyond that (the rule validation and test used; plume.train.FC_SWITCH)
  cams  CAMS PM2.5 over the 48 h window and its 7-day mean, from what was published by the issue time
Both are built with the same functions as in training (plume.data.scaled_forecast, plume.data.cams_channels).
Every issued forecast records the model that made it (the bundle's tag), and so does each score."""
import argparse, json, os, time
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from .config import L_IN, HORIZON, to_z, from_z
from .data import rolling_mean, cams_channels, scaled_forecast, scaled_weather
from .metrics import THRESHOLDS
from .predict import read
from .train import Region, build_model
from . import live_sources as src
from . import bias
from plume_data.prepare import clean, interp_short
from plume_data.firms import fire_load, RADII_KM, WINDOW as FIRE_WINDOW

REGIONS = ("europe", "asia")
CAMS_MODEL = {"europe": "cams_europe", "asia": "cams_global"}
BACK = 72                 # hours of readings fetched before the issue: 48 h of model input, and the two days being scored
KEEP_DAYS, SCORE_DAYS = 3, 2
STEP, LAG = 6, 3          # an issue every 6 hours, made 3 hours after its issue time
LIVE_INPUTS = ("fwx", "cams")   # optional input groups a live forecast can build
CAMS_BACK = 167           # hours of CAMS before the window, so its first row has a full 7-day mean


def latest_issue(now=None):
    """The newest issue hour (00, 06, 12, 18 UTC) at least LAG hours before now."""
    now = np.datetime64(now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H"), "h") - np.timedelta64(LAG, "h")
    return now - np.timedelta64(int(now.astype(int)) % STEP, "h")


def forecast_file(out, issue):
    """forecasts/{issue}.json; issues from before the 6-hourly change were named by date only."""
    f = out / "forecasts" / f"{issue}.json"
    old = out / "forecasts" / f"{str(issue.astype('datetime64[D]'))}.json"
    return f if f.exists() or int(issue.astype(int)) % 24 or not old.exists() else old
STATIONS = Path(__file__).with_name("live_stations.json")


def calendar(tzs, t0, hours):
    """sin/cos of local hour-of-day and day-of-week, [hours, N, 4] (as plume.data.local_calendar)."""
    utc = pd.date_range(pd.Timestamp(str(t0)).tz_localize("UTC"), periods=hours, freq="h")
    out, cache = np.zeros((hours, len(tzs), 4), np.float32), {}
    for j, tz in enumerate(tzs):
        if tz not in cache:
            loc = utc.tz_convert(tz)
            h, d = loc.hour.to_numpy() + loc.minute.to_numpy() / 60, loc.day_of_week.to_numpy()
            cache[tz] = np.stack([np.sin(2 * np.pi * h / 24), np.cos(2 * np.pi * h / 24),
                                  np.sin(2 * np.pi * d / 7), np.cos(2 * np.pi * d / 7)], 1)
        out[:, j] = cache[tz]
    return out


def readings(stations, sources, t0, hours, key):
    """Raw hourly PM2.5 [hours, N] for one region's stations, and the source of each column."""
    pm = np.full((hours, len(stations)), np.nan, np.float32)
    eea = [(j, sources[str(s["id"])]["eea"]) for j, s in enumerate(stations) if "eea" in sources.get(str(s["id"]), {})]
    oaq = [(j, sources[str(s["id"])]["openaq"]) for j, s in enumerate(stations) if "openaq" in sources.get(str(s["id"]), {})]
    if eea:
        try:
            pm[:, [j for j, _ in eea]] = src.eea_pm({stations[j]["iso"] for j, _ in eea}, [k for _, k in eea], t0, hours)
        except Exception as e:      # the feed is down: those stations are forecast from their neighbours today
            print(f"EEA feed failed, its stations have no readings this run: {e}", flush=True)
    if oaq:
        pm[:, [j for j, _ in oaq]] = src.openaq_pm([ids for _, ids in oaq], t0, hours, key)
    origin = ["eea" if "eea" in sources.get(str(s["id"]), {}) else "openaq" for s in stations]
    return pm, origin


def inputs(meta, raw, t0, hours, wx, fires):
    """The model's tensors for the window, built exactly as plume.data.build builds them in training."""
    st = meta["stations"]
    pm, filled = np.full_like(raw, np.nan), np.zeros(raw.shape, bool)
    for j in range(raw.shape[1]):
        x, _, _ = clean(raw[:, j].astype(np.float64))
        pm[:, j], filled[:, j] = interp_short(x)
    valid = ~np.isnan(pm)
    zpm = np.where(valid, to_z(np.nan_to_num(pm)), 0).astype(np.float32)
    lat, lon = np.array([s["lat"] for s in st]), np.array([s["lon"] for s in st])
    mag = lambda t: np.exp(17.625 * t / (243.04 + t))
    rh = np.clip(mag(wx["td"]) / mag(wx["t2"]), 0, 1)
    h, flat, flon, frp = fires
    rel = (h - t0).astype(np.int64)
    keep = (rel >= -FIRE_WINDOW) & (rel < hours)
    fire = np.log1p(fire_load(rel[keep], flat[keep], flon[keep], frp[keep], lat, lon, nh=hours)) / 5
    X = np.concatenate([zpm[..., None], valid[..., None].astype(np.float32),
                        (wx["u"] / 5)[..., None], (wx["v"] / 5)[..., None], ((wx["t2"] - 10) / 10)[..., None], rh[..., None],
                        np.log1p(np.maximum(wx["pr"], 0))[..., None], (np.log(np.maximum(wx["blh"], 1) + 10) - 6)[..., None],
                        calendar([s["tz"] for s in st], t0, hours), fire], -1).astype(np.float32)
    assert not np.isnan(X).any(), "weather has gaps"
    last = np.maximum.accumulate(np.where(valid, np.arange(hours)[:, None], -1), 0)
    age = np.arange(hours)[:, None] - last
    has = (last >= 0) & (age < L_IN)
    anchor = np.where(has, zpm[np.maximum(last, 0), np.arange(len(st))[None, :]], np.nan).astype(np.float32)
    age = np.where(has, age, L_IN).astype(np.float32)
    u, v = wx["u"], wx["v"]
    wind = np.stack([u, v, rolling_mean(u, 6), rolling_mean(v, 6), rolling_mean(u, 24), rolling_mean(v, 24)], -1).astype(np.float32)
    return dict(X=X, pm=pm, observed=valid & ~filled, anchor=anchor, age=age, wind=wind)


def cams_inputs(cams, hours, fill):
    """XE [hours, N, 4] for the window from CAMS PM2.5 [CAMS_BACK + hours, N] (ug/m3, the window and the
    hours before it), as plume.data.optional_inputs builds it; gaps take `fill`. The event channels, which
    no live model uses, are zero."""
    c = cams_channels(cams, fill)[-hours:]
    return np.concatenate([c, np.zeros(c.shape[:2] + (2,), np.float32)], -1)


def fwx_inputs(ahead, fallback):
    """FX [24, N, 2, 5]: the weather of the hours ahead as forecast one and two days before (ahead, from
    live_sources.weather_ahead), scaled as plume.data.forecast_weather scales it. A gap in the archive is
    filled from the neighbouring hours of the same run, then from the other run, then from `fallback`
    [24, N, 5] (the latest forecast, already scaled). Returns FX and the number of values filled."""
    FX = np.stack([scaled_forecast(ahead[lead]) for lead in (1, 2)], 2)
    gaps = int(np.isnan(FX).sum())
    if gaps:
        T, N = FX.shape[:2]
        FX = pd.DataFrame(FX.reshape(T, -1)).interpolate(limit_direction="both").to_numpy(np.float32, copy=True).reshape(FX.shape)
        FX[:, :, 0] = np.where(np.isnan(FX[:, :, 0]), FX[:, :, 1], FX[:, :, 0])
        FX[:, :, 1] = np.where(np.isnan(FX[:, :, 1]), FX[:, :, 0], FX[:, :, 1])
        FX = np.where(np.isnan(FX), fallback[:, :, None, :], FX)
    return FX.astype(np.float32), gaps


def forecast(meta, weights, static, d, t, fx=None):
    """[N, 24, 3] ug/m3 issued at row t (the last) of the window, and the learned edge weights [E] as 0-255
    (as plume.export). d also holds XE when the model reads CAMS; fx [24, N, 2, 5] the hours ahead when it
    reads their weather. The hours ahead go through plume.train.Region.ahead, as in validation and test."""
    inputs = tuple(meta.get("inputs", ()))
    pad = lambda a, fill: np.concatenate([a, np.full((HORIZON,) + a.shape[1:], fill, a.dtype)])
    dd = {**static, **{k: pad(v, np.nan if v.dtype.kind == "f" else False) for k, v in d.items()}}
    for k in ("X", "wind", "XE"):
        if k in dd:
            dd[k] = np.nan_to_num(dd[k])
    if "fwx" in inputs:
        T, N = d["X"].shape[:2]
        assert t == T - 1 and fx is not None and fx.shape == (HORIZON, N, 2, 5)
        dd["FX"] = np.concatenate([np.full((T, N, 2, 5), np.nan, np.float32), fx])
        dd["FUT"] = np.zeros((T + HORIZON, N, 11), np.float32)     # Region.ahead replaces the weather columns with FX
        dd["FUT"][T:, :, 4:9] = fx[:, :, 0]
    model = build_model(meta["hidden"], meta["layers"], meta["mode"], inputs)
    model.load_state_dict({k: torch.from_numpy(v) for k, v in weights.items()}); model.eval()
    R = Region(meta["region"], d=dd, inputs=inputs)
    with torch.no_grad():
        tt = torch.as_tensor([t])
        x, anchor, has, age, wind, _, _ = R.batch(tt)
        q, w = model(x, R.static, anchor, has, age, R.g, wind, R.ahead(tt))
    att = np.zeros(len(static["src"]), np.uint8) if w is None else np.clip(np.rint(w[0].numpy() * 255), 0, 255).astype(np.uint8)
    return from_z(q[0].numpy()), att


def score(p, anchor, y, observed, cams=None, corrected=None):
    """MAE of the P50 by horizon for the model, persistence and (if given) CAMS, P10-P90 coverage and counts.
    p [N,24,3]; anchor [N] persistence value (NaN without a reading in the 48 h before issue); y, observed,
    cams [N,24]. All are scored on the same hours."""
    m = observed & np.isfinite(anchor)[:, None]
    if cams is not None:
        m &= np.isfinite(cams)
    n = m.sum(0)
    mae = lambda e: [round(float(e[:, k][m[:, k]].mean()), 3) if n[k] else None for k in range(HORIZON)]
    inside = (y >= p[..., 0]) & (y <= p[..., 2])
    out = dict(n=n.tolist(), mae=mae(np.abs(p[..., 1] - y)), persistence=mae(np.abs(anchor[:, None] - y)),
               coverage=round(float(inside[m].mean()), 3) if m.any() else None)
    if cams is not None:
        out["cams"] = mae(np.abs(cams - y))
    if corrected is not None:          # the bias-corrected median, on the same hours
        out["corrected"] = mae(np.abs(corrected - y))
    # warnings of polluted hours, as [hits, misses, false alarms] per model; the app sums them over issues
    models = {"plume": p[..., 1], "persistence": np.broadcast_to(anchor[:, None], y.shape), **({"cams": cams} if cams is not None else {}),
              **({"corrected": corrected} if corrected is not None else {})}
    out["exceed"] = {f"{th:g}": {k: [int(((y > th) & (v > th) & m).sum()), int(((y > th) & ~(v > th) & m).sum()),
                                     int((~(y > th) & (v > th) & m).sum())] for k, v in models.items()} for th in THRESHOLDS}
    return out


def r1(a):
    """Rounded to 0.1 ug/m3 for the files; missing values become null."""
    a = np.round(np.asarray(a, np.float64), 1)
    return np.where(np.isfinite(a), a, None).tolist()


def write_globe(out, issue, t0, latest):
    """The live window as the replay's binary files: hours t0 .. issue + 24, with every issue of the last 48 hours.
    An earlier issue missing from forecasts/ is written as NaN. Returns the timing the app needs."""
    hours = BACK + 1 + HORIZON
    origins = [issue - np.timedelta64(STEP * k, "h") for k in range(48 // STEP, -1, -1)]
    have = []
    for region in REGIONS:
        pm, wind, q, att = latest[region]["_globe"]
        ids = latest[region]["ids"]; n = len(ids)
        obs = np.full((hours, n), np.nan, np.float32); obs[:len(pm)] = pm
        fc = np.full((len(origins), n, HORIZON, 3), np.nan, np.float32); fc[-1] = q
        A = np.zeros((len(origins), len(att)), np.uint8); A[-1] = att
        have = []
        for k, o in enumerate(origins[:-1]):
            f = forecast_file(out, o)
            R = json.loads(f.read_text())["regions"][region] if f.exists() else None
            have.append(R is not None and R["ids"] == ids)
            if have[-1]:
                fc[k] = np.array(R["p"], np.float64)
                if len(R.get("att", [])) == len(att):
                    A[k] = R["att"]
        have.append(True)
        w = np.clip(np.rint(np.nan_to_num(wind) * 8), -127, 127).astype(np.int8)
        g = out / "globe" / region; g.mkdir(parents=True, exist_ok=True)
        for name, arr in {"obs.f16": obs.astype(np.float16), "wind.i8": w, "fc.f16": fc.astype(np.float16), "att.u8": A}.items():
            (g / name).write_bytes(np.ascontiguousarray(arr).tobytes())
    return dict(t0=f"{t0}:00:00", hours=hours, originStart=BACK - 48, originStep=STEP, origins=len(origins), issued=have)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundles", default="data/bundle"); ap.add_argument("--out", default="live")
    ap.add_argument("--issue", help="issue hour, UTC (default: the latest 6-hourly issue at least 3 hours ago)")
    a = ap.parse_args(argv)
    t_run = time.time()
    issue = np.datetime64(a.issue, "h") if a.issue else latest_issue()
    t0 = issue - np.timedelta64(BACK, "h")
    hours = BACK + 1                                       # rows t0 .. issue
    out = Path(a.out); (out / "forecasts").mkdir(parents=True, exist_ok=True)
    sources = json.loads(STATIONS.read_text())
    key_oaq, key_firms = os.environ["OPENAQ_API_KEY"], os.environ["FIRMS_MAP_KEY"]
    day = lambda t: str(t.astype("datetime64[D]"))
    issued, latest, cover, used = {}, {}, {}, set()
    bias_f, scores_f = out / "bias.json", out / "scores.json"
    learned = bias.load(bias_f)
    models = {r: read(Path(a.bundles) / f"plume-{r}.npz")[0]["tag"] for r in REGIONS}
    if learned.get("models") != models:     # a new model: its biases are its own, so learning and the test restart
        learned = {"models": models, "since": f"{issue}:00Z"}
    scores = json.loads(scores_f.read_text()) if scores_f.exists() else {}
    verdict = bias.decide(scores, learned.get("since", ""))   # on the scores so far, before this run adds any
    for region in REGIONS:
        meta, d, weights = read(Path(a.bundles) / f"plume-{region}.npz")
        st = meta["stations"]
        groups = tuple(meta.get("inputs", ()))
        assert set(groups) <= set(LIVE_INPUTS), f"{region}: live forecasts cannot build the inputs {sorted(set(groups) - set(LIVE_INPUTS))}"
        used |= set(groups)
        static = {k: d[k] for k in ("lat", "lon", "src", "dst", "dist", "bear")}
        raw, origin = readings(st, sources, t0, hours, key_oaq)
        print(f"{region}: readings {time.time() - t_run:.0f}s", flush=True)
        wx = src.weather(static["lat"], static["lon"], day(t0), day(issue + np.timedelta64(HORIZON, "h")))
        off = int((t0 - np.datetime64(day(t0), "h")).astype(int))
        ahead = np.stack([wx["u"], wx["v"]], -1)[off + hours:off + hours + HORIZON]      # forecast wind, for the globe only
        later = {k: v[off + hours:off + hours + HORIZON] for k, v in wx.items()}          # the latest forecast of the hours ahead
        wx = {k: v[off:off + hours] for k, v in wx.items()}
        try:
            fires = src.firms_detections(region, key_firms, days=5)
        except Exception as e:      # as in training without a key: no fire features rather than no forecast
            print(f"FIRMS failed for {region}, fire features are zero this run: {e}", flush=True)
            fires = tuple(np.array([], t) for t in ("datetime64[h]", np.float32, np.float32, np.float32))
        D = inputs(meta, raw, t0, hours, wx, fires)
        missing, fx = [], None
        if "cams" in groups:
            # gaps take the median of the bundle's CAMS (training: the median of all its CAMS hours)
            fill = float(from_z(np.median(d["XE"][..., 0])))
            try:
                c, c_run, files = src.cams_recent(CAMS_MODEL[region], static["lat"], static["lon"],
                                                  t0 - np.timedelta64(CAMS_BACK, "h"), issue, cutoff=issue)
                print(f"{region}: CAMS inputs from the series and run {c_run} ({files} files), {int(np.isnan(c).sum())} gaps {time.time() - t_run:.0f}s", flush=True)
            except Exception as e:      # the model still runs, on a flat CAMS: marked in the forecast
                print(f"CAMS inputs for {region} not available, filled with the median: {e}", flush=True)
                c = np.full((CAMS_BACK + hours, len(st)), np.nan, np.float32); missing.append("cams")
            D["XE"] = cams_inputs(c, hours, fill)
        if "fwx" in groups:
            mag = lambda t: np.exp(17.625 * t / (243.04 + t))
            fallback = scaled_weather(later["u"], later["v"], later["t2"], np.clip(mag(later["td"]) / mag(later["t2"]), 0, 1), later["pr"])
            try:
                fa, n_req = src.weather_ahead(static["lat"], static["lon"], issue)
                fx, gaps = fwx_inputs(fa, fallback)
                print(f"{region}: weather ahead from earlier runs ({n_req} requests), {gaps} gaps filled {time.time() - t_run:.0f}s", flush=True)
            except Exception as e:      # the latest forecast instead: marked in the forecast
                print(f"Earlier forecasts for {region} not available, using the latest forecast: {e}", flush=True)
                fx = np.repeat(fallback[:, :, None], 2, 2); missing.append("fwx")
        q, att = forecast(meta, weights, static, D, hours - 1, fx)
        print(f"{region}: weather, fires and forecast {time.time() - t_run:.0f}s", flush=True)
        anchor = from_z(D["anchor"][-1])
        ids = [s["id"] for s in st]
        q_bc = bias.correct(learned, region, ids, q)
        issued[region] = dict(model=meta["tag"], ids=ids, p=r1(q), p_bc=r1(q_bc), persistence=r1(anchor), att=att.tolist())
        if missing:
            issued[region]["inputs_missing"] = missing
        shown = q_bc if verdict["published"] else q
        try:
            cams, run = src.cams_forecast(CAMS_MODEL[region], static["lat"], static["lon"], issue, issue + np.timedelta64(LAG, "h"))
        except Exception as e:      # scoring CAMS is a comparison, not part of the forecast: carry on without it
            print(f"CAMS forecast for {region} not available this run: {e}", flush=True)
            cams, run = None, None
        if cams is not None:
            issued[region].update(cams=r1(cams), cams_run=f"{run}:00Z")
        seen48 = ~np.isnan(raw[-L_IN:]).all(0)
        cover[region] = dict(stations=len(st), with_reading_48h=int(seen48.sum()),
                             by_source={s: [int(seen48[[o == s for o in origin]].sum()), origin.count(s)] for s in ("eea", "openaq")})
        latest[region] = dict(tag=meta["tag"], commit=meta["commit"], ids=[s["id"] for s in st],
                              p10=r1(shown[..., 0]), p50=r1(shown[..., 1]), p90=r1(shown[..., 2]),
                              recent=r1(D["pm"][-L_IN:].T), observed_last=r1(anchor))
        latest[region]["_obs"] = (D["pm"], D["observed"], [s["iso"] for s in st])
        latest[region]["_globe"] = (D["pm"], np.concatenate([D["wind"][..., 0:2], ahead]), shown, att)
    f = out / "forecasts" / f"{issue}.json"
    f.write_text(json.dumps(dict(issue=f"{issue}:00Z", regions=issued), separators=(",", ":")))

    # scoring: the forecasts issued 24 and 48 hours ago, against the readings fetched in this run
    for k in range(1, SCORE_DAYS + 1):
        prev = forecast_file(out, issue - np.timedelta64(24 * k, "h"))
        if not prev.exists():
            continue
        P = json.loads(prev.read_text())
        row = hours - 1 - 24 * k                           # the earlier issue's row in this window
        entry = dict(final=k == SCORE_DAYS, scored=f"{issue}:00Z", regions={})
        for region in REGIONS:
            pm, observed, iso = latest[region]["_obs"]
            pos = {i: j for j, i in enumerate(latest[region]["ids"])}
            R = P["regions"][region]
            cols = np.array([pos.get(i, -1) for i in R["ids"]])
            ok = cols >= 0
            p = np.array(R["p"], np.float64)[ok]
            an = np.array([np.nan if x is None else x for x in R["persistence"]], np.float64)[ok]
            cm = np.array([[np.nan if x is None else x for x in r] for r in R["cams"]], np.float64)[ok] if "cams" in R else None
            bc = np.array(R["p_bc"], np.float64)[ok][..., 1] if "p_bc" in R else None
            y = pm[row + 1:row + 1 + HORIZON][:, cols[ok]].T
            o = observed[row + 1:row + 1 + HORIZON][:, cols[ok]].T
            tag = {"model": R["model"]} if "model" in R else {}       # forecasts from before this field have none
            entry["regions"][region] = {**score(p, an, y, o, cm, bc), **tag}
            if region == "asia":
                india = np.array([c == "IN" for c in iso])[cols[ok]]
                sub = lambda a: None if a is None else a[india]
                entry["regions"]["india"] = {**score(p[india], an[india], y[india], o[india], sub(cm), sub(bc)), **tag}
            if entry["final"] and R.get("model") == models[region]:   # learn from this model's uncorrected final scores
                bias.update(learned, region, [int(i) for i in np.array(R["ids"])[ok]], p[..., 1], y, o)
        scores[P["issue"]] = entry
    scores = dict(sorted(scores.items())[-480:])        # 120 days of 6-hourly issues
    scores_f.write_text(json.dumps(scores, separators=(",", ":")))
    learned.setdefault("since", f"{issue}:00Z")
    bias_f.write_text(json.dumps(learned, separators=(",", ":")))

    globe = write_globe(out, issue, t0, latest)
    for region in REGIONS:
        latest[region].pop("_obs"); latest[region].pop("_globe")
    recent = {k: v for k, v in list(scores.items())[-120:]}   # the last 30 days
    (out / "latest.json").write_text(json.dumps(dict(
        issue=f"{issue}:00Z", generated=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), coverage=cover,
        weather="ECMWF IFS (wind, temperature, dew point, precipitation) and GFS (boundary-layer height) via Open-Meteo"
                + ("; the hours ahead as IFS forecast them one and two days before" if "fwx" in used else ""),
        regions=latest, scores=recent, globe=globe, bias=dict(verdict, since=learned["since"])), separators=(",", ":")))
    for old in (out / "forecasts").glob("*.json"):
        if old.stem < str(issue - np.timedelta64(24 * KEEP_DAYS, "h")):
            old.unlink()
    print(f"issued {issue} UTC in {time.time() - t_run:.0f}s;", json.dumps(cover))


if __name__ == "__main__":
    main()
