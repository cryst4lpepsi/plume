"""Where each bundle station's live readings come from -> ml/plume/live_stations.json.

EEA stations are matched to their sampling point (from data/discover/eea_candidates.json, written by
plume_data.eea); OpenAQ locations to their PM2.5 sensors through the OpenAQ API (OPENAQ_API_KEY).
Locations the API no longer knows, or that have no PM2.5 sensor, get no source and are forecast from
their neighbours only.

python ml/tools/live_stations.py [--bundles data/bundle] [--cache sensors.json]"""
import argparse, json, os, sys, time, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plume.predict import read
from plume.live_sources import http, eea_key, OPENAQ

EEA_ID0 = 1_000_000_000          # plume_data.eea.station_id puts EEA ids above this


def sensors(loc_id, key):
    try:
        loc = json.loads(http(f"{OPENAQ}/locations/{loc_id}", headers={"X-API-Key": key}))["results"][0]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        raise
    return [x["id"] for x in loc["sensors"] if x["parameter"]["name"] == "pm25"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundles", default="data/bundle"); ap.add_argument("--cache", help="JSON {location id: {sensors: [...]}} from an earlier lookup")
    a = ap.parse_args()
    eea = {c["id"]: eea_key(c["key"]) for c in json.loads(Path("data/discover/eea_candidates.json").read_text(encoding="utf-8"))}
    cache = json.loads(Path(a.cache).read_text()) if a.cache else {}
    out, missing = {}, 0
    for region in ("europe", "asia"):
        meta, _, _ = read(Path(a.bundles) / f"plume-{region}.npz")
        for s in meta["stations"]:
            if s["id"] >= EEA_ID0:
                out[str(s["id"])] = {"eea": eea[s["id"]]}
                continue
            if str(s["id"]) in cache:
                ids = cache[str(s["id"])]["sensors"]
            else:
                t = time.time(); ids = sensors(s["id"], os.environ["OPENAQ_API_KEY"]); time.sleep(max(0, 1.05 - (time.time() - t)))
            if ids:
                out[str(s["id"])] = {"openaq": ids}
            else:
                missing += 1
    f = Path(__file__).resolve().parents[1] / "plume" / "live_stations.json"
    f.write_text(json.dumps(out, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(out)} stations with a live source, {missing} OpenAQ locations without one -> {f}")

if __name__ == "__main__":
    main()
