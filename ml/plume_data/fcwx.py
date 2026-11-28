"""Archived weather forecasts at the stations, for validating and testing models on the weather that was
forecast rather than the weather that happened.

Training reads the future 24 hours of weather from ERA5, which is what happened. A forecast issued at hour t
cannot know that, so validation and test read what Open-Meteo's archive of earlier ECMWF IFS runs said
instead: the run one day before the valid hour for the first 17 hours ahead, two days before beyond that, so
nothing is used before it could have been published (DECISIONS.md). Only the validation and test months of
both schemes are fetched; the free API allows about 10,000 weighted calls a day, so this takes days and
resumes where it stopped.

python -m plume_data.fcwx [--bundles data/bundle]  ->  data/fcwx/raw/ (resume cache), data/fcwx/{lead}_{var}.npy
[cells, NH] float16 on the study time axis (NaN outside the fetched months) and data/fcwx/cells.json."""
import argparse, json, sys, time, urllib.error, urllib.parse
from pathlib import Path
import numpy as np
from .files import atomic
from .regions import START

API = "https://previous-runs-api.open-meteo.com/v1/forecast"
OUT = Path("data/fcwx")
T0 = np.datetime64(START, "h")
NH = 730 * 24
GRID = 0.25                       # IFS grid; stations in one cell share it
VARS = ("wind_speed_10m", "wind_direction_10m", "temperature_2m", "dew_point_2m", "precipitation")
LEADS = (1, 2)                    # days before the valid hour
# valid-time spans to fetch: winter validation and test, main validation and test (+1 day for the last targets)
SPANS = (("2025-09-01", "2026-03-01"), ("2026-05-01", "2026-11-01"))
DAYS, CELLS = 28, 10              # per request: 10 cells x 28 days x 10 variables = 20 weighted calls
DAILY = 9000                      # stay under the free 10,000 a day
PACE = 18.0                       # seconds per request: 4,000 weighted calls an hour, under the 5,000 limit


def cells_of(bundles):
    from plume.predict import read
    pts = []
    for r in ("europe", "asia"):
        meta, _, _ = read(Path(bundles) / f"plume-{r}.npz")
        pts += [(s["lat"], s["lon"]) for s in meta["stations"]]
    return np.unique(np.round(np.array(pts) / GRID) * GRID, axis=0)


def chunks():
    for a, b in SPANS:
        d, end = np.datetime64(a), np.datetime64(b) + np.timedelta64(1, "D")
        while d < end:
            yield str(d), str(min(d + np.timedelta64(DAYS - 1, "D"), end - np.timedelta64(1, "D")))
            d += np.timedelta64(DAYS, "D")


def fetch(lat, lon, start, end):
    from plume.live_sources import http
    names = [f"{v}_previous_day{k}" for k in LEADS for v in VARS]
    q = dict(latitude=",".join(f"{x:.2f}" for x in lat), longitude=",".join(f"{x:.2f}" for x in lon), hourly=",".join(names),
             models="ecmwf_ifs025", start_date=start, end_date=end, timezone="GMT", wind_speed_unit="ms", cell_selection="nearest")
    d = json.loads(http(f"{API}?{urllib.parse.urlencode(q)}", tries=3, timeout=120))
    d = d if isinstance(d, list) else [d]
    T = (np.datetime64(end) - np.datetime64(start)).astype(int) * 24 + 24
    return np.stack([[np.array([np.nan if x is None else x for x in loc["hourly"][n]], np.float32)[:T] for n in names] for loc in d])   # [cells, vars, T]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--bundles", default="data/bundle"); a = ap.parse_args()
    raw = OUT / "raw"; raw.mkdir(parents=True, exist_ok=True)
    cells = cells_of(a.bundles)
    (OUT / "cells.json").write_text(json.dumps(cells.tolist()))
    jobs = [(i, s, e) for s, e in chunks() for i in range(0, len(cells), CELLS)]
    todo = [j for j in jobs if not (raw / f"{j[0]}_{j[1]}.npz").exists()]
    print(f"{len(cells)} cells, {len(jobs)} requests, {len(todo)} to go", flush=True)
    used, day0 = 0, time.time()
    for i, s, e in todo:
        if used >= DAILY:                       # spread the download: wait out the rest of the day
            time.sleep(max(0, 86400 - (time.time() - day0)) + 60); used, day0 = 0, time.time()
        c = cells[i:i + CELLS]
        t_req = time.time()
        while True:
            try:
                v = fetch(c[:, 0], c[:, 1], s, e)
                break
            except urllib.error.HTTPError as err:
                if err.code != 429:
                    raise
                # over a limit anyway (the allowance is per address and per day): wait an hour, retry this piece
                print(time.strftime("%H:%M"), "rate limit reached, waiting an hour", flush=True)
                time.sleep(3600); used, day0 = 0, time.time()
        atomic(raw / f"{i}_{s}.npz", lambda fh: np.savez_compressed(fh, v=v.astype(np.float16)))
        used += len(c) * 2 * len(VARS) * len(LEADS) / 10
        time.sleep(max(0.0, PACE - (time.time() - t_req)))
        done = len(jobs) - len(todo) + todo.index((i, s, e)) + 1
        if done % 50 == 0:
            print(f"{done}/{len(jobs)} requests", flush=True)
    stitch(cells, jobs)


def stitch(cells, jobs):
    """Raw chunks -> one [cells, NH] array per lead and variable on the study time axis."""
    raw = OUT / "raw"
    if any(not (raw / f"{i}_{s}.npz").exists() for i, s, _ in jobs):
        sys.exit("not every chunk is downloaded yet; run again to resume")
    for k, lead in enumerate(LEADS):
        for j, var in enumerate(VARS):
            full = np.full((len(cells), NH), np.nan, np.float16)
            for i, s, e in jobs:
                v = np.load(raw / f"{i}_{s}.npz")["v"][:, k * len(VARS) + j]
                h0 = int((np.datetime64(s, "h") - T0).astype(int))
                lo, hi = max(h0, 0), min(h0 + v.shape[1], NH)
                if hi > lo:
                    full[i:i + len(v), lo:hi] = v[:, lo - h0:hi - h0]
            np.save(OUT / f"d{lead}_{var}.npy", full)
    print("stitched", flush=True)

if __name__ == "__main__":
    main()
