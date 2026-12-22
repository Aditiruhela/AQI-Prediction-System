# BreatheIQ – Machine Learning Forecasting Methodology (`ML_METHODOLOGY.md`)

**Active Model Version:** `v2.1.0-purged-cpcb-202612221628`  
**Trained At (IST):** `2026-12-22T16:28:32.503987+05:30`  
**Artifact Bundle:** `predictor/ml/artifacts/cpcb_aqi_forecaster.joblib` (`2,776.46 KB`) + `model_metadata.json` + `holdout_eval_predictions.parquet`

---

## 1. Problem Reformulation: Classification -> Multi-Horizon Time-Series Regression

The legacy system trained a static `RandomForestClassifier` on synthetic tabular datasets (`10,000` and `1,500` rows) lacking timestamps, predicting a derived `Risk` category from contemporaneous `AQI` (`feature_importance = 0.443` target leakage). That approach could neither predict future AQI nor generalize cleanly.

BreatheIQ replaces it with **direct multi-horizon regression forecasting** predicting future CPCB-scale AQI (`cpcb_aqi`) at:
$$h \in \{+1\text{h}, +3\text{h}, +6\text{h}, +12\text{h}, +24\text{h}, +48\text{h}\}$$

---

## 2. Historical Dataset & Target Construction

- **Sources:** Open-Meteo Air Quality (CAMS Global) + Open-Meteo Historical Weather (ERA5), CC-BY 4.0.
- **Coverage:** `2023-01-01T00:00:00+05:30` to `2026-12-20T23:00:00+05:30` (`34,800` hourly rows × `6` cities = `208,800` rows; `4.3 MB` Snappy Parquet using `float32`).
- **Cities:** Delhi, Mathura, Mumbai, Lucknow, Kanpur, Jaipur.
- **Target Variable (`cpcb_aqi`):** Computed chronologically per city on a regular 1-hour grid using CPCB 24-hour (`>= 16h` valid) windows for `PM2.5`, `PM10`, `NO2`, `SO2` and 8-hour (`>= 6h` valid) windows for `CO` ($\text{mg/m}^3$) and `O3`, requiring $\ge 3$ pollutants including `PM2.5` or `PM10`.

---

## 3. Feature Engineering & Leakage Prevention (46 Features)

All dynamic features are strictly bounded at issue time $\le t$, grouped by `city` so lag/target shifts never cross city boundaries:
- **Issue-Time Conditions ($t$):** `cpcb_aqi`, `pm2_5`, `pm10`, `no2`, `so2`, `co_mg_m3`, `o3`, `dust`, `temperature_c`, `humidity_pct`, `wind_speed_kmh`, `wind_dir_sin`, `wind_dir_cos`, `pressure_hpa`, `precipitation_mm`.
- **Past Lags ($\le t$):** `aqi_lag_{1,3,6,12,24,48}h`, `pm25_lag_{1,3,6,24}h`.
- **First-Order Deltas & Rolling Statistics ($\le t$):** `aqi_diff_{1,3,24}h`, `aqi_roll_{mean,std}_{6,24}h`, `pm25_roll_mean_{6,24}h`, `wind_roll_mean_6h`, `temp_diff_6h`.
- **Spatial Coordinates:** `latitude`, `longitude`.
- **Deterministic Target-Time Calendar Cycles ($t + h$):** `target_hour_{sin,cos}`, `target_dow_{sin,cos}`, `target_month_{sin,cos}`, `target_is_weekend`, `target_season_code`.
- **No Future Observed Weather Leakage:** Future ERA5 observed meteorology at $t + h$ is strictly excluded from training, validation, and testing.

---

## 4. Chronological Splits & Model Selection Policy

- **Train Split:** `2023-01-01` – `2025-06-30` (`131,088` at +1h down to `130,806` at +48h)
- **Validation Split (Model Selection + Residual Calibration):** `2025-07-01` + `72h` embargo – `2025-12-31` (`26,058` at +1h down to `25,776` at +48h)
- **Holdout Test Split (Unseen Year):** `2026-01-01` + `72h` embargo – `2026-12-20` (`50,538` at +1h down to `50,256` at +48h)
- **Walk-Forward Folds:** `WF-2024-H2`, `WF-2025-H1`, `WF-2025-H2` (each separated by `PURGE_GAP_HOURS = 72`).

**Promotion Rule:** Six candidates/baselines (`Persistence`, `SeasonalNaive`, `MovingAverage24h`, `RidgeRegression`, `RandomForestRegressor`, `HistGradientBoosting`) are evaluated per horizon. An ML model is promoted ONLY if it achieves strictly lower Validation MAE than BOTH `Persistence` and `SeasonalNaive`.

---

## 5. Verified Holdout Test Results (Unseen 2026 Year, Purged 72h, $N = 50,256\text{–}50,538$)

| Horizon | Selected Model | Test MAE | Persistence MAE | Seasonal Naive MAE | Skill vs Persistence | Test RMSE | Test $R^2$ | 80% Interval Coverage | Latency (1 row) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **+1h** | `HistGradientBoosting` | **2.192** | 6.195 | 42.103 | +64.62% | 4.056 | 0.9989 | 74.58% | 4.22 ms |
| **+3h** | `RandomForestRegressor` | **6.506** | 17.753 | 42.096 | +63.35% | 11.213 | 0.9913 | 71.49% | 3.86 ms |
| **+6h** | `HistGradientBoosting` | **13.647** | 31.932 | 42.085 | +57.26% | 21.511 | 0.9681 | 70.29% | 2.45 ms |
| **+12h** | `HistGradientBoosting` | **22.686** | 47.524 | 42.072 | +52.26% | 35.831 | 0.9116 | 70.45% | 2.55 ms |
| **+24h** | `HistGradientBoosting` | **36.809** | 42.067 | 42.067 | +12.50% | 57.383 | 0.7736 | 68.50% | 4.54 ms |
| **+48h** | `HistGradientBoosting` | **50.708** | 56.967 | 56.967 | +10.99% | 74.787 | 0.6163 | 68.30% | 2.95 ms |

### City-Wise Test MAE Breakdown (2026 Purged Holdout)

| City | +1h MAE | +3h MAE | +6h MAE | +12h MAE | +24h MAE | +48h MAE |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Delhi** | 2.761 | 8.082 | 16.752 | 30.678 | 55.583 | 76.647 |
| **Mathura** | 2.715 | 8.058 | 17.059 | 29.675 | 52.346 | 74.414 |
| **Kanpur** | 2.177 | 6.072 | 12.431 | 21.408 | 36.595 | 51.593 |
| **Lucknow** | 1.816 | 5.450 | 10.998 | 18.983 | 30.504 | 41.883 |
| **Jaipur** | 1.763 | 5.784 | 12.553 | 18.299 | 25.980 | 33.056 |
| **Mumbai** | 1.921 | 5.590 | 12.088 | 17.073 | 19.846 | 26.657 |

---

## 6. Uncertainty Intervals & Known Limitations

- **Empirical Residual Intervals:** 80% intervals $[\hat{y} + q_{10}, \hat{y} + q_{90}]$ are calibrated from 2025-H2 purged validation residuals (`q10 = -2.433`, `q90 = +2.459` at +1h up to `q10 = -51.695`, `q90 = +61.524` at +48h). On unseen 2026 winter spikes, observed coverage ranges between `68.30%` and `74.58%`.
- **24h Rolling Smoothing & Raw $\text{PM}_{2.5}$ Benchmark:** Because CPCB AQI aggregates 24h rolling pollutant windows, short-term `+1h` $R^2 = 0.9989$ partly reflects 23/24h window overlap (Persistence $R^2 = 0.9924$). Unsmoothed hourly $\text{PM}_{2.5}$ regression achieves MAE `3.902 µg/m³` ($R^2 = 0.9669$) at `+1h` and `17.172 µg/m³` ($R^2 = 0.6291$) at `+24h`.
- **Spatial Coverage Gate (LOCO):** Leave-One-City-Out validation showed `+24h` spatial extrapolation degrades below Persistence in unseen climates (`Mumbai -35.59%`, `Jaipur -11.78%`). Therefore, local ML forecasts serve only the `6` verified coverage cities (`Delhi, Jaipur, Kanpur, Lucknow, Mathura, Mumbai`), while other locations display Open-Meteo CAMS external forecasts.
