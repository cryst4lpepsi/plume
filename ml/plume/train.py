"""Train one graph-model run and write its predictions.

python -m plume.train --tag eu_wind_s0 --regions europe --mode wind --seed 0
Outputs: data/runs/{tag}.pt, data/runs/{tag}.json (config, val curve, timing),
         data/preds/{region}_{split}_{tag}.npy  [O, N, 24, 3] float16 ug/m3 (val + test, see --preds).

--inputs switches on the third run's optional input groups (plume.data has their arrays):
  cal     local time of day and week for each hour ahead
  fwx     the weather of each hour ahead: what happened while training; what was forecast one or two days
          before (FX) whenever a model is validated or tested, so no score sees weather it could not have had
  cams    CAMS PM2.5 and its 7-day mean in the past window
  site    elevation, terrain roughness, city size, distance to the city centre
  events  public holidays and fireworks nights, past and ahead
With fwx, test predictions are also saved with the weather that happened ({tag}_actualwx), to show what
forecast errors cost."""
import argparse, json, time
from pathlib import Path
import numpy as np
import torch
from .config import *
from .data import load, eval_mask, targets, git_commit
from .model import PlumeNet, pinball

RUNS, PRED = Path("data/runs"), Path("data/preds")
GROUPS = ("cal", "fwx", "cams", "site", "events")
FC_SWITCH = 17        # hours ahead up to which the one-day-old forecast is used; beyond it, the two-day-old one


def dims(inputs):
    """(n_feat, n_static, n_fut) of the model for a set of input groups."""
    n_fut = 4 * ("cal" in inputs) + 5 * ("fwx" in inputs) + 2 * ("events" in inputs)
    return 14 + 2 * ("cams" in inputs) + 2 * ("events" in inputs), 2 + 4 * ("site" in inputs), n_fut


def build_model(hidden, layers, mode, inputs=()):
    f, s, u = dims(inputs)
    return PlumeNet(hidden, layers, mode, n_feat=f, n_static=s, n_fut=u)


class Region:
    """Torch views of one region's tensors plus batch assembly."""
    def __init__(self, name, holdout=None, d=None, inputs=()):
        d = load(name) if d is None else d
        self.name, self.d, self.inputs = name, d, tuple(inputs)
        parts = [d["X"]]
        if "cams" in inputs:
            parts.append(d["XE"][..., 0:2])
        if "events" in inputs:
            parts.append(d["XE"][..., 2:4])
        self.X = torch.from_numpy(np.ascontiguousarray(np.concatenate(parts, -1) if len(parts) > 1 else parts[0], np.float32))
        self.zy = torch.from_numpy(np.nan_to_num(to_z(np.nan_to_num(d["pm"])))).float()
        self.obs = torch.from_numpy(d["observed"])
        self.anchor = torch.from_numpy(np.nan_to_num(d["anchor"]))
        self.has = torch.from_numpy(~np.isnan(d["anchor"])).float()
        self.age = torch.from_numpy(d["age"] / L_IN)
        self.wind = torch.from_numpy(d["wind"])
        st = [d["lat"] / 90, d["lon"] / 180] + (list(d["SITE"].T) if "site" in inputs else [])
        self.static = torch.tensor(np.stack(st, 1), dtype=torch.float32)
        cols = [c for g, cs in (("cal", range(0, 4)), ("fwx", range(4, 9)), ("events", range(9, 11))) if g in inputs for c in cs]
        self.fut = torch.from_numpy(np.ascontiguousarray(d["FUT"][..., cols], np.float32)) if cols else None
        self.wx_at = 4 if "cal" in inputs else 0                                 # where the weather sits among the fut columns
        self.fx = torch.from_numpy(d["FX"]) if "fwx" in inputs and "FX" in d else None
        b = torch.from_numpy(d["bear"])
        self.g = dict(src=torch.from_numpy(d["src"]).long(), dst=torch.from_numpy(d["dst"]).long(),
                      e_static=torch.stack([torch.from_numpy(d["dist"]) / 300.0, torch.sin(b), torch.cos(b)], 1),
                      sinb=torch.sin(b), cosb=torch.cos(b))
        self.N = self.X.shape[1]
        self.holdout = torch.zeros(self.N, dtype=torch.bool)
        if holdout is not None:
            self.holdout[torch.as_tensor(holdout)] = True
        self.win = torch.arange(-L_IN + 1, 1)
        self.hz = torch.arange(1, HORIZON + 1)

    def ahead(self, t, forecast=True):
        """[B,N,24,n_fut] what is known about each hour ahead of origins t, or None without such inputs.
        forecast: the weather is the archived forecast (validation and test) rather than what happened."""
        if self.fut is None:
            return None
        idx = t[:, None] + self.hz[None, :]
        f = self.fut[idx].permute(0, 2, 1, 3)                                    # [B,N,24,F]
        if forecast and "fwx" in self.inputs:
            if self.fx is None:
                raise RuntimeError("forecast weather (FX) is missing; run plume_data.fcwx and plume.data")
            fx = self.fx[idx].permute(0, 2, 1, 3, 4).float()                     # [B,N,24,2,5]
            pick = torch.where((self.hz <= FC_SWITCH)[None, None, :, None], fx[..., 0, :], fx[..., 1, :])
            if torch.isnan(pick).any():
                raise RuntimeError("forecast weather has gaps at these origins")
            f = f.clone(); f[..., self.wx_at:self.wx_at + 5] = pick
        return f

    def batch(self, t, hide=None):
        """t: LongTensor of origins. hide: [B,N] bool nodes whose own history is masked out."""
        x = self.X[t[:, None] + self.win[None, :]].permute(0, 2, 1, 3)         # [B,N,L,F]
        anchor, has, age = self.anchor[t], self.has[t], self.age[t]
        if hide is not None:
            x = x.clone(); x[..., 0:2] = x[..., 0:2] * (~hide)[:, :, None, None]
            anchor, has = anchor * ~hide, has * ~hide
            age = torch.where(hide, torch.ones_like(age), age)
        idx = t[:, None] + self.hz[None, :]
        y, m = self.zy[idx].permute(0, 2, 1), self.obs[idx].permute(0, 2, 1)   # [B,N,24]
        return x, anchor, has, age, self.wind[t], y, m


def predict(model, R, t_all, hide_holdout=False, bs=16, want_edges=False, forecast=True):
    model.eval(); out, edges = [], []
    with torch.no_grad():
        for i in range(0, len(t_all), bs):
            t = torch.as_tensor(t_all[i:i + bs])
            hide = R.holdout[None, :].expand(len(t), -1) if hide_holdout else None
            x, anchor, has, age, wind, _, _ = R.batch(t, hide)
            q, w = model(x, R.static, anchor, has, age, R.g, wind, R.ahead(t, forecast))
            out.append(from_z(q.numpy()).astype(np.float32))
            if want_edges and w is not None:
                edges.append(w.numpy().astype(np.float16))
    return (np.concatenate(out), np.concatenate(edges) if edges else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True); ap.add_argument("--regions", nargs="+", default=["europe"])
    ap.add_argument("--mode", default="wind", choices=["none", "dist", "wind"])
    ap.add_argument("--seed", type=int, default=0); ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--hidden", type=int, default=64); ap.add_argument("--layers", type=int, default=2)
    ap.add_argument("--batch", type=int, default=8); ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--stride", type=int, default=6); ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--unseen", type=float, default=0.0, help="share of stations held out entirely (experiment 4)")
    ap.add_argument("--scheme", default="main", choices=list(SCHEMES), help="which train/val/test periods to use")
    ap.add_argument("--preds", default="all", choices=["all", "test", "none"], help="which predictions to keep")
    ap.add_argument("--inputs", default="", help="comma-separated optional input groups: " + ", ".join(GROUPS))
    ap.add_argument("--max-steps", type=int, default=0, help="smoke-test limit")
    a = ap.parse_args()
    inputs = tuple(g for g in a.inputs.split(",") if g)
    assert set(inputs) <= set(GROUPS), f"unknown input group in {a.inputs}"
    torch.set_num_threads(a.threads); torch.manual_seed(a.seed); rng = np.random.default_rng(a.seed)
    RUNS.mkdir(parents=True, exist_ok=True); PRED.mkdir(parents=True, exist_ok=True)
    regs = []
    for r in a.regions:
        hold = None
        if a.unseen > 0:
            n = load(r)["X"].shape[1]
            hold = np.random.default_rng(1234).choice(n, int(round(a.unseen * n)), replace=False)  # fixed across seeds
        regs.append(Region(r, hold, inputs=inputs))
    model = build_model(a.hidden, a.layers, a.mode, inputs)
    n_par = sum(p.numel() for p in model.parameters())
    pre = SCHEMES[a.scheme]
    tr = origins(pre + "train"); va = origins(pre + "val")[::6]
    steps_per_epoch = sum(len(tr) // a.stride // a.batch for _ in regs)
    total = steps_per_epoch * a.epochs
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=total, pct_start=0.1)
    t0, hist, best, step = time.time(), [], 1e9, 0

    def validate():
        model.eval(); tot = {}
        with torch.no_grad():
            for R in regs:
                num = den = 0.0
                for i in range(0, len(va), 16):
                    t = torch.as_tensor(va[i:i + 16])
                    hide = R.holdout[None, :].expand(len(t), -1) if a.unseen > 0 else None
                    x, anchor, has, age, wind, y, m = R.batch(t, hide)
                    q, _ = model(x, R.static, anchor, has, age, R.g, wind, R.ahead(t))
                    if a.unseen > 0:   # select on how well visible stations predict hidden training-era strangers
                        m = m & R.holdout[None, :, None]
                    else:
                        m = m & (has > 0)[:, :, None]
                    num += float(pinball(q, y, m) * m.sum()); den += float(m.sum())
                tot[R.name] = num / max(den, 1)
        return tot

    for ep in range(a.epochs):
        model.train()
        plan = []
        for k, R in enumerate(regs):
            o = tr[rng.integers(a.stride)::a.stride].copy(); rng.shuffle(o)
            plan += [(k, o[i:i + a.batch]) for i in range(0, len(o) - a.batch + 1, a.batch)][:len(tr) // a.stride // a.batch]
        rng.shuffle(plan)
        run = 0.0
        for k, t in plan:
            R = regs[k]; t = torch.as_tensor(t)
            hide = None
            if a.unseen > 0:
                # hold-out stations are always hidden and never in the loss; additionally hide a random 15 %
                # of the remaining stations each batch so the model learns to fill in strangers from neighbours
                hide = (torch.rand(len(t), R.N) < 0.15) | R.holdout[None, :]
            x, anchor, has, age, wind, y, m = R.batch(t, hide)
            if a.unseen > 0:
                m = m & ~R.holdout[None, :, None]
            q, _ = model(x, R.static, anchor, has, age, R.g, wind, R.ahead(t, forecast=False))
            loss = pinball(q, y, m)
            opt.zero_grad(); loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sched.step(); step += 1; run += loss.item()
            if a.max_steps and step >= a.max_steps:
                print(f"smoke: {step} steps {time.time()-t0:.1f}s loss {run/step:.4f}"); return
        v = validate(); vm = float(np.mean(list(v.values())))
        hist.append(dict(epoch=ep + 1, train=run / len(plan), val=v, minutes=(time.time() - t0) / 60))
        print(a.tag, hist[-1], flush=True)
        if vm < best:
            best = vm; torch.save(model.state_dict(), RUNS / f"{a.tag}.pt")
    model.load_state_dict(torch.load(RUNS / f"{a.tag}.pt"))
    for R in regs:
        for split in {"all": (pre + "val", pre + "test"), "test": (pre + "test",), "none": ()}[a.preds]:
            p, _ = predict(model, R, origins(split), hide_holdout=a.unseen > 0)
            np.save(PRED / f"{R.name}_{split}_{a.tag}.npy", p.astype(np.float16))
            if "fwx" in inputs and split.endswith("test"):
                p, _ = predict(model, R, origins(split), hide_holdout=a.unseen > 0, forecast=False)
                np.save(PRED / f"{R.name}_{split}_{a.tag}_actualwx.npy", p.astype(np.float16))
    (RUNS / f"{a.tag}.json").write_text(json.dumps(dict(vars(a), params=n_par, history=hist, best_val=best,
        commit=git_commit(), train_minutes=(time.time() - t0) / 60,
        holdout={R.name: torch.where(R.holdout)[0].tolist() for R in regs} if a.unseen > 0 else None)))

if __name__ == "__main__":
    main()
