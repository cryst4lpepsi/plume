"""Run the whole training suite, 4 jobs at a time, skipping anything already finished.
Safe to re-launch after an interruption: python -m plume.queue [--run 3]

Second run (default): the baselines and a small set of tuning runs start first. Once the tuning runs have
finished, one setting is picked for both regions on validation loss and every remaining run uses it.

Third run (--run 3, DECISIONS.md "Third run"): which optional input groups to keep is decided first, by short
runs of the shared model that each add one group, scored on validation with the archived forecast weather.
A group stays if it lowers validation loss by at least MIN_KEEP. Then the chosen inputs are trained with three
seeds (main and winter), the second run's inputs again with three seeds on the same data, and LightGBM with
the chosen inputs."""
import argparse, json, subprocess, sys, time
from pathlib import Path

R = {"eu": "europe", "as": "asia"}
RUNS = Path("data/runs")
TUNING = RUNS / "tuning.json"
# settings tried, each changing one thing from the base model (hidden 64, 2 layers, 6 epochs)
TUNE = {"base": [], "h128": ["--hidden", "128"], "l3": ["--layers", "3"], "e10": ["--epochs", "10"]}
MIN_GAIN = 0.01   # a costlier setting has to beat the base by this share of validation loss to be used


def job(tag, *args):
    return (tag, ["plume.train", "--tag", tag, *args], RUNS / f"{tag}.json")


def tune_jobs():
    """One short run per setting and region: wind edges, every 12th origin, no predictions kept."""
    return [job(f"{r}_tune_{k}", "--regions", R[r], "--mode", "wind", "--seed", "0", "--stride", "12", "--preds", "none", *extra)
            for k, extra in TUNE.items() for r in R]


def pick(scores):
    """scores: {setting: [best validation loss per region]}. The lowest mean wins, but only if it beats the
    base setting by MIN_GAIN; otherwise the base stays."""
    mean = {k: sum(v) / len(v) for k, v in scores.items()}
    best = min(mean, key=mean.get)
    return best if mean[best] < mean["base"] * (1 - MIN_GAIN) else "base"


def choose():
    scores = {k: [json.loads((RUNS / f"{r}_tune_{k}.json").read_text())["best_val"] for r in R] for k in TUNE}
    out = {"chosen": pick(scores), "min_gain": MIN_GAIN, "selected_on": "mean validation pinball loss over both regions",
           "settings": {k: {"args": TUNE[k], "val_loss": dict(zip(R.values(), v)), "mean": sum(v) / len(v)} for k, v in scores.items()}}
    TUNING.write_text(json.dumps(out))
    print("tuning: chosen", out["chosen"], {k: round(v["mean"], 4) for k, v in out["settings"].items()}, flush=True)
    return out["chosen"]


def final_jobs(extra):
    j = []
    def run(tag, *args):
        j.append(job(tag, *args, *extra))
    for r in R:
        run(f"{r}_wind_s0", "--regions", R[r], "--mode", "wind", "--seed", "0")
    run("sh_wind_s0", "--regions", "europe", "asia", "--mode", "wind", "--seed", "0")
    for r in R:   # second evaluation: trained on data to August 2025, tested on the following winter
        run(f"{r}_winter_s0", "--regions", R[r], "--mode", "wind", "--seed", "0", "--scheme", "winter")
    for mode in ("none", "dist"):
        for r in R:
            run(f"{r}_{mode}_s0", "--regions", R[r], "--mode", mode, "--seed", "0", "--preds", "test")
    for s in ("1", "2"):
        for r in R:
            run(f"{r}_wind_s{s}", "--regions", R[r], "--mode", "wind", "--seed", s)
            run(f"{r}_winter_s{s}", "--regions", R[r], "--mode", "wind", "--seed", s, "--scheme", "winter")
            for mode in ("none", "dist"):
                run(f"{r}_{mode}_s{s}", "--regions", R[r], "--mode", mode, "--seed", s, "--preds", "test")
    for s in ("1", "2"):
        run(f"sh_wind_s{s}", "--regions", "europe", "asia", "--mode", "wind", "--seed", s)
    for r in R:
        run(f"{r}_unseen_s0", "--regions", R[r], "--mode", "wind", "--seed", "0", "--unseen", "0.15", "--preds", "test")
    return j


# ---- third run -------------------------------------------------------------------------------------------
SELECT = RUNS / "inputs.json"
MIN_KEEP = 0.005     # a group must lower validation loss by this share to be kept (seed noise in run two: ~0.3%)
EXTRA = ("fwx", "cams", "site", "events")
E10 = ["--epochs", "10"]   # the second run's tuned setting


def arm_jobs():
    """Short selection runs of the shared model: none (the second run's inputs), cal, and cal plus each group."""
    arms = {"none": "", "cal": "cal", **{g: f"cal,{g}" for g in EXTRA}}
    return [job(f"r3_arm_{k}", "--regions", "europe", "asia", "--mode", "wind", "--seed", "0", "--stride", "12",
                "--preds", "none", "--inputs", v, *E10) for k, v in arms.items()]


def select_inputs():
    """Apply the rule to the finished arms and write data/runs/inputs.json. Returns the kept groups."""
    val = {j[0].removeprefix("r3_arm_"): json.loads(j[2].read_text())["best_val"] for j in arm_jobs()}
    keep_cal = val["cal"] < val["none"] * (1 - MIN_KEEP)
    kept = (["cal"] if keep_cal else []) + [g for g in EXTRA if val[g] < val["cal"] * (1 - MIN_KEEP)]
    out = {"kept": kept, "min_keep": MIN_KEEP, "validation_loss": val,
           "rule": "cal is kept if it beats none; each other group if cal plus it beats cal; by MIN_KEEP of validation loss",
           "change_vs_reference": {"cal": val["cal"] / val["none"] - 1, **{g: val[g] / val["cal"] - 1 for g in EXTRA}}}
    SELECT.write_text(json.dumps(out, indent=1))
    print("inputs kept:", kept, {k: round(v, 4) for k, v in val.items()}, flush=True)
    return kept


def final3_jobs(kept):
    inp = ",".join(kept)
    j = []
    for s in ("0", "1", "2"):
        j.append(job(f"r3_sh_s{s}", "--regions", "europe", "asia", "--mode", "wind", "--seed", s, "--inputs", inp, *E10))
        j.append(job(f"r3_shw_s{s}", "--regions", "europe", "asia", "--mode", "wind", "--seed", s, "--scheme", "winter", "--inputs", inp, *E10))
        j.append(job(f"r3_ref_s{s}", "--regions", "europe", "asia", "--mode", "wind", "--seed", s, "--preds", "test", *E10))
    # its own marker: results/baselines.json from the second run is in the repository and would count as done
    j.append(("baselines", ["plume.baselines", "--inputs", inp], RUNS / "baselines_r3.done"))
    return j


def run_jobs(todo, slots, more=lambda: []):
    """Run jobs `slots` at a time; `more()` is asked for new jobs whenever nothing is pending."""
    live = []
    while True:
        live = [(t, p) for t, p in live if p.poll() is None]
        if not todo and not live:
            todo = more()
            if not todo:
                break
        while todo and len(live) < slots:
            tag, cmd, _ = todo.pop(0)
            log = open(f"data/logs/{tag}.log", "w")
            live.append((tag, subprocess.Popen([sys.executable, "-m", *cmd], stdout=log, stderr=subprocess.STDOUT)))
            print(time.strftime("%H:%M:%S"), "start", tag, flush=True)
        time.sleep(10)


def main3(slots=4):
    pending = lambda jobs: [x for x in jobs if not x[2].exists()]
    stage = {"done": False}

    def more():
        if stage["done"]:
            return []
        if pending(arm_jobs()):
            sys.exit("a selection run failed; see data/logs/r3_arm_*.log")
        kept = json.loads(SELECT.read_text())["kept"] if SELECT.exists() else select_inputs()
        stage["done"] = True
        return pending(final3_jobs(kept))

    first = pending(arm_jobs())
    print(len(first), "selection runs to go", flush=True)
    run_jobs(first, slots, more)
    left = pending(final3_jobs(json.loads(SELECT.read_text())["kept"])) if SELECT.exists() else ["?"]
    if left:
        sys.exit(f"{len(left)} jobs did not finish; see data/logs/")
    print("queue finished", flush=True)


def main(slots=4):
    RUNS.mkdir(parents=True, exist_ok=True); Path("data/logs").mkdir(parents=True, exist_ok=True)
    pending = lambda jobs: [x for x in jobs if not x[2].exists()]
    todo = pending([("baselines", ["plume.baselines"], Path("results/baselines.json"))])
    chosen = json.loads(TUNING.read_text())["chosen"] if TUNING.exists() else None
    todo += pending(final_jobs(TUNE[chosen])) if chosen else pending(tune_jobs())
    print(len(todo), "jobs to run" + ("" if chosen else " before the tuned suite"), flush=True)
    live = []
    while todo or live or chosen is None:
        live = [(t, p) for t, p in live if p.poll() is None]
        if chosen is None and not pending(tune_jobs()):
            chosen = choose()
            todo += pending(final_jobs(TUNE[chosen]))
        elif chosen is None and not todo and not live:
            sys.exit("a tuning run failed; see data/logs/*_tune_*.log")
        while todo and len(live) < slots:
            tag, cmd, _ = todo.pop(0)
            log = open(f"data/logs/{tag}.log", "w")
            live.append((tag, subprocess.Popen([sys.executable, "-m", *cmd], stdout=log, stderr=subprocess.STDOUT)))
            print(time.strftime("%H:%M:%S"), "start", tag, flush=True)
        time.sleep(10)
    print("queue finished", flush=True)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--run", type=int, default=2)
    RUNS.mkdir(parents=True, exist_ok=True); Path("data/logs").mkdir(parents=True, exist_ok=True)
    main3() if ap.parse_args().run == 3 else main()
