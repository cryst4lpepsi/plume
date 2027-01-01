# Plume

[![CI](https://github.com/cryst4lpepsi/plume/actions/workflows/ci.yml/badge.svg)](https://github.com/cryst4lpepsi/plume/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

PM2.5 across Europe and Asia, forecast 24 hours ahead by a graph of monitoring stations.

**[Open the live app](https://cryst4lpepsi.github.io/plume/)** (best on a desktop browser with WebGL).

Air-quality stations are nodes. Edges join neighbours and carry how strongly the wind blows from one to the
other. A small spatiotemporal graph network forecasts hourly PM2.5 for the next 24 hours at every station,
with a P10 to P90 range. The same forecasts are shown two ways:

- **Globe**: a 3D Earth with an atmosphere that glows faint green where the air is clean and thickens into
  amber and ember haze where it is not.
- **Terminal**: a dense, keyboard-first layout that treats cities like tickers, with a scoreboard of the
  model against its baselines.

A **Methods** page reports how good the model is, region by region, including where it loses, and a
**Live** page shows today's forecast and how the live forecasts have scored since they started.

Globe and Terminal replay a **held-out test period** (September and October 2026) with the third run's model, and switch to **Live**
to show forecasts from today's readings, issued every 6 hours by the released models (see Live forecasts below). The replay covers 724 stations in Europe (646 from the European Environment Agency, 78 from OpenAQ) and 423 in Asia.

![Globe](docs/screenshots/globe-observed-1440.png)

![Terminal](docs/screenshots/terminal-1440.png)

The Globe in Live mode, with today's forecast, and the Live page with its scores against persistence and CAMS:

![Globe, live](docs/screenshots/globe-live-1440.png)

![Live page](docs/screenshots/live-top-1440.png)

## Results

Every number here is written by `ml/tools/report_tables.py` from `results/*.json`; these are the third run's
(`results/run3.json`). All models are scored on the same forecasts: every hourly origin in August to October
2026, every station that reported in the previous 48 hours, every horizon whose target hour was really
measured. The graph model and LightGBM see the weather as it was forecast before each issue, never the
weather that happened. The graph model's rows are the mean and standard deviation of three seeds. Bold marks
the lowest error among the forecasts in a column.

**Headline, stated plainly.** Two new inputs passed a selection rule fixed before training: the weather
forecast for each hour ahead, and CAMS PM2.5. With them the graph model's mean absolute error over all 24
horizons is 2.462 µg/m³ in Europe and 4.344 in Asia, 4.5% and 1.3% lower than the same model on the second
run's inputs. Its margin over LightGBM, which sees no neighbours but gets the same inputs, is 3.8% in both
regions, no larger than in the second run: the new inputs help LightGBM about as much. LightGBM is level at
1 h, and in Europe the gap at 24 h is 1.0%. In winter the margin is 2.5% in Europe and 4.0% in Asia, and the
graph model is now ahead at Indian stations in winter (5.5%). Forecast-weather errors cost 0.6% to 1.4%
against the weather that happened. Warnings of hours above 75 µg/m³ remain weak. Details and caveats are in
[REPORT.md](REPORT.md).

<!-- results:run3_main:start -->
**Europe** (MAE, µg/m³, test period August to October 2026; shared model, inputs fwx and cams, forecast weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 1.34 ±0.00 | **1.97 ±0.01** | **2.30 ±0.01** | **2.57 ±0.01** | **2.80 ±0.01** | +23.7% |
| Plume, second run's inputs | 1.35 ±0.00 | 2.01 ±0.00 | 2.37 ±0.00 | 2.69 ±0.00 | 2.99 ±0.01 | +18.4% |
| LightGBM (no graph, same inputs) | **1.33** | 2.06 | 2.42 | 2.67 | 2.82 | +22.9% |
| Persistence | 1.47 | 2.54 | 3.31 | 3.78 | 3.66 | reference |
| Seasonal naive | 3.61 | 3.64 | 3.65 | 3.66 | 3.66 | +0.0% |
| CAMS via Open-Meteo | 3.58 | 3.58 | 3.58 | 3.59 | 3.59 | +2.1% |
| Plume given the weather that happened (not a forecast) | 1.34 ±0.00 | 1.96 ±0.01 | 2.29 ±0.01 | 2.55 ±0.01 | 2.77 ±0.01 | +24.4% |

**Asia** (MAE, µg/m³, test period August to October 2026; shared model, inputs fwx and cams, forecast weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 2.44 ±0.01 | **3.51 ±0.02** | **4.07 ±0.03** | **4.52 ±0.02** | **4.94 ±0.02** | +17.3% |
| Plume, second run's inputs | **2.43 ±0.01** | 3.52 ±0.01 | 4.08 ±0.01 | 4.57 ±0.01 | 5.05 ±0.01 | +15.4% |
| LightGBM (no graph, same inputs) | 2.44 | 3.65 | 4.24 | 4.68 | 5.12 | +14.4% |
| Persistence | 2.63 | 4.28 | 5.36 | 5.95 | 5.98 | reference |
| Seasonal naive | 5.76 | 5.85 | 5.91 | 5.94 | 5.98 | +0.0% |
| CAMS via Open-Meteo | 9.47 | 9.47 | 9.47 | 9.47 | 9.46 | -58.4% |
| Plume given the weather that happened (not a forecast) | 2.43 ±0.01 | 3.51 ±0.02 | 4.06 ±0.03 | 4.49 ±0.02 | 4.88 ±0.02 | +18.3% |

<!-- results:run3_main:end -->

How to read this:

- **The honest test of the graph is the LightGBM row**: same inputs, no neighbours.
- **The second-run-inputs row** is the same graph model trained again on the second run's inputs, on the same
  data; the difference is what the new inputs are worth.
- **The last row is not a forecast.** It is the same model given the weather that happened, an upper bound
  that shows what forecast-weather errors cost.
- **CAMS is not a fair 24-hour comparison.** The series Open-Meteo stores is stitched from recent forecast
  runs, so each value was made a few hours ahead. Its row is flat across horizons for that reason. Europe
  uses CAMS Europe (0.1°); Asia uses CAMS global (0.4°, 3-hourly, interpolated to hourly by Open-Meteo).
  Skill against CAMS in the two regions is not like for like.
- The main test period has no winter in it; the winter test below covers that.

### All horizons, all test sets

<!-- results:run3_overall:start -->
| Stations | Period | Plume | LightGBM | Plume vs LightGBM | Plume, second run's inputs | Plume vs second run's inputs | Plume, weather that happened | Cost of forecast weather | Persistence |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Europe | Aug to Oct 2026 | 2.462 ±0.007 | 2.559 | -3.8% | 2.578 | -4.5% | 2.444 | +0.7% | 3.486 |
| Europe | Dec 2025 to Feb 2026 | 5.488 ±0.014 | 5.627 | -2.5% | not run |  | 5.412 | +1.4% | 7.328 |
| Asia | Aug to Oct 2026 | 4.344 ±0.020 | 4.515 | -3.8% | 4.401 | -1.3% | 4.317 | +0.6% | 5.645 |
| Asia | Dec 2025 to Feb 2026 | 6.984 ±0.035 | 7.276 | -4.0% | not run |  | 6.925 | +0.9% | 9.616 |
| India (59 stations) | Aug to Oct 2026 | 7.493 ±0.007 | 7.649 | -2.0% | 7.617 | -1.6% | 7.465 | +0.4% | 9.965 |
| India (59 stations) | Dec 2025 to Feb 2026 | 16.674 ±0.102 | 17.648 | -5.5% | not run |  | 16.577 | +0.6% | 23.548 |
| Europe, background (435 stations) | Aug to Oct 2026 | 2.339 ±0.005 | 2.446 | -4.4% | 2.457 | -4.8% | 2.324 | +0.6% | 3.334 |
| Europe, background (435 stations) | Dec 2025 to Feb 2026 | 5.201 ±0.015 | 5.349 | -2.8% | not run |  | 5.129 | +1.4% | 6.923 |
| Europe, traffic (154 stations) | Aug to Oct 2026 | 2.589 ±0.010 | 2.690 | -3.8% | 2.717 | -4.7% | 2.560 | +1.1% | 3.710 |
| Europe, traffic (154 stations) | Dec 2025 to Feb 2026 | 5.856 ±0.017 | 6.019 | -2.7% | not run |  | 5.752 | +1.8% | 7.924 |
| Europe, industrial (57 stations) | Aug to Oct 2026 | 2.567 ±0.007 | 2.651 | -3.1% | 2.653 | -3.2% | 2.552 | +0.6% | 3.543 |
| Europe, industrial (57 stations) | Dec 2025 to Feb 2026 | 4.573 ±0.004 | 4.724 | -3.2% | not run |  | 4.510 | +1.4% | 6.339 |

_Mean absolute error over all 24 horizons, µg/m³. Plume rows: mean of three seeds. "Cost of forecast weather": how much higher Plume's error is with the forecast weather than with the weather that happened. The winter test has no second-run-inputs model._
<!-- results:run3_overall:end -->

### Winter (December 2025 to February 2026)

Models trained only on data to August 2025, so they never saw this winter. Not comparable with the main
table: the training period is eight months shorter.

<!-- results:run3_winter:start -->
**Europe** (MAE, µg/m³, December 2025 to February 2026; models trained on data to August 2025; forecast weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | **2.52 ±0.00** | **4.01 ±0.01** | **4.97 ±0.02** | **5.80 ±0.02** | **6.48 ±0.01** | +22.1% |
| LightGBM (no graph, same inputs) | 2.52 | 4.12 | 5.16 | 5.93 | 6.53 | +21.5% |
| Persistence | 2.69 | 4.83 | 6.60 | 7.97 | 8.32 | reference |
| Seasonal naive | 8.24 | 8.27 | 8.29 | 8.31 | 8.32 | +0.0% |
| CAMS via Open-Meteo | 7.98 | 7.98 | 7.98 | 7.97 | 7.97 | +4.2% |
| Plume given the weather that happened (not a forecast) | 2.51 ±0.00 | 3.98 ±0.01 | 4.92 ±0.01 | 5.72 ±0.02 | 6.35 ±0.01 | +23.6% |

**Asia** (MAE, µg/m³, December 2025 to February 2026; models trained on data to August 2025; forecast weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | **3.43 ±0.01** | **5.40 ±0.02** | **6.53 ±0.06** | **7.39 ±0.03** | **7.93 ±0.01** | +20.4% |
| LightGBM (no graph, same inputs) | 3.45 | 5.66 | 6.99 | 7.65 | 8.09 | +18.9% |
| Persistence | 3.75 | 6.82 | 9.14 | 10.22 | 9.97 | reference |
| Seasonal naive | 9.76 | 9.86 | 9.93 | 9.97 | 9.97 | +0.0% |
| CAMS via Open-Meteo | 13.31 | 13.30 | 13.29 | 13.26 | 13.22 | -32.6% |
| Plume given the weather that happened (not a forecast) | 3.42 ±0.01 | 5.39 ±0.03 | 6.49 ±0.06 | 7.31 ±0.03 | 7.85 ±0.00 | +21.3% |

<!-- results:run3_winter:end -->

### Which inputs were kept

<!-- results:run3_selection:start -->
| Input group | What it adds | Compared with | Validation loss | Change | Kept |
|---|---|---|---:|---:|---|
| none | The second run's inputs | | 0.3273 | | |
| cal | Local time of day and week for each hour ahead | none | 0.3258 | -0.46% | no |
| fwx | Forecast weather for each hour ahead | cal | 0.3193 | -1.99% | yes |
| cams | CAMS PM2.5, past 48 h and 7-day mean | cal | 0.3237 | -0.66% | yes |
| site | Elevation, terrain, city size and distance | cal | 0.3250 | -0.26% | no |
| events | Public holidays and fireworks nights | cal | 0.3259 | +0.02% | no |

_Bar: 0.5% lower validation loss (pinball, both regions, seed 0). Kept: fwx, cams._
<!-- results:run3_selection:end -->

### Does the wind-aware graph help? (second run, not repeated)

<!-- results:ablation:start -->
| Region | Variant | Seeds | Mean MAE over 24 horizons | 1 h | 6 h | 24 h | vs no graph |
|---|---|---:|---:|---:|---:|---:|---:|
| Europe (median edge 74 km) | No graph | 3 | 2.700 ±0.003 | 1.39 ±0.00 | 2.54 ±0.01 | 3.07 ±0.00 | reference |
| Europe (median edge 74 km) | Distance-only edges | 3 | 2.599 ±0.001 | 1.36 ±0.00 | 2.41 ±0.00 | 2.99 ±0.00 | -3.76% |
| Europe (median edge 74 km) | Wind-aware edges | 3 | 2.600 ±0.005 | 1.36 ±0.00 | 2.41 ±0.01 | 3.00 ±0.01 | -3.70% |
| Asia (median edge 82 km) | No graph | 3 | 4.576 ±0.008 | 2.50 ±0.01 | 4.28 ±0.01 | 5.21 ±0.00 | reference |
| Asia (median edge 82 km) | Distance-only edges | 3 | 4.440 ±0.007 | 2.45 ±0.00 | 4.13 ±0.01 | 5.07 ±0.00 | -2.97% |
| Asia (median edge 82 km) | Wind-aware edges | 3 | 4.434 ±0.010 | 2.45 ±0.00 | 4.12 ±0.01 | 5.07 ±0.01 | -3.10% |
<!-- results:ablation:end -->

The interpretation, with its caveats, is in [REPORT.md](REPORT.md#ablation-does-the-wind-aware-graph-help).

### Calibration (share of measurements inside P10 to P90; target 80%)

The model in the app, over the replay. Per-horizon calibration over the whole test period was measured for
the second run only (in [REPORT.md](REPORT.md#calibration-second-run)).

<!-- results:replay:start -->
| Region | Forecast hours scored | Plume P50 | LightGBM | Persistence | Inside P10 to P90 |
|---|---:|---:|---:|---:|---:|
| Europe | 3,575,585 | 2.565 | 2.647 | 3.608 | 80.6% |
| Asia | 1,998,377 | 4.734 | 4.777 | 6.169 | 79.1% |

_The model in the app (third run, seed 0), over the replay: the last 56 days of the test period, a forecast every 6 hours. From `results/replay_check.json`._
<!-- results:replay:end -->

## Run it

Requirements: Python 3.11+, Node 20+, about 30 GB of free disk for the data stage. No GPU. No API keys are needed; an optional free NASA key adds the fire inputs.

The full suite takes about 30 CPU-hours. The published numbers were produced on Kaggle's free CPU sessions
with [`notebooks/plume_kaggle.ipynb`](notebooks/plume_kaggle.ipynb), which runs the same `make` targets and
checkpoints to private datasets so a run resumes across Kaggle's 12-hour session limit.

```bash
make setup     # Python venv and web dependencies
make data      # download OpenAQ, EEA, ERA5, CAMS and fire extracts; clean; choose stations (about 1 h, network-bound)
make train     # baselines, tuning runs, then all graph-model runs (several hours on 4 CPU cores; safe to re-run after an interruption)
make eval      # re-score everything, rewrite results/*.json, re-export the app data, verify it, refresh the tables
make web       # dev server on http://localhost:5173
make build     # static site in web/dist
make test      # unit tests for the cleaning rules, station selection, graph and metrics
```

`make eval` is the one command that reproduces every number in the app and in this file from saved
predictions. `make check` reloads the shipped binary files and confirms they reproduce
`results/replay_check.json`.

The app data in `web/public/data/` (about 44 MB) is committed, so `make setup && make web` shows the app
without running the pipeline.

### Forecast one station

The bundles from the published run are attached to the
[v2.0 release](https://github.com/cryst4lpepsi/plume/releases/tag/v2.0); download them into `data/bundle/`.
`make bundle` builds them from your own run. It packs the reported model with everything it needs into `data/bundle/plume-{europe,asia}.npz`:
the trained weights, the station graph, and the model inputs for the replay window (the last 56 days of the
test period). With a bundle, one station's forecast needs no data download:

```bash
PYTHONPATH=ml python -m plume.predict data/bundle/plume-asia.npz --list Kanpur
PYTHONPATH=ml python -m plume.predict data/bundle/plume-asia.npz --station Kanpur --at 2026-10-20T06
```

It prints the 24 hourly forecasts (P10, P50, P90) issued at that hour beside what was measured. The whole
graph is run, because a station's forecast depends on its neighbours. Needs PyTorch (CPU is enough).

### Live forecasts

`.github/workflows/live.yml` runs every 6 hours, three hours after each issue time (00, 06, 12, 18 UTC), tried twice an hour so a run GitHub drops is made up. It fetches the last 72 hours of readings
(OpenAQ and the EEA's up-to-date feed), weather (ECMWF IFS and GFS via Open-Meteo) and fires (NASA FIRMS),
issues a forecast with the v2.0 models, and scores the forecasts issued 24 and 48 hours earlier against
what was measured. Results go to the [`live` branch](https://github.com/cryst4lpepsi/plume/tree/live). To run
it by hand, with `OPENAQ_API_KEY` and `FIRMS_MAP_KEY` set:

```bash
PYTHONPATH=ml python -m plume.live --bundles data/bundle --out live
```

The models were trained on ERA5 weather, which arrives five days late; DECISIONS.md has what the swap to
forecast-model weather costs (under 0.5%).

### Third run on Kaggle

`notebooks/plume_kaggle.ipynb` runs the third run (DECISIONS.md, "Third run"): new input groups, each kept
only if it earns its place on validation, with validation and test on archived weather forecasts.

1. Fetch the archived forecasts once on your own computer; the free API limit makes this take a few days, and
   it resumes where it stopped:
   ```bash
   PYTHONPATH=ml python -m plume_data.fcwx --bundles data/bundle
   ```
2. Zip `data/fcwx/d1_*.npy`, `d2_*.npy` and `cells.json`, and upload them to Kaggle as a private dataset
   named `plume-fcwx`.
3. In the notebook: attach `plume-fcwx`, add the secrets `KAGGLE_USERNAME`, `KAGGLE_KEY` and `FIRMS_MAP_KEY`,
   then Save Version, Save & Run All. It takes two sessions and continues from its checkpoints. The output
   shows the forecast-weather check, the inputs the selection kept, and a summary of the results; the full
   results are in `results/run3.json` inside `plume_results.zip`.

## Layout

```
ml/plume_data/   discovery, download, cleaning, station selection, ERA5/CAMS extraction
ml/plume/        tensors and graphs, baselines, model, training, evaluation, export
ml/tools/       colour-vision and contrast checks, table rendering
ml/tests/       unit tests for cleaning, station selection, graph and metrics
qa/             screenshot, command-bar and frame-rate scripts (Playwright; need `make web` running)
results/        every metric as JSON, each with the script and commit that wrote it
web/            Vite + React + TypeScript + three.js app
docs/           screenshots, font test shots
```

## Data and attribution

- **Observations:** [OpenAQ](https://openaq.org), open-data archive on AWS. OpenAQ aggregates measurements
  from many government and research providers, each under its own licence; check the provider's terms before
  reusing station data.
- **European observations:** [European Environment Agency](https://www.eea.europa.eu/en/datahub),
  Air Quality Download Service, hourly data reported by member countries (E1a and E2a).
- **Fires:** NASA [FIRMS](https://firms.modaps.eosdis.nasa.gov), VIIRS active fires
  from NOAA-21. Needs a free key in `FIRMS_MAP_KEY`; without it the fire inputs are zero.
- **CAMS PM2.5 baseline and ERA5 weather:** Copernicus Atmosphere Monitoring Service and Copernicus Climate
  Change Service, through [Open-Meteo](https://open-meteo.com)'s open-data distribution (CC BY 4.0).
  Contains modified Copernicus information.
- **Night lights:** NASA Black Marble 2016 via NASA GIBS (public domain).
- **Coastlines and country polygons:** Natural Earth (public domain). **City names:** GeoNames (CC BY 4.0).
- **Fonts:** Brygada 1918, Golos Text, Iosevka, all SIL Open Font License, self-hosted through Fontsource.

## More

- [REPORT.md](REPORT.md): data quality and coverage, every experiment, failures, limitations.
- [DECISIONS.md](DECISIONS.md): judgement calls made during the build, including the font test.

The code is released under the [MIT licence](LICENSE). The data keeps the licences of its sources, listed
above.
