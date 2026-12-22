# BreatheIQ – Technical Viva & Interview Preparation (`VIVA_PREPARATION.md`)

This document prepares team members to defend every engineering, scientific, machine learning, security, and architectural decision in **BreatheIQ**.

---

## 1. System Architecture & Refactoring

**Q1. Why did you migrate/consolidate on Django and retire the duplicate Streamlit/root `.pkl` workflow?**  
**A:** Originally, `app.py` / `train_model.py` read and wrote root `.pkl` files (`10,000` rows, `6` features) while Django's `predictor/views.py` read `predictor/ml/*.pkl` (`1,500` rows, `8` features with incompatible `City_Code`/`Factory_Code` indices). Keeping two conflicting entry points caused broken inference (`ValueError` on `6` vs `8` features) and inconsistent AQI formulas. Consolidating on Django with layered services (`predictor/services/`), a single versioned artifact directory (`predictor/ml/artifacts/`), and archiving original `.pkl` files in `legacy_archive/` eliminates drift while keeping legacy datasets recoverable.

**Q2. How did you avoid putting business logic inside Django views?**  
**A:** Views in `predictor/views.py` handle only HTTP request/response mapping, Django form validation (`predictor/forms.py`), rate-limit decorators, and template rendering. All external HTTP retries, caching, CPCB/US AQI calculations, parallel data aggregation, ML inference, health exposure logic, and industrial sector analysis live in dedicated single-responsibility modules inside `predictor/services/` and `predictor/ml/`.

---

## 2. Scientific AQI Calculation & Unit Handling

**Q3. What was wrong with the original `calc_aqi()` in `views.py`, and how did you fix it?**  
**A:** Three critical bugs existed:
1. **Integer breakpoint gaps:** Ranges like `(0, 30)` followed by `(31, 60)` left decimal concentrations like `PM2.5 = 30.5` or `CO = 1.05` unmatched, causing the loop to fall through and return `500` (`Severe`). We replaced them with continuous piecewise segments `(0, 30] -> (30, 60]` and raised explicit errors for negative/`NaN`/`Inf` inputs while flagging out-of-range (`> upper breakpoint`) concentrations separately.
2. **CO unit mismatch:** Open-Meteo and OpenWeather return carbon monoxide in $\mu\text{g/m}^3$, whereas CPCB breakpoints require $\text{mg/m}^3$. Passing raw $\mu\text{g/m}^3$ (e.g., `461`) into a `0–50 mg/m³` scale produced bogus AQI `500`. We convert explicitly (`co_mg_m3 = co_ug_m3 / 1000.0`).
3. **Averaging periods & minimum pollutant rules:** Official CPCB NAQI requires 24-hour averages (`>= 16` valid hourly readings) for PM2.5, PM10, NO2, SO2, NH3, Pb, and 8-hour averages (`>= 6` valid hourly readings) for CO and O3, plus at least 3 pollutants with at least one particulate (PM2.5 or PM10). Instantaneous/manual readings are clearly labeled as non-official estimates rather than claiming official CPCB compliance.

**Q4. Why do you maintain separate CPCB NAQI and US EPA AQI implementations?**  
**A:** The two standards use different breakpoints, averaging conventions, and category definitions. For instance, `PM2.5 = 25 µg/m³` is `"Good"` under CPCB (`<= 30 µg/m³`) but `"Moderate"` under the May 2024 US EPA standard (`9.1–35.4 µg/m³`). Applying Indian category names to US AQI scores misleads users.

**Q5. How does the live CPCB CAAQMS feed differ from Open-Meteo Air Quality?**  
**A:** Inspecting `https://airquality.cpcb.gov.in/caaqms/iit_rss_feed_with_coordinates` revealed that its `avg` and `Hourly_sub_index` values are already CPCB sub-indices (not raw $\mu\text{g/m}^3$ concentrations), whereas `airQualityIndexValue` is the official station AQI. Open-Meteo provides global CAMS atmospheric model raw concentrations ($\mu\text{g/m}^3$) and hourly forecasts. BreatheIQ displays both side-by-side with explicit source attribution rather than mixing them.

---

## 3. Genuine Machine Learning Forecasting vs Legacy Model

**Q6. Why did you replace the original Random Forest classifier?**  
**A:** The original datasets (`10,000` and `1,500` rows) lacked timestamps, had zero clinical outcomes, derived `Risk` deterministically from `AQI`, and in `predictor/ml/` even included `AQI` as an input feature (`0.443` importance) alongside synthetic disjoint factory AQI ranges (`Textile: 50–119` up to `Power Plant: 250–349`). Moreover, classifying current `Risk` does not forecast future air quality.

**Q7. How does the new ML pipeline prevent future-data leakage?**  
**A:**
1. All lag (`1h..48h`) and rolling statistics (`6h`, `24h`) are computed strictly per city on a verified contiguous 1-hour time grid using observations $\le t$.
2. Target shifting (`y_target = cpcb_aqi.shift(-h)`) occurs strictly within each city group—never across city boundaries.
3. Future observed ERA5 weather is **excluded** from training and historical evaluation; target-time (`t + h`) features use only deterministic calendar cycles (hour/day/month sin-cos, weekend, Indian season) and static coordinates.
4. Splits are strictly chronological (`2023–2025-H1` train, `2025-H2` validation, `2026` unseen holdout test) with walk-forward folds.

**Q8. Why compare against Persistence and Seasonal Naive baselines?**  
**A:** Because air quality exhibits strong autocorrelation and diurnal cycles, a complex ML model is only justified if it outperforms simple persistence ($\hat{y}_{t+h} = \text{AQI}_t$) and seasonal naive ($\hat{y}_{t+h} = \text{AQI}_{\text{same hour yesterday}}$) on out-of-sample data. BreatheIQ promotes an ML model per horizon strictly when it beats both baselines on validation MAE.

**Q9. How are forecast uncertainty intervals computed without fake confidence percentages?**  
**A:** Rather than inventing confidence scores, we compute empirical 10th and 90th percentile quantiles ($q_{10}, q_{90}$) of out-of-sample validation residuals ($y_{\text{true}} - \hat{y}$) per horizon and form calibrated 80% prediction intervals $[\hat{y} + q_{10}, \hat{y} + q_{90}]$, verifying empirical coverage on the unseen 2026 test set.

---

## 4. Health Assessment, Industrial Analysis, Privacy & Performance

**Q10. Why does the Health Risk module not diagnose diseases like asthma or lung cancer?**  
**A:** Medical diagnosis requires clinical evaluation and patient cohort outcomes, which do not exist in environmental datasets. BreatheIQ performs evidence-based exposure risk assessment grounded in WHO 2021, CPCB, and US EPA guidelines, explains every rule triggered, separates acute effects from long-term epidemiological associations, flags severe cardiorespiratory red-flag symptoms immediately, and never persists health inputs to SQLite.

**Q11. Why does selecting a factory category in Industrial Analysis not change ambient AQI?**  
**A:** Ambient air quality measured at city monitors cannot be causally modified by a UI dropdown or attributed to a single plant without stack CEMS and dispersion modeling. BreatheIQ displays real ambient monitoring alongside sector-associated pollutant profiles, workplace vs ambient distinctions, and a separate manual measured concentration calculator.

**Q12. How is BreatheIQ optimized for a 4 GB RAM laptop and low-cost hosting?**  
**A:** Historical data uses `float32` Snappy Parquet (`4.3 MB` for `208,800` rows); ML inference uses thread-safe lazy singleton loading with CPU-friendly `HistGradientBoosting` / lightweight pipelines; Django `LocMemCache` is bounded at `MAX_ENTRIES = 600`; live requests parallelize independent Open-Meteo and CPCB fetches via `ThreadPoolExecutor`; and production Gunicorn runs `1` worker with `4` threads (`gthread`).
