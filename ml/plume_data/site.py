"""Static site features per station: ground elevation and how rough the terrain is around it.

Valleys and basins trap air on still nights; a station on a slope or a hill sees more mixing. Elevation is
read at the station and at eight points 5 km away from the open terrain tiles on AWS (Mapzen Terrarium,
zoom 10, about 150 m a pixel; no key or rate limit; needs Pillow, run once and committed); roughness is the spread of those nine heights. City size
and the distance to the city centre come from data/processed.

python -m plume_data.site [--bundles data/bundle]  ->  ml/plume_data/site.json {station id: [elevation m, relief m]}"""
import argparse, json, time, urllib.parse
from pathlib import Path
import numpy as np

TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
Z = 10
OUT = Path(__file__).with_name("site.json")
STEP = 0.05                       # degrees, about 5 km
RING = [(0, 0)] + [(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (a, b) != (0, 0)]


def heights(lat, lon, cache=Path("data/tiles")):
    """Elevation in metres at each point, nearest pixel of the zoom-Z Terrarium tile (web Mercator)."""
    import io as _io
    from PIL import Image
    from plume.live_sources import http
    n = 2 ** Z
    fx = (np.asarray(lon) + 180) / 360 * n
    lr = np.radians(np.asarray(lat))
    fy = (1 - np.log(np.tan(lr) + 1 / np.cos(lr)) / np.pi) / 2 * n
    tx, ty = fx.astype(int), fy.astype(int)
    px, py = ((fx - tx) * 256).astype(int).clip(0, 255), ((fy - ty) * 256).astype(int).clip(0, 255)
    cache.mkdir(parents=True, exist_ok=True)
    out = np.zeros(len(tx))
    for x, y in sorted(set(zip(tx.tolist(), ty.tolist()))):
        f = cache / f"{Z}_{x}_{y}.png"
        if not f.exists():
            f.write_bytes(http(TILES.format(z=Z, x=x, y=y)))
        a = np.asarray(Image.open(_io.BytesIO(f.read_bytes())).convert("RGB"), np.float64)
        k = (tx == x) & (ty == y)
        rgb = a[py[k], px[k]]
        out[k] = rgb[:, 0] * 256 + rgb[:, 1] + rgb[:, 2] / 256 - 32768
    return out


def main():
    from plume.predict import read
    ap = argparse.ArgumentParser(); ap.add_argument("--bundles", default="data/bundle"); a = ap.parse_args()
    st = []
    for r in ("europe", "asia"):
        st += read(Path(a.bundles) / f"plume-{r}.npz")[0]["stations"]
    lat = np.array([s["lat"] + STEP * dy for s in st for dy, dx in RING])
    lon = np.array([s["lon"] + STEP * dx / max(np.cos(np.radians(s["lat"])), 0.2) for s in st for dy, dx in RING])
    h = np.maximum(heights(lat, lon), 0).reshape(len(st), len(RING))       # sea cells come back below zero
    out = {str(s["id"]): [round(float(h[i, 0]), 1), round(float(h[i].std()), 1)] for i, s in enumerate(st)}
    OUT.write_text(json.dumps(out, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(len(out), "stations; median elevation", np.median(h[:, 0]), "m, median relief", np.median(h.std(1)).round(1), "m")

if __name__ == "__main__":
    main()
