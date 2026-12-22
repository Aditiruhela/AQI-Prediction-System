# BreatheIQ – ML Data Leakage & Overlap Forensic Audit (`ML_LEAKAGE_AUDIT.md`)

**Audit Date:** 2026-12-22 (IST)  
**Target Audited:** Why `+1h` $R^2 = 0.9989$ and `+3h` $R^2 = 0.9914$ occurred, complete 46-feature lineage, boundary overlap findings, and implemented remediations.

---

## 1. Executive Summary of Audit Findings

1. **Primary Cause of `R² = 0.9989` at `+1h` and `0.9914` at `+3h` — 24-Hour Rolling Target Smoothing Overlap (Verified):**
   - `cpcb_aqi` at timestamp $t$ is computed from 24-hour rolling pollutant averages $[t-23, t]$.
   - `cpcb_aqi` at $t + 1\text{h}$ uses $[t-22, t+1]$, sharing **23 out of 24 hours (95.8% overlap)** with $t$; at $t+3\text{h}$, $[t-20, t+3]$ shares **21 out of 24 hours (87.5% overlap)**.
   - Consequently, **even the naive Persistence baseline** ($\hat{y}_{t+h} = \text{AQI}_t$) achieves **$R^2 = 0.9924$ at `+1h`** and **$R^2 = 0.9439$ at `+3h`**!
   - When the 24-hour rolling overlap is removed completely by evaluating **unsmoothed raw hourly $\text{PM}_{2.5}$** and **unsmoothed instantaneous hourly AQI**, $+1\text{h}$ $R^2$ is `0.9677` (`MAE = 3.83 µg/m³` vs Persistence `5.03`) for $\text{PM}_{2.5}$ and `0.9472` for instantaneous AQI, dropping smoothly to `0.8753` / `0.8153` at `+3h`, `0.7730` / `0.6975` at `+6h`, and `0.6302` / `0.5821` at `+24h`.
2. **Boundary Leakage Defect Discovered & Fixed (`boundary_audit`):**
   - The initial `train_forecaster.py` split on `target_timestamp <= train_cut` (`2025-06-30T23:00`). Because `val_df` began immediately at `target_timestamp = 2025-07-01T00:00`, its issue-time features (`t`) fell at `2025-06-30T23:00` (`+1h`) down to `2025-06-29T00:00` (`+48h`), causing `val_df` 24h rolling windows and 48h lags to overlap `train_df` by **24–71 hours** (and `test_df` to overlap `val_df` by 24–71 hours).
   - **Fix Applied:** Enforced a strict **`PURGE_GAP_HOURS = 72`** (`48h` max lag + `24h` rolling window) on validation, test, and walk-forward issue timestamps (`df['timestamp'] > prev_cut + 72h`).
3. **Train-Serving Skew Defect Discovered & Fixed (`dust` feature):**
   - `train_forecaster.py` trained on real Open-Meteo `dust` (mean `114.86 µg/m³`, p99 `1335 µg/m³`), whereas live `air_quality_service.py` omitted `dust` and `predictor.py` hardcoded `'dust': 0.0`.
   - **Fix Applied:** `air_quality_service.py` now fetches live `dust` (`current` + `hourly`), and `predictor.py` passes real `dust` values at inference time.
4. **Future Perturbation & Leakage Tests:**
   - Implemented `test_purged_split_has_zero_rolling_or_lag_overlap` and `test_future_perturbation_invariant_and_coverage_gate` in `predictor/tests/test_ml_pipeline.py` (perturbing all observations strictly after `issue_time` by `+499/+999` leaves predictions bit-for-bit identical).

---

## 2. Rolling-Window Overlap Dissection (Purged 2026 Holdout)

| Horizon | Target: 24h-Rolling CPCB AQI (Model MAE / R²) | 24h-Rolling Persistence (MAE / R²) | Target: Unsmoothed Hourly $\text{PM}_{2.5}$ (Model MAE / R²) | Unsmoothed $\text{PM}_{2.5}$ Persistence (MAE / R²) | Target: Unsmoothed Hourly AQI (Model MAE / R²) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **+1h** | `2.192` / `0.9989` | `6.195` / `0.9924` | `3.902 µg/m³` / `0.9669` | `5.025 µg/m³` / `0.9542` | `13.337` / `0.9472` |
| **+3h** | `6.506` / `0.9913` | `17.753` / `0.9439` | `9.417 µg/m³` / `0.8736` | `12.539 µg/m³` / `0.7724` | `31.505` / `0.8153` |
| **+6h** | `13.647` / `0.9681` | `31.932` / `0.8384` | `13.537 µg/m³` / `0.7708` | `19.605 µg/m³` / `0.4996` | `43.700` / `0.6975` |
| **+12h** | `22.686` / `0.9116` | `47.524` / `0.6835` | `16.041 µg/m³` / `0.6858` | `24.549 µg/m³` / `0.2799` | `51.193` / `0.6142` |
| **+24h** | `36.809` / `0.7736` | `42.067` / `0.6714` | `17.172 µg/m³` / `0.6291` | `19.154 µg/m³` / `0.5317` | `52.030` / `0.5821` |
| **+48h** | `50.708` / `0.6163` | `56.967` / `0.4540` | `19.778 µg/m³` / `0.5323` | `23.507 µg/m³` / `0.3293` | `59.575` / `0.4901` |

---

## 3. Complete Feature Lineage Table (All 46 Features)

*(Forecast issue timestamp = $t$; target timestamp = $t + h$.)*

| # | Feature Name | Data Source | Calculation | Earliest Timestamp | Latest Input Timestamp | Issue Time | Leakage Risk | Validation Result |
|---:|:---|:---|:---|:---|:---|:---|:---|:---|
| 1 | `cpcb_aqi` | CAMS AQ | Rolling 24h/8h CPCB max sub-index ending at $t$ | $t - 23\text{h}$ | $t$ | $t$ | Target shares $24-h$ hrs with $t+h$ | Documented & purged |
| 2 | `pm2_5` | CAMS AQ | Hourly $\text{PM}_{2.5}$ at $t$ ($\mu\text{g/m}^3$) | $t$ | $t$ | $t$ | None | Passed |
| 3 | `pm10` | CAMS AQ | Hourly $\text{PM}_{10}$ at $t$ ($\mu\text{g/m}^3$) | $t$ | $t$ | $t$ | None | Passed |
| 4 | `no2` | CAMS AQ | Hourly $\text{NO}_2$ at $t$ ($\mu\text{g/m}^3$) | $t$ | $t$ | $t$ | None | Passed |
| 5 | `so2` | CAMS AQ | Hourly $\text{SO}_2$ at $t$ ($\mu\text{g/m}^3$) | $t$ | $t$ | $t$ | None | Passed |
| 6 | `co_mg_m3` | CAMS AQ | Hourly $\text{CO}$ at $t$ ($\text{mg/m}^3$) | $t$ | $t$ | $t$ | None | Passed |
| 7 | `o3` | CAMS AQ | Hourly $\text{O}_3$ at $t$ ($\mu\text{g/m}^3$) | $t$ | $t$ | $t$ | None | Passed |
| 8 | `dust` | CAMS AQ | Hourly aerosol dust at $t$ ($\mu\text{g/m}^3$) | $t$ | $t$ | $t$ | Fixed serving skew (`0.0`->live) | Passed after fix |
| 9 | `temperature_c` | ERA5 / NWP | 2m air temperature at $t$ (°C) | $t$ | $t$ | $t$ | None (issue-time only) | Passed |
| 10 | `humidity_pct` | ERA5 / NWP | 2m relative humidity at $t$ (%) | $t$ | $t$ | $t$ | None | Passed |
| 11 | `wind_speed_kmh` | ERA5 / NWP | 10m wind speed at $t$ (km/h) | $t$ | $t$ | $t$ | None | Passed |
| 12 | `wind_dir_sin` | ERA5 / NWP | $\sin(\text{deg2rad}(\text{wind\_dir}_t))$ | $t$ | $t$ | $t$ | None | Passed |
| 13 | `wind_dir_cos` | ERA5 / NWP | $\cos(\text{deg2rad}(\text{wind\_dir}_t))$ | $t$ | $t$ | $t$ | None | Passed |
| 14 | `pressure_hpa` | ERA5 / NWP | Surface pressure at $t$ (hPa) | $t$ | $t$ | $t$ | None | Passed |
| 15 | `precipitation_mm` | ERA5 / NWP | Hourly precipitation at $t$ (mm) | $t$ | $t$ | $t$ | None | Passed |
| 16–21 | `aqi_lag_{1,3,6,12,24,48}h` | Derived (CAMS) | `cpcb_aqi.shift(k)` per city | $t - 71\text{h}$ | $t - 1\text{h}$ | $t$ | Cross-split if unpurged | Purged (`72h`) |
| 22–25 | `pm25_lag_{1,3,6,24}h` | Derived (CAMS) | `pm2_5.shift(k)` per city | $t - 24\text{h}$ | $t - 1\text{h}$ | $t$ | Cross-city if ungrouped | Grouped & verified |
| 26–28 | `aqi_diff_{1,3,24}h` | Derived (CAMS) | `cpcb_aqi(t) - cpcb_aqi(t-k)` | $t - 47\text{h}$ | $t$ | $t$ | None | Passed |
| 29–30 | `aqi_roll_{mean,std}_6h` | Derived (CAMS) | Trailing 6h mean/std ending $t$ | $t - 28\text{h}$ | $t$ | $t$ | Centered window check: trailing only | Passed |
| 31–32 | `aqi_roll_{mean,std}_24h` | Derived (CAMS) | Trailing 24h mean/std ending $t$ | $t - 46\text{h}$ | $t$ | $t$ | Cross-split if unpurged | Purged (`72h`) |
| 33–34 | `pm25_roll_mean_{6,24}h` | Derived (CAMS) | Trailing 6h/24h mean ending $t$ | $t - 23\text{h}$ | $t$ | $t$ | Trailing only | Passed |
| 35 | `wind_roll_mean_6h` | Derived (ERA5) | Trailing 6h wind mean ending $t$ | $t - 5\text{h}$ | $t$ | $t$ | Trailing only | Passed |
| 36 | `temp_diff_6h` | Derived (ERA5) | `temperature_c(t) - temperature_c(t-6)` | $t - 6\text{h}$ | $t$ | $t$ | None | Passed |
| 37–38 | `latitude`, `longitude` | Geocoding | Static WGS84 city coordinates | Static | Static | $t$ | Spatial overfitting on 6 cities | LOCO audited & gated |
| 39–40 | `target_hour_{sin,cos}` | Calendar | $\sin/\cos(2\pi \cdot \text{hour}(t+h)/24)$ | Deterministic | Deterministic | $t$ | None (deterministic clock) | Passed |
| 41–42 | `target_dow_{sin,cos}` | Calendar | $\sin/\cos(2\pi \cdot \text{dow}(t+h)/7)$ | Deterministic | Deterministic | $t$ | None | Passed |
| 43–44 | `target_month_{sin,cos}` | Calendar | $\sin/\cos(2\pi \cdot (\text{month}(t+h)-1)/12)$ | Deterministic | Deterministic | $t$ | None | Passed |
| 45 | `target_is_weekend` | Calendar | `dayofweek(t+h) >= 5` | Deterministic | Deterministic | $t$ | None | Passed |
| 46 | `target_season_code` | Calendar | Indian season code of month$(t+h)$ | Deterministic | Deterministic | $t$ | None | Passed |

---

## 4. Pipeline Checklist Results

- **Preprocessing Fitted on Test Data:** None (`SimpleImputer` & `StandardScaler` fit strictly inside `RidgeRegression` pipeline on `train_df` only; `HistGradientBoosting` & `RandomForest` fit strictly on `train_df`).
- **Duplicate Train-Test Samples:** `0` (`target_timestamp` strictly monotonic and separated by `72h` purge embargo).
- **Test-Set Hyperparameter Selection:** None (`val_df` 2025-H2 selects candidate model and residual quantiles; `test_df` 2026 remains strictly holdout).
- **Future Weather Leakage:** None (only issue-time $t$ weather used; zero $t+h$ observed weather features exist).
