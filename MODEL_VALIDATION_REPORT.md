# BreatheIQ – Independent ML Model Validation Report (`MODEL_VALIDATION_REPORT.md`)

**Verification Date:** 2026-12-22 (IST)  
**Active Verified Artifact:** `predictor/ml/artifacts/cpcb_aqi_forecaster.joblib` (`2,776.46 KB`)  
**Metadata & Saved Holdout Predictions:** `predictor/ml/artifacts/model_metadata.json`, `predictor/ml/artifacts/holdout_eval_predictions.parquet`  
**Active Model Version:** `v2.1.0-purged-cpcb-202612221628` (Trained `2026-12-22T16:28:32.503987+05:30`)

---

## 1. Evaluation Methodology & Reproducibility Verification

1. **Strict Purged Split Design (`PURGE_GAP_HOURS = 72`):**
   - **Train:** `2023-01-01` – `2025-06-30` (`131,088` rows at `+1h` down to `130,806` at `+48h`).
   - **Validation (Candidate Selection & 80% Conformal Quantiles):** `2025-07-01` + `72h` embargo – `2025-12-31` (`26,058` at `+1h` down to `25,776` at `+48h`).
   - **Unseen 2026 Holdout Test:** `2026-01-01` + `72h` embargo – `2026-12-20` (`50,538` at `+1h` down to `50,256` at `+48h`).
   - No candidate or baseline features use target-time observed weather; target-time features are strictly deterministic calendar encodings (`hour`, `dayofweek`, `month`, `is_weekend`, `season_code`).
2. **Independent Prediction Reproduction:**
   - Re-executed metric calculations independently against `predictor/ml/artifacts/holdout_eval_predictions.parquet` using `scratch/reproduce_metrics_from_saved_preds.py` (`scikit-learn 1.8.0`).
   - **Result:** `all_exact_match: true` across all 6 horizons (`MAE`, `Median AE`, `P90 AE`, `RMSE`, `R²`, `Category Agreement %`).
3. **Holdout Contamination Disclosure:**
   - In the first audit iteration (`v2.0.0`), 2026 holdout metrics were inspected before adding the `72h` purge gap, live `dust` feature fix, `MovingAverage24h` baseline, and Leave-One-City-Out (LOCO) spatial gate in `v2.1.0`. No hyperparameters were tuned against the 2026 holdout, and candidate selection + residual quantiles fit strictly on 2025-H2 validation. Still, the 2026 split is no longer strictly single-use after `v2.1.0` architectural fixes; walk-forward folds and live out-of-sample CPCB monitoring comparisons below provide independent corroboration.

---

## 2. Validation Set Model & Baseline Comparison (`2025-H2`, Purged)

Selected model per horizon promotes strictly on lowest Validation MAE subject to beating `Persistence` and `SeasonalNaive` (and checked against `MovingAverage24h`):

| Horizon | Persistence MAE | Seasonal Naive MAE (24h-ago) | Moving Avg 24h MAE | Ridge Regression MAE | Random Forest MAE | HistGradientBoosting MAE | Promoted Model |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **+1h** | 6.197 | 26.996 | 28.483 | 2.553 | 1.796 | **1.742** | `HistGradientBoosting` |
| **+3h** | 17.814 | 27.006 | 29.922 | 8.984 | **4.746** | 4.765 | `RandomForestRegressor` |
| **+6h** | 31.900 | 27.018 | 31.862 | 15.842 | 10.310 | **10.116** | `HistGradientBoosting` |
| **+12h** | 45.213 | 27.039 | 35.089 | 20.621 | 17.371 | **16.482** | `HistGradientBoosting` |
| **+24h** | 27.065 | 27.065 | 39.952 | 25.456 | 25.238 | **24.333** | `HistGradientBoosting` |
| **+48h** | 36.589 | 36.589 | 45.490 | 35.019 | 35.568 | **34.316** | `HistGradientBoosting` |

*Note:* For `+24h` and `+48h`, $h$ is a multiple of 24 hours, so 24-hour Seasonal Naive matches Persistence at `t` by definition.

---

## 3. Purged 2026 Holdout Performance (24h-Rolling CPCB Scale Target)

| Horizon | Algorithm | MAE | Med AE | P90 AE | RMSE | $R^2$ | Pers. MAE | MA-24h MAE | Skill vs Pers. | Cat. Agree | High-Poll. (>200) MAE | 80% Cov. ($q_{10}, q_{90}$) | 1-Row Latency |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **+1h** | `HistGradientBoosting` | **2.192** | 1.138 | 5.087 | 4.056 | 0.9989 | 6.195 | 33.548 | +64.62% | 97.23% | 3.242 | 74.58% (`-2.43, +2.46`) | 4.216 ms |
| **+3h** | `RandomForestRegressor` | **6.506** | 3.745 | 14.961 | 11.213 | 0.9913 | 17.753 | 36.166 | +63.35% | 92.41% | 8.812 | 71.49% (`-7.26, +6.92`) | 3.859 ms |
| **+6h** | `HistGradientBoosting` | **13.647** | 8.661 | 30.924 | 21.511 | 0.9681 | 31.932 | 39.730 | +57.26% | 84.86% | 18.899 | 70.29% (`-14.49, +15.96`) | 2.453 ms |
| **+12h** | `HistGradientBoosting` | **22.686** | 14.078 | 52.563 | 35.831 | 0.9116 | 47.524 | 45.659 | +52.26% | 76.50% | 34.305 | 70.45% (`-25.93, +24.26`) | 2.552 ms |
| **+24h** | `HistGradientBoosting` | **36.809** | 21.689 | 89.874 | 57.383 | 0.7736 | 42.067 | 54.333 | +12.50% | 65.52% | 59.385 | 68.50% (`-37.50, +39.35`) | 4.536 ms |
| **+48h** | `HistGradientBoosting` | **50.708** | 31.962 | 120.892 | 74.787 | 0.6163 | 56.967 | 64.237 | +10.99% | 54.37% | 83.377 | 68.30% (`-51.70, +61.52`) | 2.952 ms |

### Unsmoothed Raw Hourly $\text{PM}_{2.5}$ Benchmark (Zero Rolling-Window Overlap)
To eliminate the mathematical `23/24`h rolling overlap inflating short-term $R^2$ on `cpcb_aqi`, models were benchmarked directly against raw unsmoothed hourly $\text{PM}_{2.5}$ on the same purged 2026 holdout:

| Horizon | Model MAE ($\mu\text{g/m}^3$) | Model $R^2$ | Persistence MAE ($\mu\text{g/m}^3$) | Persistence $R^2$ | Holdout Samples |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **+1h** | 3.902 | 0.9669 | 5.025 | 0.9542 | 50,538 |
| **+3h** | 9.417 | 0.8736 | 12.539 | 0.7724 | 50,526 |
| **+6h** | 13.537 | 0.7708 | 19.605 | 0.4996 | 50,508 |
| **+12h** | 16.041 | 0.6858 | 24.549 | 0.2799 | 50,472 |
| **+24h** | 17.172 | 0.6291 | 19.154 | 0.5317 | 50,400 |
| **+48h** | 19.778 | 0.5323 | 23.507 | 0.3293 | 50,256 |

---

## 4. Granular Error Breakdown (City, Season, Category, Walk-Forward)

### A. Holdout MAE by City (and 1h -> 48h degradation)

| City | +1h MAE | +3h MAE | +6h MAE | +12h MAE | +24h MAE | +48h MAE | +24h Skill vs Pers. |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Delhi** | 2.761 | 8.082 | 16.752 | 30.678 | 55.583 | 76.647 | +14.59% |
| **Mathura** | 2.715 | 8.058 | 17.059 | 29.675 | 52.346 | 74.414 | +6.65% |
| **Kanpur** | 2.177 | 6.072 | 12.431 | 21.408 | 36.595 | 51.593 | +18.80% |
| **Lucknow** | 1.816 | 5.450 | 10.998 | 18.983 | 30.504 | 41.883 | +15.77% |
| **Jaipur** | 1.763 | 5.784 | 12.553 | 18.299 | 25.980 | 33.056 | +9.77% |
| **Mumbai** | 1.921 | 5.590 | 12.088 | 17.073 | 19.846 | 26.657 | +6.28% |

### B. Holdout MAE by Indian Meteorological Season

| Season | +1h MAE | +3h MAE | +6h MAE | +12h MAE | +24h MAE | +48h MAE |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Winter (DJF)** | 1.862 | 5.218 | 10.980 | 18.356 | 32.997 | 48.915 |
| **Pre-Monsoon (MAM)** | 2.756 | 8.615 | 17.532 | 30.781 | 51.677 | 68.471 |
| **Monsoon (JJAS)** | 2.006 | 5.987 | 12.914 | 20.378 | 30.151 | 41.763 |
| **Post-Monsoon (ON)** | 2.126 | 5.965 | 12.565 | 20.453 | 32.386 | 43.985 |

*Finding:* Pre-Monsoon (`MAM`) produces the highest errors across horizons (`17.53` at `+6h`, `51.68` at `+24h`) due to sudden desert-dust aerosol advection events; at `Severe (>400)` levels at `+24h/+48h`, the model lags behind Persistence (`87.01` vs `72.98` at `+24h`; `145.18` vs `102.41` at `+48h`).

### C. Purged Walk-Forward Expanding Validation

| Fold (Purged 72h) | +1h MAE (Skill) | +3h MAE (Skill) | +6h MAE (Skill) | +12h MAE (Skill) | +24h MAE (Skill) | +48h MAE (Skill) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **WF-2024-H2** | 1.737 (+75.05%) | 4.848 (+75.85%) | 10.714 (+70.27%) | 16.284 (+67.83%) | 23.303 (+8.18%) | 31.705 (+6.76%) |
| **WF-2025-H1** | 5.406 (+16.54%) | 8.572 (+53.74%) | 20.004 (+39.73%) | 29.452 (+40.55%) | 50.273 (-11.09%) | 69.563 (-10.56%) |
| **WF-2025-H2** | 1.742 (+71.89%) | 4.746 (+73.36%) | 10.116 (+68.29%) | 16.482 (+63.55%) | 24.333 (+10.09%) | 34.316 (+6.21%) |

*Critical Audit Finding (`WF-2025-H1`):* Pre-monsoon spring 2025 dust plumes caused `+24h` (`-11.09%`) and `+48h` (`-10.56%`) walk-forward folds to underperform Persistence when earlier training years (`2023–2024`) were smaller and no future weather NWP forecast fields were provided.

---

## 5. Leave-One-City-Out (LOCO) Geographical Generalization

Trained iteratively on 5 cities (`2023–2025`) and evaluated completely zero-shot on the held-out 6th city (`2025-H2` purged):

| Held-Out City | +1h LOCO MAE (Skill) | +6h LOCO MAE (Skill) | +12h LOCO MAE (Skill) | +24h LOCO MAE (Pers. MAE / Skill) | +48h LOCO MAE (Pers. MAE / Skill) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **Delhi** | 2.719 (+60.10%) | 16.330 (+52.34%) | 25.805 (+47.97%) | 41.527 (47.262 / **+12.13%**) | 56.784 (64.367 / **+11.78%**) |
| **Jaipur** | 1.672 (+70.61%) | 10.723 (+61.99%) | 16.018 (+58.60%) | 23.830 (21.319 / **-11.78%**) | 35.122 (27.483 / **-27.80%**) |
| **Kanpur** | 1.854 (+69.18%) | 10.452 (+65.86%) | 17.204 (+60.95%) | 27.440 (32.786 / **+16.31%**) | 38.672 (45.950 / **+15.84%**) |
| **Lucknow** | 1.693 (+72.98%) | 9.957 (+68.90%) | 16.212 (+64.17%) | 24.160 (28.198 / **+14.32%**) | 34.294 (38.255 / **+10.35%**) |
| **Mathura** | 2.398 (+56.60%) | 13.581 (+51.26%) | 23.361 (+44.29%) | 42.009 (42.457 / **+1.06%**) | 60.820 (57.666 / **-5.47%**) |
| **Mumbai** | 2.976 (+66.62%) | 24.277 (+49.45%) | 34.846 (+48.94%) | 29.856 (22.019 / **-35.59%**) | 40.689 (30.816 / **-32.04%**) |

**Production Action Implemented (`predictor/ml/inference/predictor.py`):**  
Because LOCO proved `+24h`/`+48h` spatial extrapolation degrades below naive Persistence on unseen climatic regimes (`Mumbai -35.59%`, `Jaipur -11.78%` at `+24h`), the local ML forecaster enforces `enforce_coverage=True` and restricts serving to the **6 verified coverage cities (`Delhi, Jaipur, Kanpur, Lucknow, Mathura, Mumbai`)**. Out-of-coverage cities (e.g., Bengaluru) explicitly fall back to the Open-Meteo CAMS atmospheric model forecast.

---

## 6. Independent Live Check vs CPCB Physical Ground Monitoring Stations

Live snapshot on `2026-12-22T16:00:00+05:30` (`scratch/compare_ml_vs_live_cpcb.py`) comparing nearest CPCB CAAQMS physical stations against Open-Meteo CAMS gridded values and Local ML short-term predictions:

| City | Nearest CPCB CAAQMS Station (Dist.) | CPCB Station AQI | CAMS Regional CPCB AQI | Local ML `+1h` | Local ML `+3h` | `|CAMS - Station|` | `|ML +1h - Station|` |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Mathura** | Omex Eternity, Vrindavan - UPPCB (7.72 km) | `212.0` | `306.8` | `307.2` | `306.2` | 94.8 | 95.2 |
| **Delhi** | Chandni Chowk, Delhi - IITM (0.68 km) | `330.0` | `364.0` | `362.0` | `359.9` | 34.0 | 32.0 |
| **Mumbai** | Kurla, Mumbai - MPCB (1.63 km) | `142.0` | `182.7` | `221.9` | `185.5` | 40.7 | 79.9 |
| **Lucknow** | Lalbagh, Lucknow - CPCB (1.52 km) | `252.0` | `374.9` | `361.2` | `368.5` | 122.9 | 109.2 |
| **Kanpur** | Nehru Nagar, Kanpur - UPPCB (2.72 km) | `347.0` | `331.3` | `331.3` | `329.8` | 15.7 | 15.7 |
| **Jaipur** | Police Commissionerate, Jaipur - RSPCB (1.21 km) | `118.0` | `117.7` | `141.2` | `130.3` | 0.3 | 23.2 |

*Key Distinction:* Because the local ML models are trained on Open-Meteo CAMS gridded history (~40 km spatial resolution) rather than individual CAAQMS point sensors, local ML `+1h` closely tracks the CAMS regional grid while street-level station AQI can diverge substantially (`0.3` in Jaipur up to `122.9` in Lucknow). Both feeds remain visually separated in BreatheIQ.
