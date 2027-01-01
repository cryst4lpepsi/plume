# Plume: report

## Summary

This is the third full run. It keeps the second run's 1,147 stations (724 in Europe, 423 in Asia), its two
years of data and its splits, and tests five new input groups, each kept only if it lowered validation loss by
at least 0.5% (the rule in [DECISIONS.md](DECISIONS.md), written before any training). Two passed: the
weather forecast for each hour ahead (`fwx`) and CAMS PM2.5 as an input (`cams`). Every validation and test
score uses the weather as it was forecast before the issue time, never the weather that happened.

**Results, Europe (724 stations).** Over all 24 horizons the graph model's mean absolute error is 2.462
±0.007 µg/m³, against 2.559 for LightGBM given the same inputs (3.8% lower), 3.486 for persistence and 3.585
for CAMS. LightGBM is level at 1 h (1.33 against 1.34) and the gap at 24 h is 1.0% (2.80 against 2.82).

**Results, Asia (423 stations).** 4.344 ±0.020 against 4.515 for LightGBM (3.8% lower), 5.645 for
persistence and 9.471 for CAMS global. The graph model is ahead of LightGBM at every horizon; at 1 h the
three learned models are within 0.01.

**Gain over the second run's inputs, on identical data.** The same graph model trained on the second run's
inputs scores 2.578 in Europe and 4.401 in Asia, so the new inputs lower error by 4.5% and 1.3%. LightGBM
improved by about as much with the same inputs, so the graph model's lead over it is no larger than in the
second run (3.7% then, 3.8% now).

**Winter (December 2025 to February 2026).** The graph model's lead over LightGBM is 2.5% in Europe (5.488
against 5.627) and 4.0% in Asia (6.984 against 7.276). At Indian stations in winter it is now ahead by 5.5%
(16.67 against 17.65); in the second run LightGBM was better there.

**What forecast-weather errors cost.** The same models given the weather that happened are 0.7% better in
Europe and 0.6% in Asia on the main test, and 1.4% and 0.9% in winter. The cost grows with the horizon
(Europe, winter: 0.1% at 1 h, 2.0% at 24 h). On the main test it is smaller than the gain from the new
inputs in both regions (4.5% and 1.3%).

**Spike hours and warnings.** On the 10% of hours with the highest PM2.5, the graph model has the lowest error
of the forecasts in five of six sets; in Asia's main test the second run's inputs do better (14.68 against
14.86). Warnings of hours above 75 µg/m³ are weak: the graph model catches between 28% and 61% of them,
depending on region and season, and in four of six sets persistence, with far more false warnings, catches
more.

**Calibration.** The model in the app (seed 0) puts 80.6% of replay measurements inside P10 to P90 in Europe
and 79.1% in Asia (target 80%). Per-horizon calibration was not recomputed for the third run.

**Not rerun.** The graph ablation, the unseen-station test, per-horizon calibration and per-station errors
still come from the second run; see [Which numbers come from which run](#which-numbers-come-from-which-run).

## Third run

### What changed

- New inputs, each switched on and off so its effect is measured: `cal` (local time of day and week for each
  hour ahead), `fwx` (wind, temperature, humidity and precipitation for each hour ahead), `cams` (CAMS PM2.5
  for the past 48 hours and its 7-day mean), `site` (elevation, terrain roughness, city size, distance to the
  city centre), `events` (public holidays and fireworks nights).
- **Forecast weather rule.** Training uses the weather that happened (ERA5). Validation, selection and every
  test use what ECMWF IFS had forecast before the issue time, from Open-Meteo's archive of earlier runs: the
  run one day before the valid hour for up to 17 hours ahead, two days before beyond that. The past 48 hours
  of weather are still ERA5. Boundary-layer height has no forecast archive and stays a past-only input.
- Only the shared model (one set of weights for both graphs) was trained; it was chosen in both earlier runs.
  Same model size and ten epochs as the second run, three seeds for the main and winter runs.
- LightGBM gets exactly the kept inputs, with the same forecast-weather rule.

### 1. Input selection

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

**Reading.** The rule was applied as written. `cal` lowered validation loss by 0.46%, just short of the 0.5%
bar, so it was dropped. The other groups had been measured as `cal` plus the group against `cal`, as the rule
said, and `fwx` (1.99%) and `cams` (0.66%) cleared the bar on that comparison. The final model therefore has
`fwx` and `cams` without `cal`, a combination the selection never scored on its own; the rule says the
combination is not re-selected, and the test result below is its only check. `site` (0.26%) and `events`
(0.02% worse) were dropped. One seed per group: the second run's seed-to-seed spread was about 0.3%, so the
`cal` and `cams` results are both close to noise.

### 2. Main comparison (MAE)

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

### 2b. Main comparison (RMSE)

<!-- results:run3_rmse:start -->
**Europe** (RMSE, µg/m³, test period August to October 2026; shared model, inputs fwx and cams, forecast weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | **3.14 ±0.02** | **4.18 ±0.02** | **4.61 ±0.02** | **4.84 ±0.01** | **5.05 ±0.02** |  |
| Plume, second run's inputs | 3.15 ±0.00 | 4.25 ±0.02 | 4.70 ±0.01 | 5.01 ±0.01 | 5.34 ±0.01 |  |
| LightGBM (no graph, same inputs) | 3.15 | 4.27 | 4.76 | 4.96 | 5.12 |  |
| Persistence | 3.43 | 5.21 | 6.32 | 6.88 | 6.64 |  |
| Seasonal naive | 6.62 | 6.63 | 6.65 | 6.63 | 6.64 |  |
| CAMS via Open-Meteo | 6.94 | 6.94 | 6.93 | 6.90 | 6.89 |  |
| Plume given the weather that happened (not a forecast) | 3.13 ±0.02 | 4.18 ±0.02 | 4.60 ±0.02 | 4.84 ±0.01 | 5.03 ±0.02 |  |

**Asia** (RMSE, µg/m³, test period August to October 2026; shared model, inputs fwx and cams, forecast weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 6.73 ±0.08 | 9.57 ±0.08 | 10.71 ±0.12 | 11.16 ±0.03 | 11.47 ±0.03 |  |
| Plume, second run's inputs | 6.70 ±0.01 | **9.43 ±0.08** | **10.44 ±0.08** | **10.90 ±0.09** | **11.22 ±0.01** |  |
| LightGBM (no graph, same inputs) | **6.64** | 9.59 | 10.84 | 11.51 | 11.86 |  |
| Persistence | 7.09 | 11.05 | 13.27 | 14.24 | 13.48 |  |
| Seasonal naive | 13.07 | 13.18 | 13.28 | 13.32 | 13.48 |  |
| CAMS via Open-Meteo | 18.97 | 18.97 | 18.97 | 18.97 | 18.97 |  |
| Plume given the weather that happened (not a forecast) | 6.72 ±0.08 | 9.58 ±0.10 | 10.73 ±0.15 | 11.17 ±0.04 | 11.45 ±0.03 |  |

<!-- results:run3_rmse:end -->

**Reading.** The graph model has the lowest error from 3 h onwards in both regions. At 1 h the three learned
models are within 0.02 µg/m³ of each other; LightGBM is lowest in Europe and the second run's inputs in
Asia. On RMSE at 1 h LightGBM is ahead in Asia (6.64 against 6.73). In Europe the gap to LightGBM
is widest in the middle horizons (6 h: 2.30 against 2.42) and narrows to 1.0% at 24 h; in Asia it stays
wide (24 h: 4.94 against 5.12). Skill against persistence at 24 h is +23.7% in Europe and +17.3% in Asia,
up from +18.4% and +15.4% with the second run's inputs. Seasonal naive and CAMS are as in the second run;
the CAMS caveats in [Limitations](#limitations) still apply.

### 3. All horizons at a glance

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

### 4. Winter test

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

**Reading.** Models trained on data to August 2025, validated on September to November 2025 and tested on the
following winter, with forecast weather. The graph model leads LightGBM at every reported horizon in both
regions; at 1 h in Europe they are level (2.52). The lead over all horizons is 2.5% in Europe and 4.0% in
Asia, against 1.2% and 0.6% in the second run. The third run has no winter model with the second run's
inputs, so how much of the change comes from the new inputs is not measured on identical data; the
second-run winter figures are under [Second run](#second-run-history).

### 5. What forecast-weather errors cost

Every graph model with `fwx` was also run on the test sets with the weather that happened in place of the
forecast. No live forecast can have that weather, so it is an upper bound, not a competitor.

- Over all horizons the forecast weather costs 0.7% in Europe and 0.6% in Asia on the main test, 1.4% and
  0.9% in winter, and between 0.4% and 1.8% in every slice (table in section 3).
- The cost grows with the horizon, as forecast error does: on the main test under 0.1% at 1 h and 0.9%
  (Europe) and 1.2% (Asia) at 24 h; in the European winter 2.0% at 24 h.
- The new inputs gain 4.5% and 1.3%, more than the forecast errors cost, so what knowing the weather ahead
  is worth mostly survives them. In Asia the margin between the two is small (1.3% against 0.6%).
- On spike hours in Europe's main test and at Indian stations the model with forecast weather is slightly
  better than with the weather that happened (Europe 7.30 against 7.37). The differences are small and
  their cause was not investigated.

### 6. Gain over the second run's inputs

The second run's inputs were trained again with three seeds on the same data, so the gain is measured on
identical forecasts.

- Europe: 2.578 to 2.462 (4.5% lower). Asia: 4.401 to 4.344 (1.3% lower). India: 7.617 to 7.493 (1.6%).
  Europe's background, traffic and industrial stations gain 4.8%, 4.7% and 3.2%.
- The gain grows with the horizon (Europe 24 h: 2.99 to 2.80). At 1 h it is at most 0.01 µg/m³, and in
  Asia at 1 h the second run's inputs are 0.01 lower.
- The retrained second-run model reproduces the second run's own test scores (`results/main.json`: 2.579
  and 4.401), so the two runs are on the same footing.
- LightGBM with the new inputs scores 2.559 and 4.515, against 2.678 and 4.569 in the second run without
  them. The new inputs help a model with no graph about as much as the graph model.

### 7. India

<!-- results:run3_india:start -->
**India, 59 stations** (MAE, µg/m³, August to October 2026)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 3.87 ±0.01 | **6.37 ±0.02** | **7.29 ±0.01** | **7.84 ±0.03** | **8.23 ±0.01** | +14.2% |
| Plume, second run's inputs | 3.88 ±0.02 | 6.41 ±0.01 | 7.34 ±0.02 | 7.94 ±0.01 | 8.42 ±0.02 | +12.2% |
| LightGBM (no graph, same inputs) | **3.78** | 6.46 | 7.56 | 7.98 | 8.38 | +12.5% |
| Persistence | 4.14 | 7.83 | 9.96 | 10.84 | 9.59 | reference |
| Seasonal naive | 8.91 | 9.26 | 9.48 | 9.51 | 9.59 | +0.0% |
| CAMS via Open-Meteo | 16.86 | 16.86 | 16.88 | 16.88 | 16.91 | -76.5% |
| Plume given the weather that happened (not a forecast) | 3.87 ±0.01 | 6.38 ±0.02 | 7.31 ±0.03 | 7.82 ±0.03 | 8.13 ±0.01 | +15.2% |

**India, 59 stations** (MAE, µg/m³, December 2025 to February 2026; models trained on data to August 2025)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 7.98 ±0.04 | **14.24 ±0.09** | **16.80 ±0.23** | **17.73 ±0.19** | **17.66 ±0.01** | +11.6% |
| LightGBM (no graph, same inputs) | **7.90** | 14.82 | 18.36 | 18.52 | 18.23 | +8.8% |
| Persistence | 8.83 | 18.45 | 25.00 | 25.10 | 19.99 | reference |
| Seasonal naive | 18.71 | 19.36 | 19.77 | 19.94 | 19.99 | +0.0% |
| CAMS via Open-Meteo | 33.69 | 33.69 | 33.66 | 33.63 | 33.60 | -68.0% |
| Plume given the weather that happened (not a forecast) | 7.98 ±0.04 | 14.24 ±0.11 | 16.75 ±0.24 | 17.56 ±0.17 | 17.57 ±0.02 | +12.1% |

<!-- results:run3_india:end -->

**Reading.** 59 Indian stations inside the Asian model. In the main test the graph model is 2.0% ahead of
LightGBM over all horizons but behind it at 1 h (3.87 against 3.78). In winter it is 5.5% ahead over all
horizons and from 3 h onwards, and behind at 1 h (7.98 against 7.90). The winter models still had no Indian
winter to learn from: OpenAQ's archive lacks Indian data for November 2024 to February 2025.

### 8. Station types (Europe)

<!-- results:run3_types:start -->
| Station type | Stations | Period | Plume 1 h | Plume 24 h | LightGBM 24 h | Persistence 24 h | Plume, all horizons | LightGBM, all horizons |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| Background | 435 | Aug to Oct 2026 | 1.25 | 2.67 | 2.71 | 3.55 | 2.339 | 2.446 |
| Background | 435 | Dec 2025 to Feb 2026 | 2.33 | 6.21 | 6.26 | 8.00 | 5.201 | 5.349 |
| Traffic | 154 | Aug to Oct 2026 | 1.44 | 2.93 | 2.96 | 3.86 | 2.589 | 2.690 |
| Traffic | 154 | Dec 2025 to Feb 2026 | 2.71 | 6.85 | 6.91 | 8.72 | 5.856 | 6.019 |
| Industrial | 57 | Aug to Oct 2026 | 1.40 | 2.88 | 2.91 | 3.68 | 2.567 | 2.651 |
| Industrial | 57 | Dec 2025 to Feb 2026 | 2.25 | 5.34 | 5.47 | 6.97 | 4.573 | 4.724 |
<!-- results:run3_types:end -->

**Reading.** Only EEA stations carry a type. The graph model leads LightGBM at all three types in both test
periods, by 2.7% to 4.4% over all horizons. At 24 h the lead is about 1% (0.9% to 1.3%), except at
industrial stations in winter (2.3%).

### 9. Spike hours

<!-- results:run3_spikes:start -->
| Stations and period | Spike hours above (µg/m³) | Forecast hours scored | Plume | Plume, second run's inputs | LightGBM | Persistence | CAMS | Plume, weather that happened |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Europe, Aug to Oct 2026 | 15 | 3,604,347 | **7.30** | 7.84 | 7.66 | 9.04 | 11.09 | 7.37 |
| Europe, Dec 2025 to Feb 2026 | 32.88 | 3,520,494 | **19.20** |  | 20.46 | 22.13 | 29.99 | 19.17 |
| Asia, Aug to Oct 2026 | 28.3 | 1,943,990 | 14.86 | **14.68** | 15.36 | 17.04 | 25.07 | 14.75 |
| Asia, Dec 2025 to Feb 2026 | 50 | 1,980,811 | **23.23** |  | 25.19 | 28.88 | 40.68 | 23.20 |
| India, Aug to Oct 2026 | 51.75 | 259,573 | **20.55** | 21.35 | 20.83 | 23.69 | 30.18 | 20.90 |
| India, Dec 2025 to Feb 2026 | 105.67 | 242,902 | **53.41** |  | 58.37 | 58.37 | 74.99 | 54.13 |

_MAE in µg/m³ on spike hours: the 10% of measured hours with the highest PM2.5 in each set. Plume: mean over three seeds. Bold: lowest among forecasts (the weather-that-happened row is not a forecast)._
<!-- results:run3_spikes:end -->

**Reading.** Errors on spike hours are about three times the average error. The graph model has the
lowest among the forecasts in five of the six sets, most clearly in India in winter (53.41 against 58.37 for
LightGBM). In Asia's main test it is not: the second run's inputs do better (14.68 against 14.86), as does the
same model given the weather that happened. In India in winter LightGBM is no better than persistence on
these hours.

### 10. Warnings of polluted hours

<!-- results:run3_warnings:start -->
**Europe, Aug to Oct 2026** (hours above: 25 µg/m³ 820,600, 50 µg/m³ 104,648, 75 µg/m³ 47,276)

| Model | > 25: caught | > 25: false | > 25: CSI | > 50: caught | > 50: false | > 50: CSI | > 75: caught | > 75: false | > 75: CSI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Plume | 39.6% | 24.9% | **0.350** | 44.4% | 10.5% | **0.422** | 51.2% | 13.8% | **0.473** |
| Plume, second run's inputs | 34.6% | 22.1% | 0.315 | 42.5% | 6.4% | 0.413 | 47.9% | 12.9% | 0.447 |
| LightGBM | 36.7% | 23.5% | 0.330 | 44.7% | 12.4% | 0.421 | 52.0% | 16.6% | 0.471 |
| Persistence | 41.4% | 58.4% | 0.262 | 50.2% | 49.9% | 0.334 | 60.6% | 39.6% | 0.434 |
| CAMS | 18.1% | 71.1% | 0.125 | 3.3% | 86.6% | 0.027 | 0.0% | 100.0% | 0.000 |
| Plume, weather that happened | 38.6% | 23.6% | 0.345 | 43.9% | 8.7% | 0.421 | 49.7% | 13.6% | 0.461 |

**Europe, Dec 2025 to Feb 2026** (hours above: 25 µg/m³ 5,724,395, 50 µg/m³ 1,369,981, 75 µg/m³ 473,419)

| Model | > 25: caught | > 25: false | > 25: CSI | > 50: caught | > 50: false | > 50: CSI | > 75: caught | > 75: false | > 75: CSI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Plume | 64.3% | 24.1% | **0.534** | 43.5% | 30.4% | **0.366** | 34.7% | 30.5% | **0.301** |
| LightGBM | 60.4% | 23.3% | 0.510 | 37.3% | 26.1% | 0.330 | 29.7% | 27.2% | 0.267 |
| Persistence | 63.1% | 36.8% | 0.462 | 48.3% | 51.8% | 0.318 | 42.0% | 58.2% | 0.265 |
| CAMS | 41.4% | 43.0% | 0.315 | 17.0% | 65.5% | 0.129 | 8.0% | 77.9% | 0.062 |
| Plume, weather that happened | 63.6% | 22.9% | 0.535 | 43.1% | 28.2% | 0.368 | 34.6% | 28.1% | 0.305 |

**Asia, Aug to Oct 2026** (hours above: 25 µg/m³ 2,399,666, 50 µg/m³ 516,351, 75 µg/m³ 168,585)

| Model | > 25: caught | > 25: false | > 25: CSI | > 50: caught | > 50: false | > 50: CSI | > 75: caught | > 75: false | > 75: CSI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Plume | 66.4% | 16.9% | 0.585 | 50.9% | 24.2% | **0.438** | 35.6% | 25.2% | 0.318 |
| Plume, second run's inputs | 67.0% | 17.8% | **0.585** | 50.9% | 24.6% | 0.436 | 37.0% | 27.3% | **0.325** |
| LightGBM | 65.0% | 17.1% | 0.573 | 48.9% | 25.0% | 0.420 | 31.4% | 26.7% | 0.282 |
| Persistence | 68.7% | 31.0% | 0.524 | 55.9% | 43.6% | 0.390 | 46.8% | 52.5% | 0.308 |
| CAMS | 52.1% | 63.0% | 0.276 | 39.2% | 75.4% | 0.178 | 28.2% | 82.2% | 0.122 |
| Plume, weather that happened | 67.3% | 17.2% | 0.590 | 50.0% | 23.2% | 0.434 | 34.2% | 24.0% | 0.309 |

**Asia, Dec 2025 to Feb 2026** (hours above: 25 µg/m³ 6,758,852, 50 µg/m³ 1,958,890, 75 µg/m³ 761,493)

| Model | > 25: caught | > 25: false | > 25: CSI | > 50: caught | > 50: false | > 50: CSI | > 75: caught | > 75: false | > 75: CSI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Plume | 79.3% | 14.2% | **0.701** | 68.4% | 22.8% | **0.569** | 56.0% | 26.5% | **0.466** |
| LightGBM | 78.2% | 14.8% | 0.689 | 63.5% | 20.9% | 0.544 | 48.6% | 25.6% | 0.416 |
| Persistence | 77.3% | 22.8% | 0.629 | 63.5% | 37.0% | 0.463 | 54.9% | 45.9% | 0.374 |
| CAMS | 56.4% | 30.6% | 0.451 | 48.6% | 48.6% | 0.333 | 38.9% | 65.2% | 0.225 |
| Plume, weather that happened | 79.6% | 14.1% | 0.704 | 68.3% | 22.8% | 0.569 | 55.0% | 25.4% | 0.463 |

**India, Aug to Oct 2026** (hours above: 25 µg/m³ 1,202,024, 50 µg/m³ 288,932, 75 µg/m³ 66,810)

| Model | > 25: caught | > 25: false | > 25: CSI | > 50: caught | > 50: false | > 50: CSI | > 75: caught | > 75: false | > 75: CSI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Plume | 78.6% | 15.6% | **0.687** | 49.7% | 26.0% | **0.423** | 27.9% | 30.5% | **0.249** |
| Plume, second run's inputs | 78.4% | 16.0% | 0.682 | 47.0% | 25.3% | 0.405 | 23.7% | 28.7% | 0.216 |
| LightGBM | 78.4% | 16.0% | 0.682 | 49.9% | 28.2% | 0.417 | 27.2% | 32.9% | 0.240 |
| Persistence | 77.5% | 22.1% | 0.635 | 51.2% | 47.8% | 0.348 | 31.5% | 67.1% | 0.192 |
| CAMS | 64.6% | 37.7% | 0.464 | 41.0% | 70.4% | 0.208 | 25.8% | 87.1% | 0.094 |
| Plume, weather that happened | 79.1% | 15.6% | 0.690 | 48.2% | 25.3% | 0.414 | 25.7% | 29.1% | 0.232 |

**India, Dec 2025 to Feb 2026** (hours above: 25 µg/m³ 2,084,178, 50 µg/m³ 1,237,296, 75 µg/m³ 573,762)

| Model | > 25: caught | > 25: false | > 25: CSI | > 50: caught | > 50: false | > 50: CSI | > 75: caught | > 75: false | > 75: CSI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Plume | 97.3% | 8.3% | **0.894** | 81.4% | 19.4% | **0.681** | 60.8% | 26.9% | **0.497** |
| LightGBM | 96.9% | 8.4% | 0.890 | 77.3% | 18.6% | 0.657 | 52.1% | 26.8% | 0.438 |
| Persistence | 91.8% | 8.5% | 0.846 | 74.5% | 26.1% | 0.590 | 58.9% | 42.1% | 0.412 |
| CAMS | 85.2% | 10.6% | 0.773 | 62.1% | 35.5% | 0.463 | 43.0% | 60.2% | 0.260 |
| Plume, weather that happened | 97.3% | 8.3% | 0.894 | 81.3% | 19.2% | 0.681 | 59.8% | 25.9% | 0.494 |

_Caught: share of hours above the level that the P50 forecast put above it. False: share of the forecast's warnings that did not happen. CSI (critical success index): caught ÷ (caught + missed + false warnings), both mistakes in one number; bold is the best forecast. Plume: mean over three seeds._
<!-- results:run3_warnings:end -->

**Reading.** The levels are the edges of the app's polluted, very polluted and severe bands.

- The graph model has the best critical success index of the forecasts at every level and in every set but
  one: in Asia's main test the second run's inputs are better above 75 µg/m³ (0.325 against 0.318) and
  level above 25. In Europe's main test LightGBM is level above 50 and 75 (0.421 against 0.422, 0.471
  against 0.473).
- Above 75 µg/m³ the graph model catches 51% of hours in Europe's main test, 35% in the European winter,
  36% in Asia's main test, 56% in the Asian winter and 28% and 61% in India. Persistence catches more in
  four of the six sets, at the price of false warnings on 40% to 67% of its warnings against 14% to 31%
  for the graph model.
- In the European winter the graph model catches more than LightGBM above 50 and 75 µg/m³ but also warns
  falsely more often (30.4% against 26.1% above 50).
- CAMS, a grid average, rarely reaches 75 µg/m³ in Europe: it catches none of those hours in the main test
  and 8% in winter.

### 11. Holidays and fireworks nights

<!-- results:run3_events:start -->
| Stations and period | Days | Forecast hours scored | Plume | Plume, second run's inputs | LightGBM | Persistence | Plume, weather that happened |
|---|---|---:|---:|---:|---:|---:|---:|
| Europe, Aug to Oct 2026 | Public holidays | 532,568 | 2.80 | 2.91 | 2.92 | 3.96 | 2.78 |
| Europe, Dec 2025 to Feb 2026 | Public holidays | 1,555,478 | 6.03 |  | 6.14 | 8.35 | 5.91 |
| Europe, Dec 2025 to Feb 2026 | Fireworks nights | 201,120 | 10.75 |  | 10.96 | 12.50 | 10.68 |
| Asia, Aug to Oct 2026 | Public holidays | 1,066,674 | 4.33 | 4.37 | 4.46 | 5.61 | 4.30 |
| Asia, Aug to Oct 2026 | Fireworks nights | 15,936 | 13.15 | 13.93 | 13.28 | 17.27 | 13.22 |
| Asia, Dec 2025 to Feb 2026 | Public holidays | 1,127,417 | 6.01 |  | 6.26 | 8.58 | 5.96 |
| Asia, Dec 2025 to Feb 2026 | Fireworks nights | 206,409 | 7.15 |  | 7.46 | 9.26 | 7.05 |

_MAE in µg/m³ on the hours that fall on those days. The August to October test in Europe has no fireworks night in the list._
<!-- results:run3_events:end -->

**Reading.** The `events` input group was dropped by the selection, so these are models that do not know the
calendar. On these days the graph model is ahead of LightGBM in every set, by 1.0% to 4.3%. The smallest
lead is on fireworks nights in Asia's main test, where the error is about three times the normal one.

### 12. Calibration

<!-- results:replay:start -->
| Region | Forecast hours scored | Plume P50 | LightGBM | Persistence | Inside P10 to P90 |
|---|---:|---:|---:|---:|---:|
| Europe | 3,575,585 | 2.565 | 2.647 | 3.608 | 80.6% |
| Asia | 1,998,377 | 4.734 | 4.777 | 6.169 | 79.1% |

_The model in the app (third run, seed 0), over the replay: the last 56 days of the test period, a forecast every 6 hours. From `results/replay_check.json`._
<!-- results:replay:end -->

**Reading.** The third run's evaluation does not recompute per-horizon P10 to P90 coverage, so the only
third-run calibration figure is over the replay, for the single model the app ships. Europe is on target;
Asia's band is a little narrow (79.1%). The second run's per-horizon calibration is in
[Second run](#second-run-history). The replay also shows the graph model's margin over LightGBM for the
shipped seed: 3.1% in Europe and 0.9% in Asia over those 56 days.

### Which numbers come from which run

| File | Run | What it holds |
|---|---|---|
| `results/run3.json` | third (commit 9c5738a) | Input selection, main and winter tests, India, station types, spike hours, warnings, holidays and fireworks nights |
| `results/baselines.json` | third | LightGBM with the kept inputs, and its tuning |
| `results/replay_check.json` | third | The exported model (seed 0) over the replay |
| `results/data_quality.json`, `results/graph.json` | both | Recomputed from the processed data and the exported stations; the stations are pinned, so they are the same in both runs |
| `results/main.json`, `results/winter.json`, `results/slices.json` | second (commit 808f56b) | Second-run main, winter, India and station-type tables |
| `results/ablation.json`, `results/unseen.json`, `results/calibration.json`, `results/tuning.json` | second | Graph ablation, unseen stations, per-horizon calibration, tuning. Not rerun. |
| `results/station_error.json` | second | Per-station error shown in the app's station panel. Not rerun. |

## Data

The third run uses the second run's stations (pinned in `ml/plume_data/stations_pinned.json`), period and
splits, so this section applies to both.

### Sources actually used

| What | Source | Notes |
|---|---|---|
| PM2.5 observations, Asia and part of Europe | OpenAQ open-data archive on AWS (`openaq-data-archive`), anonymous access | One gzipped CSV per station per day. |
| PM2.5 observations, Europe | European Environment Agency download service | Hourly data from national networks, with each station's type (background, traffic, industrial) and area. 646 of the 724 European stations. |
| Fires (features) | NASA FIRMS, VIIRS on NOAA-21 | Fire radiative power within 100 and 300 km of each station over the previous 24 hours. Needs a free key. |
| CAMS PM2.5 (baseline, and an input from the third run) | Open-Meteo open-data bucket on AWS (`openmeteo`), `cams_europe` 0.1° and `cams_global` 0.4° | The same series the Open-Meteo Air Quality API serves. As an input: the past 48 hours and the 7-day mean. |
| Weather (features) | Same bucket, `copernicus_era5` 0.25°: 10 m wind u/v, 2 m temperature, dew point, precipitation, boundary-layer height | Relative humidity derived from temperature and dew point. The past 48 hours in every run; the 24 hours ahead in third-run training. |
| Forecast weather (third run, validation and test) | Open-Meteo Previous Runs API, ECMWF IFS 0.25°: 10 m wind, 2 m temperature, dew point, precipitation | The run one day before the valid hour up to 17 h ahead, two days before beyond that. Fetched for the validation and test months only. |
| Base map | NASA Black Marble 2016 (GIBS WMS), Natural Earth 1:50m | |

Period: 2024-11-01 to 2026-10-31 UTC. Main split: train to 2026-04-30, validation May to July 2026, test
August to October 2026. Winter split: train to 2025-08-31, validation September to November 2025, test
December 2025 to February 2026.

### Coverage check (done first)

The OpenAQ archive holds about 56,500 location folders; 8,222 had files in both probe months. A second pass
over locations that failed the probe found that OpenAQ has no Indian (CPCB) data for November 2024 to
February 2025, so Indian stations lose their first winter. The EEA service has 3,596 sampling points in the
European box, of which 1,328 have 80% hourly coverage or better. China has about a dozen stations in the
OpenAQ archive in total.

### Data quality

<!-- results:quality:start -->
| | Europe | Asia |
|---|---:|---:|
| Candidates downloaded | not recorded | not recorded |
| PM2.5 rows read | not recorded | not recorded |
| Negative rows dropped | not recorded | not recorded |
| Rows above 2,000 µg/m³ dropped | not recorded | not recorded |
| Flat-lined hours removed (run of 12 h or more) | not recorded | not recorded |
| Single-hour spikes removed | not recorded | not recorded |
| Candidates at 80% coverage or better | not recorded | not recorded |
| Coverage threshold used | 80.0% | 70.0% |
| Candidates passing | not recorded | not recorded |
| Stations selected | 724 | 423 |
| Median coverage of selected stations | 96.6% | 83.7% |
| Station-hours | 12,684,480 | 7,410,960 |
| Observed | 11,987,974 | 6,165,650 |
| Filled by interpolation (gap of 3 h or less) | 126,066 | 268,933 |
| Missing, masked in the loss | 570,440 | 976,377 |
| Names romanised | 0 | 264 |
| Stations by source | EEA 646, OpenAQ 78 | OpenAQ 423 |

_Recomputed from data/processed. The download and cleaning counts were not recorded for this run._

**Europe: stations by country.** DE 107, FR 86, ES 70, BE 40, PL 40, AT 35, CZ 28, NL 28, SK 27, SE 23, NO 21, RO 21, HU 20, IT 20, BG 18, FI 14, GR 13, MK 12, SI 11, GB 10, PT 10, HR 9, RS 9, CH 8, CY 8, BA 5, IS 5, LT 5, LV 5, LU 4, TR 4, EE 3, MA 2, AD 1, ME 1, RU 1.

**Asia: stations by country.** JP 98, KR 85, IN 59, TH 57, TW 50, LA 30, HK 18, PH 6, SG 4, CN 3, MY 3, KP 2, KH 1, KZ 1, MM 1, MV 1, NP 1, PK 1, TJ 1, VN 1.
<!-- results:quality:end -->

Notes:

- This run restored its data stage from a checkpoint, so the cleaning step's counts (rows read, readings
  dropped, hours removed as flat lines or spikes) were not written out. Everything about the selected
  stations is recomputed from the processed data.
- Negative readings are dropped, not clipped; values above 2,000 µg/m³ are treated as error codes.
- The flat-line rule (identical value for 12 hours or more) also removes some genuine calm periods at
  stations that report whole numbers. The rule is kept on purpose.
- Gaps of up to 3 hours are linearly interpolated for model inputs. Interpolated hours are never used as
  targets in training or scoring.
- EEA stations carry a station type and area; OpenAQ stations do not, so in Asia and for the 78 OpenAQ
  stations in Europe, reference monitors and low-cost sensors are mixed.

### Graphs

See `results/graph.json`. Europe: 724 stations, 5,677 directed edges, median edge 74 km, 1 station with no
neighbour within 300 km. Asia: 423 stations, 3,217 edges, median edge 82 km (mean 109 km), 7 stations with
no neighbour within 500 km.

## Second run (history)

The second run's results, kept because the third run did not repeat every experiment. Everything in this
section comes from the second-run files (`results/main.json`, `winter.json`, `slices.json`, `ablation.json`,
`calibration.json`, `unseen.json`, `tuning.json`, commit 808f56b). These models used reanalysis weather on
test and none of the third run's inputs; the third run's figures above replace the main, winter, India and
station-type numbers. The graph ablation, unseen stations and per-horizon calibration were not rerun, so
they are the latest figures for those questions, measured on the second run's models.

### Main comparison (MAE), second run

<!-- results:main:start -->
**Europe, second run** (MAE, µg/m³, test period; chosen model: shared; reanalysis weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 1.35 ±0.00 | **2.01 ±0.00** | **2.38 ±0.00** | **2.69 ±0.00** | **2.99 ±0.01** | +18.4% |
| LightGBM (no graph) | **1.35** | 2.10 | 2.50 | 2.79 | 3.02 | +17.5% |
| Persistence | 1.47 | 2.54 | 3.31 | 3.78 | 3.67 | reference |
| Seasonal naive | 3.62 | 3.64 | 3.65 | 3.66 | 3.67 | +0.0% |
| CAMS via Open-Meteo | 3.58 | 3.59 | 3.59 | 3.59 | 3.59 | +2.1% |

**Asia, second run** (MAE, µg/m³, test period; chosen model: shared; reanalysis weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | **2.43 ±0.01** | **3.52 ±0.01** | **4.08 ±0.01** | **4.57 ±0.01** | **5.05 ±0.01** | +15.4% |
| LightGBM (no graph) | 2.46 | 3.69 | 4.28 | 4.73 | 5.17 | +13.4% |
| Persistence | 2.63 | 4.28 | 5.36 | 5.95 | 5.98 | reference |
| Seasonal naive | 5.76 | 5.85 | 5.91 | 5.94 | 5.98 | +0.0% |
| CAMS via Open-Meteo | 9.47 | 9.47 | 9.47 | 9.47 | 9.46 | -58.4% |

<!-- results:main:end -->

### Main comparison (RMSE), second run

<!-- results:rmse:start -->
**Europe, second run** (RMSE, µg/m³, test period; chosen model: shared; reanalysis weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | **3.11 ±0.01** | **4.25 ±0.02** | **4.70 ±0.01** | **5.06 ±0.01** | **5.35 ±0.01** |  |
| LightGBM (no graph) | 3.11 | 4.32 | 4.85 | 5.18 | 5.38 |  |
| Persistence | 3.37 | 5.24 | 6.33 | 6.91 | 6.64 |  |
| Seasonal naive | 6.59 | 6.65 | 6.65 | 6.66 | 6.64 |  |
| CAMS via Open-Meteo | 6.94 | 6.94 | 6.94 | 6.93 | 6.89 |  |

**Asia, second run** (RMSE, µg/m³, test period; chosen model: shared; reanalysis weather)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 6.70 ±0.01 | **9.44 ±0.08** | **10.44 ±0.08** | **10.90 ±0.09** | **11.22 ±0.01** |  |
| LightGBM (no graph) | **6.64** | 9.56 | 10.73 | 11.42 | 11.63 |  |
| Persistence | 7.09 | 11.05 | 13.27 | 14.24 | 13.48 |  |
| Seasonal naive | 13.07 | 13.18 | 13.28 | 13.32 | 13.48 |  |
| CAMS via Open-Meteo | 18.97 | 18.97 | 18.97 | 18.97 | 18.97 |  |

<!-- results:rmse:end -->

**Reading.** In both regions the graph model and LightGBM are far ahead of the three simple baselines and
close to each other. The graph model's advantage is largest in the middle horizons (Europe 6 h: 2.38
against 2.50; Asia 6 h: 4.08 against 4.28) and vanishes at 1 h. On RMSE, LightGBM is level at 1 h in Europe
and ahead at 1 h in Asia (6.64 against 6.70).

Model selection: the shared model had the lower validation error in both regions (Europe 2.483 against
2.496 per-region; Asia 4.819 against 4.863), so it is the model reported and shipped. On test the order is
the same.

Seasonal naive is no better than persistence at 24 h in either region. CAMS global is much worse than
persistence in Asia at every horizon; that says as much about a 0.4° grid average against point sensors,
many of them roadside or low-cost, as about CAMS. Neither CAMS series is bias-corrected.

### Ablation: does the wind-aware graph help?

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

**Reading.** The ablation uses the per-region models, three seeds per variant.

- Message passing helps in both regions, well outside the seed spread: 3.7% lower error in Europe and 3.0%
  in Asia.
- Wind-aware edges on top of distance-only edges: Europe 2.600 against 2.599, Asia 4.434 against 4.440.
  Both differences are inside the seed spread. The wind feature on the edges adds nothing measurable.
- The graph helps a little more in the denser region (Europe, median edge 74 km) than in the sparser one.

Possible reasons, none tested: the node features already contain local wind, so the network can infer
transport without the edge feature; hourly station PM2.5 is dominated by local sources and the daily cycle;
edges of 74 to 82 km are short enough that neighbours are informative whatever the wind.

### Calibration, second run

<!-- results:calibration:start -->
| Region | 1 h | 3 h | 6 h | 12 h | 24 h | Mean over 24 h | Below P10 | Above P90 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Europe | 81.1% | 81.0% | 80.8% | 80.8% | 80.9% | 80.8% | 10.5% | 8.6% |
| Asia | 79.2% | 79.9% | 80.3% | 80.5% | 80.7% | 80.3% | 10.0% | 9.8% |
<!-- results:calibration:end -->

**Reading.** Coverage is within 1 point of the 80% target at every reported horizon in both regions. The
misses are not symmetric in Europe: 10.5% of measurements fall below P10 and 8.6% above P90, so the band
sits slightly high. In Asia the band is a little narrow at 1 h (79.2%). No recalibration was applied.

### Unseen stations

<!-- results:unseen:start -->
| Region | Method | 1 h | 3 h | 6 h | 12 h | 24 h |
|---|---|---:|---:|---:|---:|---:|
| Europe (109 held out) | Graph model, own history masked | 2.84 | 2.94 | 3.12 | 3.31 | 3.55 |
| Europe (109 held out) | Inverse-distance of neighbours' last values | 2.97 | 3.28 | 3.69 | 3.96 | 4.04 |
| Europe (109 held out) | Inverse-distance of neighbours' forecasts | 2.84 | 2.90 | 3.07 | 3.28 | 3.56 |
| Asia (63 held out) | Graph model, own history masked | 5.36 | 5.44 | 5.51 | 5.69 | 6.01 |
| Asia (63 held out) | Inverse-distance of neighbours' last values | 6.09 | 6.31 | 6.59 | 6.71 | 6.93 |
| Asia (63 held out) | Inverse-distance of neighbours' forecasts | 5.82 | 5.81 | 5.88 | 6.05 | 6.32 |
<!-- results:unseen:end -->

**Reading.** 15% of stations were removed from training (109 in Europe, 63 in Asia), and at test time their
own PM2.5 history is masked, so the model sees only their weather, position and neighbours. One seed.

- **Asia:** the graph model is better than both interpolation baselines (mean error over 24 horizons 5.71,
  against 6.06 for inverse-distance weighting of the neighbours' forecasts and 6.73 for their last values).
- **Europe:** the graph model beats interpolation of last values (3.29 against 3.86) and loses to
  interpolation of the neighbours' forecasts (3.26), by a small margin. In a dense network, averaging nearby
  forecasts is at least as good a way to fill in a station the model has never seen.

P10 to P90 coverage at the held-out stations averages 79.9% in Europe and 78.7% in Asia.

### Seeds

The graph-model rows above are the mean ± standard deviation over seeds 0, 1 and 2. Per-seed error is in
`results/main.json` under `mae_per_seed`.

### Winter test, second run

<!-- results:winter:start -->
**Europe, second run** (MAE, µg/m³, December 2025 to February 2026; models trained on data to August 2025)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 2.55 ±0.00 | **4.10 ±0.00** | **5.17 ±0.01** | **6.15 ±0.00** | 7.10 ±0.01 | +14.8% |
| LightGBM (no graph) | **2.54** | 4.17 | 5.29 | 6.25 | **7.07** | +15.1% |
| Persistence | 2.69 | 4.83 | 6.60 | 7.98 | 8.32 | reference |
| Seasonal naive | 8.25 | 8.27 | 8.30 | 8.31 | 8.32 | +0.0% |
| CAMS via Open-Meteo | 7.99 | 7.99 | 7.99 | 7.98 | 7.97 | +4.2% |

**Asia, second run** (MAE, µg/m³, December 2025 to February 2026; models trained on data to August 2025)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 3.53 ±0.02 | **5.70 ±0.05** | **7.06 ±0.06** | **7.86 ±0.05** | **8.48 ±0.07** | +15.0% |
| LightGBM (no graph) | **3.48** | 5.80 | 7.13 | 7.91 | 8.49 | +14.8% |
| Persistence | 3.75 | 6.82 | 9.14 | 10.22 | 9.97 | reference |
| Seasonal naive | 9.76 | 9.86 | 9.93 | 9.97 | 9.97 | +0.0% |
| CAMS via Open-Meteo | 13.31 | 13.30 | 13.29 | 13.26 | 13.22 | -32.6% |

<!-- results:winter:end -->

**Reading.** These models never saw the winter they are tested on: they are trained on data to August 2025
and validated on September to November 2025. Errors are much higher than in summer (more than twice in
Europe, 1.7 times in Asia), as PM2.5 is. The graph model is still the most accurate over all horizons, but
its lead over LightGBM shrinks to 1.2% in Europe and 0.6% in Asia, and at 24 h LightGBM is level or
slightly ahead (Europe 7.07 against 7.10). LightGBM and the graph model both beat persistence
by about 15% at 24 h. The winter models are per-region; ten months of training data, rather than eighteen,
also hold them back, so these numbers are not comparable with the main table.
The third run's winter models are shared across both regions, another reason its winter results are not
directly comparable with these.

### India, second run

<!-- results:india:start -->
**India, 59 stations, second run** (MAE, µg/m³, August to October 2026)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 3.88 ±0.02 | **6.41 ±0.01** | **7.34 ±0.02** | **7.94 ±0.01** | **8.42 ±0.02** | +12.2% |
| LightGBM (no graph) | **3.79** | 6.53 | 7.58 | 8.05 | 8.46 | +11.7% |
| Persistence | 4.14 | 7.83 | 9.96 | 10.84 | 9.59 | reference |
| Seasonal naive | 8.91 | 9.26 | 9.48 | 9.51 | 9.59 | +0.0% |
| CAMS via Open-Meteo | 16.86 | 16.86 | 16.88 | 16.88 | 16.91 | -76.5% |

**India, 59 stations, second run** (MAE, µg/m³, December 2025 to February 2026, models trained on data to August 2025)

| Model | 1 h | 3 h | 6 h | 12 h | 24 h | Skill vs persistence at 24 h |
|---|---:|---:|---:|---:|---:|---:|
| Plume graph model | 8.25 ±0.03 | 15.27 ±0.15 | 18.83 ±0.22 | 19.15 ±0.27 | **18.54 ±0.53** | +7.3% |
| LightGBM (no graph) | **7.93** | **14.97** | **18.44** | **19.06** | 18.66 | +6.7% |
| Persistence | 8.83 | 18.45 | 25.00 | 25.10 | 19.99 | reference |
| Seasonal naive | 18.71 | 19.36 | 19.77 | 19.94 | 19.99 | +0.0% |
| CAMS via Open-Meteo | 33.69 | 33.69 | 33.66 | 33.63 | 33.60 | -68.0% |

<!-- results:india:end -->

**Reading.** 59 Indian stations inside the Asian model. In the summer test the graph model is ahead of
LightGBM (7.62 against 7.72). In winter, when Indian PM2.5 is highest, LightGBM is better over all horizons
(17.86 against 18.01), though the graph model is ahead at 24 h. Both beat persistence by about 24% over all
horizons but only by about 7% at 24 h. The winter models had no Indian winter to learn from:
OpenAQ's archive lacks Indian data for November 2024 to February 2025.

### Station types (Europe), second run

<!-- results:types:start -->
| Station type | Stations | Period | Plume 1 h | Plume 24 h | LightGBM 24 h | Persistence 24 h | Plume skill at 24 h |
|---|---:|---|---:|---:|---:|---:|---:|
| Background | 435 | Aug to Oct 2026 | 1.26 | 2.87 | 2.92 | 3.56 | +19.2% |
| Background | 435 | Dec 2025 to Feb 2026 | 2.36 | 6.83 | 6.80 | 8.01 | +14.7% |
| Traffic | 154 | Aug to Oct 2026 | 1.45 | 3.14 | 3.17 | 3.86 | +18.8% |
| Traffic | 154 | Dec 2025 to Feb 2026 | 2.74 | 7.47 | 7.46 | 8.72 | +14.3% |
| Industrial | 57 | Aug to Oct 2026 | 1.41 | 3.03 | 3.05 | 3.68 | +17.8% |
| Industrial | 57 | Dec 2025 to Feb 2026 | 2.28 | 5.87 | 5.90 | 6.97 | +15.7% |
<!-- results:types:end -->

**Reading.** Only EEA stations carry a type. The graph model leads LightGBM at all three types in both test
periods. In the summer test traffic stations are the hardest to forecast and background stations the
easiest; in winter industrial stations have the lowest error.

### Tuning

Four settings of the graph model were compared on validation loss (base: hidden 64, 2 layers, 6 epochs;
hidden 128; 3 layers; 10 epochs). Ten epochs won (0.333 against 0.343 for the base) and clears the 1%
threshold, so every final run trained for ten epochs. For LightGBM, 255 leaves with a learning rate of 0.06
and up to 500 trees won in both regions. Scores are in `results/tuning.json` and `results/baselines.json`.

## Failures and abandoned approaches

- **Open-Meteo HTTP APIs.** The historical weather API answered "Daily API request limit exceeded" after
  about 15 full-period requests (the container's egress address is shared). Replaced by reading Open-Meteo's
  own `.om` files from its AWS bucket: 216 ERA5 files of roughly 250 MB each, downloaded, sampled at station
  cells and deleted.
- **CAMS Europe came out wrong at first.** Its grid is stored north to south, unlike the other two. The
  first extraction read the wrong rows; a comparison with an API response for Berlin caught it (mean
  difference 1.6 µg/m³ instead of zero) and a grid search found the right orientation.
- **First OpenAQ download was empty.** Rows end in `\r\n`; the first parser split on `\n` only and every
  value failed to parse. Six minutes lost.
- **Shortlisting by daily file count.** A station with a file every day can still have two hours in each
  file. The first European shortlist (743 stations) produced only 316 above 80% hourly coverage, so all
  1,475 European candidates were downloaded.
- **Hyperparameter tuning in the first run.** Three trial runs were killed by a machine restart after one
  epoch. Tuning was done properly in this run (section 9).
- **A machine restart killed the first training batch** three hours into the build; nothing on disk was
  lost, but all in-flight runs were. Training now goes through a queue that skips finished runs.
- **Oracle-weather variant: not run in the first run.** It was optional and was dropped for time. The third
  run scores every model with forecast weather inputs on the weather that happened as well (Third run,
  section 5).
- **NASA image hosts** (`eoimages.gsfc.nasa.gov`) reset connections through the proxy; the texture comes from
  NASA GIBS instead.
- **Kaggle checkpoints that never restored.** Kaggle unpacks uploaded `.tar` files and refuses to send a large
  dataset as one download, so two training sessions restarted from scratch before the notebook was changed
  to name its checkpoints `.ckpt` and fetch them file by file. LightGBM also restarted from zero at each
  12-hour limit until it saved each finished horizon. The suite needed three Kaggle sessions.
- **Archived forecasts are slow to fetch.** Open-Meteo's free Previous Runs API allows about 10,000 weighted
  calls a day, so the forecast weather for the validation and test months took several days to fetch on a
  home computer, with a resume cache, before it was uploaded to Kaggle as a private dataset. A CAMS
  forecast input was not attempted: Open-Meteo keeps individual CAMS runs only from late August 2026.

## Limitations

- The winter test uses models trained on ten months of data, and Indian stations have no winter in training.
- The replay in the app covers the last 56 days of the test period with forecasts issued every 6 hours.
  Reported metrics use every hourly origin of the full three months.
- "Asia" is Japan, Korea, India, Thailand, Taiwan, Laos, Hong Kong and a handful of others. China is nearly
  absent and India lost four months of training data.
- Asia's coverage threshold is 70%, lower than Europe's 80%.
- The weather for the hours ahead is the archived IFS forecast in every third-run score, but the past 48
  hours of weather are still ERA5 reanalysis, which a live system does not have; live forecasts use IFS and
  GFS analyses instead.
- The input selection used one seed per group; `cal` missed the bar by 0.04 points and `cams` cleared it by
  0.16, both within the second run's seed-to-seed spread. The kept combination (`fwx` and `cams` without
  `cal`) was not scored during selection.
- The graph ablation, the unseen-station test, per-horizon calibration and the per-station errors in the
  app's station panel were not rerun and describe the second run's models.
- CAMS comparisons favour CAMS at long horizons (short-lead stitched series) and penalise it for being a grid
  average compared with a point; the two regions use different CAMS products.
- Outside the EEA stations, low-cost sensors and reference monitors are mixed and cannot be told apart.
- Machine romanisation of Japanese, Korean, Chinese and Thai station names is rough.
- Frame rate was measured on one laptop GPU only (an RTX 3050 Ti); slower integrated graphics are untested.
- City labels come from the nearest GeoNames city, so a station near a border can carry a city from the
  other side.

## Verification

| Check | Result |
|---|---|
| One-command re-evaluation | `make eval` rewrote `results/*.json`, the app data and the tables; `make check` reloads the shipped binaries and reproduces `results/replay_check.json` (all 10 values match). |
| Numbers in the app | The Methods page, the Terminal scoreboard and the Globe's error note import `results/*.json` at build time (the third run's `results/run3.json` for the test, winter and India scores); no metric is typed into the interface. |
| Screenshots | `node qa/screens.cjs` writes all 9 views (with the Globe in Live mode and the Live page) at 1440, 1024 and 390 px to `docs/screenshots/` (27 files), with no page errors. Each was looked at. Fixed as a result: scoreboard clipped at 1024 px, sideways overflow on the mobile terminal, chart labels colliding, table captions cut off on mobile. |
| Command bar | `node qa/commands.cjs`: every command, a typo ("MOVRS" suggests MOVERS), an unknown station and an unknown city behave as designed; history, autocomplete and number-key focus work. |
| Frame rate | `node qa/fps.cjs` → `results/frame_rate.json`: 1.22 frames per second in default mode and 1.49 in low-power mode at 1440×900. **This is Chromium's software renderer (SwiftShader) on a CPU with no GPU**, so it says nothing useful about a visitor's machine. On a laptop GPU (`node qa/fps.cjs --gpu --hz 144` → `results/frame_rate_gpu.json`, NVIDIA GeForce RTX 3050 Ti, Chrome, Direct3D 11) the globe runs at 142 frames per second in both modes, which is the 144 Hz display's limit: it keeps up with the screen, and its headroom beyond that is not measured. The app switches itself to low-power mode when the average frame takes longer than 28 ms. |
| Colour and contrast | `ml/tools/cvd_check.py` and `ml/tools/contrast_check.py` write `results/colour_check.json` and `results/contrast_check.json`. |
| Design review | Done by hand from the screenshots at all three widths. |
| Repository hygiene | No keys, raw data or model checkpoints are committed. Largest committed file: 23 MB (`web/public/data/europe/fc.f16`). Model bundles are attached to a GitHub release, not committed. |
