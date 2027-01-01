"""Render the tables in README.md and REPORT.md from results/*.json, between the
<!-- results:NAME:start --> / <!-- results:NAME:end --> markers. Nothing in those blocks is typed by hand."""
import json, re
from pathlib import Path

R = Path("results")
J = lambda n: json.loads((R / f"{n}.json").read_text(encoding="utf-8"))
HS = (1, 3, 6, 12, 24)
NAMES = [("plume", "Plume graph model"), ("lightgbm", "LightGBM (no graph)"), ("persistence", "Persistence"),
         ("seasonal_naive", "Seasonal naive"), ("cams", "CAMS via Open-Meteo")]
REG = (("europe", "Europe"), ("asia", "Asia"))


HAVE = lambda n: (R / f"{n}.json").exists()
NOT_RUN = "_Not run yet._"


def model_rows(t, metric="mae", names=NAMES, not_ranked=()):
    """One table of models by horizon; the best value in each column is bold (rows in not_ranked are shown
    but never bold, e.g. a model given the weather that happened, which no forecast can have)."""
    out = ["| Model | " + " | ".join(f"{h} h" for h in HS) + " | Skill vs persistence at 24 h |", "|---|" + "---:|" * (len(HS) + 1)]
    for k, name in names:
        if k not in t:
            continue
        cells = []
        for h in HS:
            best = min(t[j][metric][h - 1] for j, _ in names if j in t and j not in not_ranked)
            v = f"{t[k][metric][h-1]:.2f}"
            sd = t[k].get(f"{metric}_sd")
            if sd:
                v += f" ±{sd[h-1]:.2f}"
            cells.append(f"**{v}**" if t[k][metric][h - 1] == best else v)
        sk = "reference" if k == "persistence" else f"{t[k]['skill'][23]*100:+.1f}%"
        out.append(f"| {name} | " + " | ".join(cells) + f" | {sk if metric == 'mae' else ''} |")
    return out + [""]


def main_table(metric="mae"):
    m = J("main"); out = []
    for r, label in REG:
        out += [f"**{label}, second run** ({metric.upper()}, µg/m³, test period; chosen model: {m[r]['chosen'].replace('plume_', '').replace('_', '-')}; reanalysis weather)", ""]
        out += model_rows(m[r]["test"], metric)
    return "\n".join(out)


def winter_table():
    if not HAVE("winter"):
        return NOT_RUN
    w = J("winter"); out = []
    for r, label in REG:
        if w.get(r):
            out += [f"**{label}, second run** (MAE, µg/m³, December 2025 to February 2026; models trained on data to August 2025)", ""] + model_rows(w[r])
    return "\n".join(out) or NOT_RUN


# ---- third run (results/run3.json) ----

NAMES3 = [("plume", "Plume graph model"), ("plume_second_run_inputs", "Plume, second run's inputs"),
          ("lightgbm", "LightGBM (no graph, same inputs)"), ("persistence", "Persistence"),
          ("seasonal_naive", "Seasonal naive"), ("cams", "CAMS via Open-Meteo"),
          ("plume_with_actual_weather", "Plume given the weather that happened (not a forecast)")]
ACTUAL = ("plume_with_actual_weather",)
GROUP_TEXT = {"cal": "Local time of day and week for each hour ahead", "fwx": "Forecast weather for each hour ahead",
              "cams": "CAMS PM2.5, past 48 h and 7-day mean", "site": "Elevation, terrain, city size and distance",
              "events": "Public holidays and fireworks nights"}
PERIOD3 = {"test": "August to October 2026", "winter": "December 2025 to February 2026; models trained on data to August 2025"}
pc = lambda a, b: f"{(a / b - 1) * 100:+.1f}%"


def run3_selection():
    s = J("run3")["selection"]; v = s["validation_loss"]; ch = s["change_vs_reference"]
    out = ["| Input group | What it adds | Compared with | Validation loss | Change | Kept |", "|---|---|---|---:|---:|---|",
           f"| none | The second run's inputs | | {v['none']:.4f} | | |"]
    for g in ch:
        out.append(f"| {g} | {GROUP_TEXT.get(g, '')} | {'none' if g == 'cal' else 'cal'} | {v[g]:.4f} | {ch[g]*100:+.2f}% | {'yes' if g in s['kept'] else 'no'} |")
    out += ["", f"_Bar: {s['min_keep']*100:.1f}% lower validation loss (pinball, both regions, seed 0). Kept: {', '.join(s['kept']) or 'none'}._"]
    return "\n".join(out)


def run3_main(metric="mae"):
    d = J("run3"); out = []
    for r, label in REG:
        out += [f"**{label}** ({metric.upper()}, µg/m³, test period August to October 2026; shared model, inputs {' and '.join(d['selection']['kept'])}, forecast weather)", ""]
        out += model_rows(d[r]["test"], metric, NAMES3, ACTUAL)
    return "\n".join(out)


def run3_winter():
    d = J("run3"); out = []
    for r, label in REG:
        if d[r].get("winter"):
            out += [f"**{label}** (MAE, µg/m³, {PERIOD3['winter']}; forecast weather)", ""] + model_rows(d[r]["winter"], "mae", NAMES3, ACTUAL)
    return "\n".join(out) or NOT_RUN


def _overall_sets(d):
    """(label, period, scores) for every region, slice and period in run3.json."""
    for r, label in REG:
        for p in ("test", "winter"):
            if d[r].get(p):
                yield label, p, d[r][p]
    for s, v in d["asia"].get("slices", {}).items():
        for p in ("test", "winter"):
            if v.get(p):
                yield f"{s.capitalize()} ({v['stations']} stations)", p, v[p]
    for s, v in d["europe"].get("slices", {}).items():
        for p in ("test", "winter"):
            if v.get(p):
                yield f"Europe, {s} ({v['stations']} stations)", p, v[p]


def run3_overall():
    d = J("run3")
    out = ["| Stations | Period | Plume | LightGBM | Plume vs LightGBM | Plume, second run's inputs | Plume vs second run's inputs | Plume, weather that happened | Cost of forecast weather | Persistence |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for label, p, t in _overall_sets(d):
        pl = t["plume"]["mae_all"]; sd = t["plume"].get("mae_all_sd")
        sr = t.get("plume_second_run_inputs"); aw = t.get("plume_with_actual_weather")
        out.append(f"| {label} | {'Aug to Oct 2026' if p == 'test' else 'Dec 2025 to Feb 2026'} | {pl:.3f}" + (f" ±{sd:.3f}" if sd else "") +
                   f" | {t['lightgbm']['mae_all']:.3f} | {pc(pl, t['lightgbm']['mae_all'])} | " +
                   (f"{sr['mae_all']:.3f} | {pc(pl, sr['mae_all'])}" if sr else "not run | ") +
                   (f" | {aw['mae_all']:.3f} | {pc(pl, aw['mae_all'])}" if aw else " | | ") + f" | {t['persistence']['mae_all']:.3f} |")
    out += ["", "_Mean absolute error over all 24 horizons, µg/m³. Plume rows: mean of three seeds. \"Cost of forecast weather\": how much higher Plume's error is with the forecast weather than with the weather that happened. The winter test has no second-run-inputs model._"]
    return "\n".join(out)


def run3_india():
    x = J("run3")["asia"].get("slices", {}).get("india")
    if not x:
        return NOT_RUN
    out = []
    for k in ("test", "winter"):
        if x.get(k):
            out += [f"**India, {x['stations']} stations** (MAE, µg/m³, {PERIOD3[k]})", ""] + model_rows(x[k], "mae", NAMES3, ACTUAL)
    return "\n".join(out)


def run3_types():
    x = J("run3")["europe"].get("slices", {})
    out = ["| Station type | Stations | Period | Plume 1 h | Plume 24 h | LightGBM 24 h | Persistence 24 h | Plume, all horizons | LightGBM, all horizons |", "|---|---:|---|---:|---:|---:|---:|---:|---:|"]
    for name, v in x.items():
        for k, label in (("test", "Aug to Oct 2026"), ("winter", "Dec 2025 to Feb 2026")):
            t = v.get(k)
            if t:
                out.append(f"| {name.capitalize()} | {v['stations']} | {label} | {t['plume']['mae'][0]:.2f} | {t['plume']['mae'][23]:.2f} | {t['lightgbm']['mae'][23]:.2f} | "
                           f"{t['persistence']['mae'][23]:.2f} | {t['plume']['mae_all']:.3f} | {t['lightgbm']['mae_all']:.3f} |")
    return "\n".join(out)


EXT_SETS = (("europe", "test", "Europe, Aug to Oct 2026"), ("europe", "winter", "Europe, Dec 2025 to Feb 2026"),
            ("asia", "test", "Asia, Aug to Oct 2026"), ("asia", "winter", "Asia, Dec 2025 to Feb 2026"))
EXT_MODELS = [k for k, _ in NAMES3 if k != "seasonal_naive"]
SHORT = {"plume": "Plume", "plume_second_run_inputs": "Plume, second run's inputs", "lightgbm": "LightGBM", "persistence": "Persistence",
         "cams": "CAMS", "plume_with_actual_weather": "Plume, weather that happened"}


def _ext_sets(d):
    for r, p, label in EXT_SETS:
        if d[r]["extremes"].get(p):
            yield label, d[r]["extremes"][p]
    india = d["asia"]["extremes"].get("india", {})
    for p, label in (("test", "India, Aug to Oct 2026"), ("winter", "India, Dec 2025 to Feb 2026")):
        if india.get(p):
            yield label, india[p]


def run3_spikes():
    d = J("run3")
    out = ["| Stations and period | Spike hours above (µg/m³) | Forecast hours scored | " + " | ".join(SHORT[k] for k in EXT_MODELS) + " |", "|---|---:|---:|" + "---:|" * len(EXT_MODELS)]
    for label, e in _ext_sets(d):
        any_ = next(iter(e.values()))["spike"]
        ranked = [e[k]["spike"]["mae"] for k in EXT_MODELS if k in e and k not in ACTUAL]
        cell = lambda k: "" if k not in e else (f"**{e[k]['spike']['mae']:.2f}**" if k not in ACTUAL and e[k]["spike"]["mae"] == min(ranked) else f"{e[k]['spike']['mae']:.2f}")
        out.append(f"| {label} | {any_['threshold']:g} | {any_['hours']:,} | " + " | ".join(cell(k) for k in EXT_MODELS) + " |")
    out += ["", "_MAE in µg/m³ on spike hours: the 10% of measured hours with the highest PM2.5 in each set. Plume: mean over three seeds. Bold: lowest among forecasts (the weather-that-happened row is not a forecast)._"]
    return "\n".join(out)


def run3_warnings():
    d = J("run3"); out = []
    for label, e in _ext_sets(d):
        levels = list(next(iter(e.values()))["exceedance"].keys())
        ev = next(iter(e.values()))["exceedance"]
        out += [f"**{label}** (hours above: " + ", ".join(f"{l} µg/m³ {ev[l]['events']:,}" for l in levels) + ")", "",
                "| Model | " + " | ".join(f"> {l}: caught | > {l}: false | > {l}: CSI" for l in levels) + " |", "|---|" + "---:|" * (3 * len(levels))]
        for k in EXT_MODELS:
            if k not in e:
                continue
            cells = []
            for l in levels:
                x = e[k]["exceedance"][l]
                best = max(e[j]["exceedance"][l]["csi"] for j in EXT_MODELS if j in e and j not in ACTUAL)
                csi = f"{x['csi']:.3f}"
                cells += [f"{x['pod']*100:.1f}%", f"{x['far']*100:.1f}%", f"**{csi}**" if k not in ACTUAL and x["csi"] == best else csi]
            out.append(f"| {SHORT[k]} | " + " | ".join(cells) + " |")
        out.append("")
    out.append("_Caught: share of hours above the level that the P50 forecast put above it. False: share of the forecast's warnings that did not happen. CSI (critical success index): caught ÷ (caught + missed + false warnings), both mistakes in one number; bold is the best forecast. Plume: mean over three seeds._")
    return "\n".join(out)


def run3_events():
    d = J("run3"); cols = ["plume", "plume_second_run_inputs", "lightgbm", "persistence", "plume_with_actual_weather"]
    out = ["| Stations and period | Days | Forecast hours scored | " + " | ".join(SHORT[k] for k in cols) + " |", "|---|---|---:|" + "---:|" * len(cols)]
    for r, label in REG:
        for p, plabel in (("test", "Aug to Oct 2026"), ("wtest", "Dec 2025 to Feb 2026")):
            for kind, klabel in (("holidays", "Public holidays"), ("fireworks_nights", "Fireworks nights")):
                x = d[r]["events"].get(p, {}).get(kind)
                if x:
                    out.append(f"| {label}, {plabel} | {klabel} | {x['hours']:,} | " + " | ".join(f"{x[k]:.2f}" if k in x else "" for k in cols) + " |")
    out += ["", "_MAE in µg/m³ on the hours that fall on those days. The August to October test in Europe has no fireworks night in the list._"]
    return "\n".join(out)


def replay_table():
    x = J("replay_check")
    out = ["| Region | Forecast hours scored | Plume P50 | LightGBM | Persistence | Inside P10 to P90 |", "|---|---:|---:|---:|---:|---:|"]
    for r, label in REG:
        v = x[r]
        out.append(f"| {label} | {v['n']:,} | {v['mae_plume_p50']:.3f} | {v['mae_lightgbm']:.3f} | {v['mae_persistence']:.3f} | {v['coverage_p10_p90']*100:.1f}% |")
    out += ["", f"_The model in the app (third run, seed 0), over the replay: the last {x['replay_days']} days of the test period, a forecast every {x['issue_step_h']} hours. From `results/replay_check.json`._"]
    return "\n".join(out)


def india_table():
    x = J("slices").get("asia", {}).get("india") if HAVE("slices") else None
    if not x:
        return NOT_RUN
    out = []
    for k, label in (("test", "August to October 2026"), ("winter", "December 2025 to February 2026, models trained on data to August 2025")):
        if x.get(k):
            out += [f"**India, {x['stations']} stations, second run** (MAE, µg/m³, {label})", ""] + model_rows(x[k])
    return "\n".join(out) or NOT_RUN


def types_table():
    x = J("slices").get("europe") if HAVE("slices") else None
    if not x:
        return NOT_RUN
    out = ["| Station type | Stations | Period | Plume 1 h | Plume 24 h | LightGBM 24 h | Persistence 24 h | Plume skill at 24 h |", "|---|---:|---|---:|---:|---:|---:|---:|"]
    cell = lambda t, k, h: f"{t[k]['mae'][h-1]:.2f}" if k in t else ""
    for name, v in x.items():
        for k, label in (("test", "Aug to Oct 2026"), ("winter", "Dec 2025 to Feb 2026")):
            t = v.get(k)
            if t:
                out.append(f"| {name.capitalize()} | {v['stations']} | {label} | {cell(t, 'plume', 1)} | {cell(t, 'plume', 24)} | {cell(t, 'lightgbm', 24)} | "
                           f"{cell(t, 'persistence', 24)} | " + (f"{t['plume']['skill'][23]*100:+.1f}%" if "plume" in t else "") + " |")
    return "\n".join(out)


def ablation_table():
    a = J("ablation"); g = J("graph"); out = []
    out += ["| Region | Variant | Seeds | Mean MAE over 24 horizons | 1 h | 6 h | 24 h | vs no graph |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r, label in REG:
        t = a[r]["test"]
        for k, name in (("none", "No graph"), ("dist", "Distance-only edges"), ("wind", "Wind-aware edges")):
            x = t.get(k)
            if not x:
                continue
            rel = "reference" if k == "none" or not t.get("none") else f"{(x['mae_all']/t['none']['mae_all']-1)*100:+.2f}%"
            out.append(f"| {label} (median edge {g[r]['median_edge_km']:.0f} km) | {name} | {x['seeds']} | {x['mae_all']:.3f} ±{x['mae_all_sd']:.3f} | "
                       + " | ".join(f"{x['mae'][h-1]:.2f} ±{x['mae_sd'][h-1]:.2f}" for h in (1, 6, 24)) + f" | {rel} |")
    return "\n".join(out)


def calibration_table():
    c = J("calibration"); out = ["| Region | " + " | ".join(f"{h} h" for h in HS) + " | Mean over 24 h | Below P10 | Above P90 |", "|---|" + "---:|" * (len(HS) + 3)]
    for r, label in REG:
        if r not in c:
            continue
        x = c[r]; cov = x["coverage_p10_p90"]["mean"]; mean = lambda a: sum(a) / len(a)
        out.append(f"| {label} | " + " | ".join(f"{cov[h-1]*100:.1f}%" for h in HS) + f" | {mean(cov)*100:.1f}% | {mean(x['share_below_p10']['mean'])*100:.1f}% | {(1-mean(x['share_below_p90']['mean']))*100:.1f}% |")
    return "\n".join(out)


def unseen_table():
    u = J("unseen"); out = ["| Region | Method | " + " | ".join(f"{h} h" for h in HS) + " |", "|---|---|" + "---:|" * len(HS)]
    any_ = False
    for r, label in REG:
        if r not in u:
            continue
        any_ = True
        for k, name in (("graph_model_masked", "Graph model, own history masked"), ("idw_of_neighbour_last_obs", "Inverse-distance of neighbours' last values"),
                        ("idw_of_neighbour_forecasts", "Inverse-distance of neighbours' forecasts")):
            if k in u[r]:
                out.append(f"| {label} ({u[r]['held_out']} held out) | {name} | " + " | ".join(f"{u[r][k]['mae'][h-1]:.2f}" for h in HS) + " |")
    return "\n".join(out) if any_ else "_Not run._"


def quality_table():
    q = J("data_quality"); rows = [("Candidates downloaded", "candidates_downloaded"), ("PM2.5 rows read", "rows_pm25"), ("Negative rows dropped", "dropped_negative_rows"),
        ("Rows above 2,000 µg/m³ dropped", "dropped_over_2000_rows"), ("Flat-lined hours removed (run of 12 h or more)", "removed_flatline_hours"),
        ("Single-hour spikes removed", "removed_spike_hours"), ("Candidates at 80% coverage or better", "candidates_ge_80"),
        ("Coverage threshold used", "coverage_threshold"), ("Candidates passing", "candidates_ge_threshold"), ("Stations selected", "stations"),
        ("Median coverage of selected stations", "median_station_coverage"), ("Station-hours", "station_hours"), ("Observed", "observed_hours"),
        ("Filled by interpolation (gap of 3 h or less)", "interpolated_short_gap_hours"), ("Missing, masked in the loss", "missing_hours"), ("Names romanised", "transliterated_names")]
    # a run that restored the data stage from a checkpoint has no download and cleaning counts (see data_quality.json)
    f = lambda v: "not recorded" if v is None else f"{v:,}" if isinstance(v, int) else (f"{v*100:.1f}%" if v <= 1 else f"{v:,.0f}")
    out = ["| | Europe | Asia |", "|---|---:|---:|"] + [f"| {n} | {f(q['europe'].get(k))} | {f(q['asia'].get(k))} |" for n, k in rows]
    src = lambda r: ", ".join(f"{'EEA' if s == 'eea' else 'OpenAQ'} {n}" for s, n in q[r].get("stations_by_source", {}).items())
    out.append(f"| Stations by source | {src('europe')} | {src('asia')} |")
    if q.get("note"):
        out += ["", f"_{q['note']}_"]
    for r, label in REG:
        if "per_country_candidates" in q[r]:
            out += ["", f"**{label}: coverage by country** (candidates downloaded / at 80% or better / at 70% or better / selected)", "",
                    "| Country | Downloaded | ≥80% | ≥70% | Selected |", "|---|---:|---:|---:|---:|"]
            for c, v in q[r]["per_country_candidates"].items():
                out.append(f"| {c} | {v['downloaded']} | {v['ge80']} | {v['ge70']} | {q[r]['per_country'].get(c, 0)} |")
        else:
            out += ["", f"**{label}: stations by country.** " + ", ".join(f"{c} {n}" for c, n in q[r]["per_country"].items()) + "."]
    return "\n".join(out)


BLOCKS = {"main": lambda: main_table("mae"), "rmse": lambda: main_table("rmse"), "ablation": ablation_table,
          "calibration": calibration_table, "unseen": unseen_table, "quality": quality_table,
          "winter": winter_table, "india": india_table, "types": types_table,
          "run3_selection": run3_selection, "run3_main": lambda: run3_main("mae"), "run3_rmse": lambda: run3_main("rmse"),
          "run3_winter": run3_winter, "run3_overall": run3_overall, "run3_india": run3_india, "run3_types": run3_types,
          "run3_spikes": run3_spikes, "run3_warnings": run3_warnings, "run3_events": run3_events, "replay": replay_table}


def main():
    for f in ("README.md", "REPORT.md"):
        p = Path(f)
        if not p.exists():
            continue
        s = p.read_text(encoding="utf-8")
        for name, fn in BLOCKS.items():
            pat = re.compile(rf"(<!-- results:{name}:start -->).*?(<!-- results:{name}:end -->)", re.S)
            if pat.search(s):
                s = pat.sub(lambda m: f"{m.group(1)}\n{fn()}\n{m.group(2)}", s)
        p.write_text(s, encoding="utf-8", newline="\n")
        print("updated", f)

if __name__ == "__main__":
    main()
