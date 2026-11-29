"""Inputs for a live forecast: the last days of PM2.5, weather and fires at the stations of a model bundle.

Training read weather from ERA5, which is published about five days late. A live forecast instead takes the
same variables from Open-Meteo's forecast API (its past hours are the model's own analyses and short-lead
forecasts): ECMWF IFS for wind, temperature, dew point and precipitation, as ERA5 is ECMWF's reanalysis, and
GFS for boundary-layer height, which the IFS feed does not carry. DECISIONS.md has the check of what this
swap costs. PM2.5 comes from OpenAQ (API key in OPENAQ_API_KEY) and the EEA's up-to-date feed (no key),
fires from NASA FIRMS (FIRMS_MAP_KEY)."""
import io, json, os, time, urllib.error, urllib.parse, urllib.request, zipfile
from pathlib import Path
import numpy as np
import pandas as pd

UA = {"User-Agent": "plume-live (https://github.com/cryst4lpepsi/plume)"}
FORECAST = "https://api.open-meteo.com/v1/forecast"
HISTORICAL = "https://historical-forecast-api.open-meteo.com/v1/forecast"   # the same feeds, archived
GRID = 0.25                 # stations in one IFS grid cell share a request
BATCH = 50                  # locations per weather request
ECMWF_VARS = ("wind_speed_10m", "wind_direction_10m", "temperature_2m", "dew_point_2m", "precipitation")


def http(url, data=None, headers=None, tries=5, timeout=120):
    """GET (or POST when data is given) with retries on network errors, timeouts, 429 and 5xx. Returns bytes."""
    for i in range(tries):
        req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (408, 429, 500, 502, 503, 504) or i == tries - 1:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 10 * (i + 1))
        except (urllib.error.URLError, TimeoutError):
            if i == tries - 1:
                raise
            time.sleep(10 * (i + 1))


# ---- weather -----------------------------------------------------------------------------------------

def _om(base, lats, lons, variables, model, start, end):
    q = dict(latitude=",".join(f"{x:.2f}" for x in lats), longitude=",".join(f"{x:.2f}" for x in lons),
             hourly=",".join(variables), models=model, start_date=start, end_date=end,
             wind_speed_unit="ms", timezone="GMT", cell_selection="nearest")
    d = json.loads(http(f"{base}?{urllib.parse.urlencode(q)}"))
    return d if isinstance(d, list) else [d]


def weather(lat, lon, start, end, base=FORECAST):
    """Hourly weather at each station from 00 UTC on `start` to 23 UTC on `end` (ISO dates).
    Returns dict u, v, t2, td, pr, blh of [T, N] float32, in the units training used."""
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    cells, inv = np.unique(np.stack([np.round(lat / GRID) * GRID, np.round(lon / GRID) * GRID], 1), axis=0, return_inverse=True)
    inv = inv.ravel()
    T = (np.datetime64(end) - np.datetime64(start)).astype(int) * 24 + 24
    out = {k: np.full((T, len(cells)), np.nan, np.float32) for k in ("u", "v", "t2", "td", "pr", "blh")}
    for i in range(0, len(cells), BATCH):
        la, lo = cells[i:i + BATCH, 0], cells[i:i + BATCH, 1]
        for j, loc in enumerate(_om(base, la, lo, ECMWF_VARS, "ecmwf_ifs025", start, end)):
            h = loc["hourly"]
            col = lambda k: np.array([np.nan if x is None else x for x in h[k]], np.float32)[:T]
            spd, dirn = col("wind_speed_10m"), np.radians(col("wind_direction_10m"))
            # direction is where the wind comes from; u points east and v north
            out["u"][:, i + j], out["v"][:, i + j] = -spd * np.sin(dirn), -spd * np.cos(dirn)
            out["t2"][:, i + j], out["td"][:, i + j], out["pr"][:, i + j] = col("temperature_2m"), col("dew_point_2m"), col("precipitation")
        for j, loc in enumerate(_om(base, la, lo, ("boundary_layer_height",), "gfs_seamless", start, end)):
            out["blh"][:, i + j] = np.array([np.nan if x is None else x for x in loc["hourly"]["boundary_layer_height"]], np.float32)[:T]
    for k, a in out.items():
        # an hour missing in one feed is filled from its neighbours; a column with no data at all stays NaN
        out[k] = pd.DataFrame(a).interpolate(limit_direction="both").to_numpy(np.float32)[:, inv]
    return out


# ---- PM2.5 -------------------------------------------------------------------------------------------

EEA_API = "https://eeadmz1-downloads-api-appservice.azurewebsites.net/ParquetFile"
OPENAQ = "https://api.openaq.org/v3"


def eea_key(point):
    """Sampling point ids differ in punctuation between the feeds (same rule as plume_data.eea.norm)."""
    return "".join(ch for ch in point.split("/")[-1].upper() if ch.isalnum())


def eea_country(iso, t0, hours):
    """One country's rows from the EEA up-to-date feed (E2a). One request for all countries runs past the
    server's time limit; one country takes seconds."""
    body = dict(countries=[iso], cities=[], pollutants=["PM2.5"], dataset=1, source="API", aggregationType="hour",
                dateTimeStart=f"{t0 - np.timedelta64(1, 'h')}:00:00Z", dateTimeEnd=f"{t0 + np.timedelta64(hours, 'h')}:00:00Z")
    raw = http(EEA_API, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, tries=3, timeout=180)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        frames = [pd.read_parquet(io.BytesIO(z.read(n)), columns=["Samplingpoint", "End", "Value", "Validity", "AggType"]) for n in z.namelist()]
    return pd.concat(frames) if frames else None


def eea_pm(countries, keys, t0, hours):
    """Hourly PM2.5 [hours, len(keys)] from the EEA up-to-date feed, hour label = End as in training.
    Rows flagged invalid (validity below 1, including the placeholders published ahead of time) are dropped.
    A country whose request fails leaves its stations without readings for this run."""
    from concurrent.futures import ThreadPoolExecutor
    out = np.full((hours, len(keys)), np.nan, np.float32)
    col = {k: j for j, k in enumerate(keys)}

    def one(iso):
        try:
            return eea_country(iso, t0, hours)
        except Exception as e:
            print(f"EEA {iso}: {e}", flush=True)
            return None

    with ThreadPoolExecutor(4) as ex:
        for d in ex.map(one, sorted(countries)):
            if d is None:
                continue
            d = d[(d["AggType"] == "hour") & (d["Validity"] >= 1)]
            j = d["Samplingpoint"].map(eea_key).map(col)
            h = (d["End"].to_numpy().astype("datetime64[h]") - t0).astype(np.int64)
            v = pd.to_numeric(d["Value"], errors="coerce").to_numpy(np.float64)
            ok = j.notna().to_numpy() & (h >= 0) & (h < hours) & np.isfinite(v) & (v >= 0) & (v <= 2000)
            out[h[ok], j.to_numpy()[ok].astype(int)] = v[ok]
    return out


def openaq_pm(sensors, t0, hours, key, pause=1.05):
    """Hourly PM2.5 [hours, len(sensors)] from OpenAQ. sensors: one list of sensor ids per station (the first
    that reports is used). Raw readings are averaged by the UTC hour their period ends in, which is how the
    archive training read was reduced; OpenAQ's own hourly averages use other windows for sensors that report
    every 15 minutes (checked: this reproduces the training values exactly in 98% of hours)."""
    out = np.full((hours, len(sensors)), np.nan, np.float32)
    lo, hi = t0 - np.timedelta64(1, "h"), t0 + np.timedelta64(hours, "h")
    for j, ids in enumerate(sensors):
        for sid in ids:
            s, n, page = np.zeros(hours), np.zeros(hours), 1
            while True:
                t = time.time()
                q = urllib.parse.urlencode(dict(datetime_from=f"{lo}:00:00Z", datetime_to=f"{hi}:00:00Z", limit=1000, page=page))
                try:
                    rows = json.loads(http(f"{OPENAQ}/sensors/{sid}/measurements?{q}", headers={"X-API-Key": key}, tries=3, timeout=30))["results"]
                except (urllib.error.URLError, TimeoutError, ValueError) as e:
                    # one sensor that keeps failing costs that station its readings, not the whole run
                    if getattr(e, "code", None) != 404:
                        print(f"openaq sensor {sid}: {e}", flush=True)
                    rows = []
                time.sleep(max(0.0, pause - (time.time() - t)))   # the free key allows 60 requests a minute
                for r in rows:
                    h = int((np.datetime64(r["period"]["datetimeTo"]["utc"][:13], "h") - t0).astype(int))
                    v = r["value"]
                    if 0 <= h < hours and v is not None and 0 <= v <= 2000:
                        s[h] += v; n[h] += 1
                if len(rows) < 1000:
                    break
                page += 1
            if n.any():
                out[:, j] = np.where(n > 0, s / np.maximum(n, 1), np.nan)
                break
        if (j + 1) % 100 == 0:
            print(f"openaq: {j + 1}/{len(sensors)} stations", flush=True)
    return out


# ---- fires -------------------------------------------------------------------------------------------

def firms_detections(region, key, days=3):
    """Active fires of the last `days` days around a region (same satellite, stream and margin as training),
    reduced to (hour, cell lat, cell lon, FRP) with absolute hours since the epoch."""
    from plume_data.firms import API, SOURCE, MARGIN_DEG, CELL
    from plume_data.regions import REGIONS
    r = REGIONS[region]
    box = f"{r['lon'][0] - MARGIN_DEG},{r['lat'][0] - MARGIN_DEG},{r['lon'][1] + MARGIN_DEG},{r['lat'][1] + MARGIN_DEG}"
    d = pd.read_csv(io.StringIO(http(f"{API}/{key}/{SOURCE}/{box}/{days}").decode()))
    d = d[(d["confidence"] != "l") & (d["frp"] > 0)]
    t = (pd.to_datetime(d["acq_date"]).to_numpy().astype("datetime64[h]")
         + (d["acq_time"].to_numpy(np.int64) // 100).astype("timedelta64[h]"))
    g = pd.DataFrame(dict(t=t, i=np.floor(d["latitude"].to_numpy() / CELL).astype(np.int64),
                          j=np.floor(d["longitude"].to_numpy() / CELL).astype(np.int64), frp=d["frp"].to_numpy()))
    g = g.groupby(["t", "i", "j"], as_index=False)["frp"].sum()
    return (g["t"].to_numpy().astype("datetime64[h]"), ((g["i"] + 0.5) * CELL).to_numpy(np.float32),
            ((g["j"] + 0.5) * CELL).to_numpy(np.float32), g["frp"].to_numpy(np.float32))


# ---- CAMS forecasts, for scoring alongside Plume -----------------------------------------------------

CAMS_RUN = "https://openmeteo.s3.amazonaws.com/data_run/{model}/{t:%Y/%m/%d/%H}00Z/pm2_5.om"
CAMS_EVERY = {"cams_europe": 24, "cams_global": 12}      # hours between runs


def published(url):
    """When a file on the bucket was last written (UTC, datetime64[s]), or None if it is not there."""
    req = urllib.request.Request(url, method="HEAD", headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            from email.utils import parsedate_to_datetime
            return np.datetime64(parsedate_to_datetime(r.headers["Last-Modified"]).replace(tzinfo=None), "s")
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            return None
        raise


def cams_forecast(model, lat, lon, issue, cutoff, hours=24, back_days=4):
    """CAMS PM2.5 [N, hours] for the hours after `issue`, from the newest run that started at or before the
    issue and was published by `cutoff` (when Plume's own forecast is made), so CAMS is scored on a forecast it
    really had. Returns (values, run start) or (None, None) if no run qualifies."""
    import tempfile
    import pandas as pd
    import omfiles
    from plume_data.om_fetch import cells_for
    step = CAMS_EVERY[model]
    init = issue - np.timedelta64(int(issue.astype(int)) % step, "h")
    for _ in range(back_days * 24 // step):
        url = CAMS_RUN.format(model=model, t=pd.Timestamp(str(init)))
        when = published(url)
        if when is not None and when <= np.datetime64(cutoff, "s"):
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / "run.om"
                f.write_bytes(http(url, timeout=300))
                r = omfiles.OmFileReader(str(f))
                cells, inv = cells_for(model, np.stack([np.asarray(lat), np.asarray(lon)], 1))
                lead = int((issue - init).astype(int))
                if lead + hours >= r.shape[2]:
                    return None, None
                v = np.stack([np.asarray(r[int(i), int(j), lead + 1:lead + 1 + hours], np.float32) for i, j in cells])
                r.close()
            return v[inv], str(init)
        init -= np.timedelta64(step, "h")
    return None, None
