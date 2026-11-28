"""Pack the reported model with the inputs it needs into one file per region, so a forecast can be made
without the data stage.

python -m plume.bundle [--tag r3_sh_s0]  ->  data/bundle/plume-{region}.npz
Each file holds the trained weights and their settings, the station list and graph, and the model inputs
for the replay window (the last 56 days of the test period plus the 48 h before). plume.predict reads it."""
import argparse, json
from pathlib import Path
import numpy as np
from .config import *
from .data import load, git_commit
from .export import A0, STATION_KEYS, chosen_tag

OUT = Path("data/bundle")
SERIES = {"X": np.float16, "pm": np.float32, "observed": bool, "anchor": np.float32, "age": np.float32, "wind": np.float16}
STATIC = ("lat", "lon", "src", "dst", "dist", "bear")


def pack(region, tag, start=A0, out=OUT):
    import torch
    d = load(region)
    cfg = json.loads(Path(f"data/runs/{tag}.json").read_text())
    st = json.loads(Path(f"data/processed/{region}_stations.json").read_text())
    weights = {f"w/{k}": v.numpy() for k, v in torch.load(f"data/runs/{tag}.pt").items()}
    inputs = [g for g in cfg.get("inputs", "").split(",") if g]
    extra = {k: (d[k][start:].astype(np.float16) if d[k].ndim > 2 else d[k]) for k in ("XE", "FUT", "FX", "SITE") if inputs and k in d}
    meta = dict(region=region, tag=tag, hidden=cfg["hidden"], layers=cfg["layers"], mode=cfg["mode"], inputs=inputs, commit=git_commit(),
                t0=str((T0 + np.timedelta64(int(start), "h")).astype("datetime64[h]")), hours=int(NH - start),
                stations=[{k: s[k] for k in STATION_KEYS} for s in st])
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"plume-{region}.npz"
    np.savez_compressed(f, meta=json.dumps(meta, ensure_ascii=False), **weights,
                        **{k: d[k][start:].astype(t) for k, t in SERIES.items()}, **{k: d[k] for k in STATIC}, **extra)
    return f


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--tag", help="pack this run instead of the one results/main.json chose")
    force = ap.parse_args().tag
    main_res = json.loads(Path("results/main.json").read_text())
    for region in REGIONS:
        f = pack(region, force or chosen_tag(region, main_res[region]["chosen"]))
        print(region, f, f"{f.stat().st_size / 1e6:.1f} MB")

if __name__ == "__main__":
    main()
