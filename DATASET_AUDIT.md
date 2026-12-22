# BreatheIQ – Dataset Audit & Historical Data Provenance (`DATASET_AUDIT.md`)

**Audit Date:** 2026-12-22 (IST)

---

## 1. Legacy Datasets Audited

Two distinct `.pkl` DataFrames were found in the original repository (now safely preserved under `legacy_archive/`):

### A. Root Dataset (`legacy_archive/training_dataset.pkl`)
- **Records & Columns:** `10,000` rows × `11` columns (`City`, `Factory_Type`, `AQI`, `PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `Risk`, `City_Code`, `Factory_Code`)
- **Missing Values / Exact Duplicates:** `0` nulls, `0` exact duplicates
- **Cities (8):** Chennai (1,313), Kolkata (1,286), Ahmedabad (1,261), Mumbai (1,249), Delhi (1,243), Lucknow (1,218), Kanpur (1,218), Hyderabad (1,212)
- **Factories (6):** Textile (1,708), Industrial (1,694), Cement (1,671), Chemical (1,648), Power Plant (1,641), Steel (1,638)
- **Numeric Ranges:**
  - `AQI`: 38–289 (mean 123.06, std 36.77)
  - `PM2.5`: 6–335 (mean 103.81)
  - `PM10`: 10–728 (mean 200.14)
  - `NO2`: 5–218 (mean 54.56)
  - `SO2`: 2–158 (mean 30.05)
  - `CO`: 0.1–7.9 (mean 2.00)
- **Class Distribution (`Risk`):** `Unhealthy` (6,623), `Moderate` (2,989), `Hazardous` (370), `Healthy` (18)
- **Timestamps / Clinical Outcomes:** **None.** Zero temporal columns; zero patient-level clinical or diagnostic outcomes.
- **Label Provenance & Leakage:** `Risk` was deterministically generated from `AQI` via `get_risk(aqi)` (`<=50 Healthy`, `<=100 Moderate`, `<=200 Unhealthy`, `>200 Hazardous`). `AQI` tracks closely with the linear combination `0.35*PM2.5 + 0.25*PM10 + 0.15*NO2 + 0.10*SO2 + 8*CO` (mean absolute diff `9.79`), indicating synthetic/derived AQI rather than CPCB breakpoint calculation.

### B. Django ML Dataset (`legacy_archive/ml_legacy_copy/training_dataset.pkl`)
- **Records & Columns:** `1,500` rows × `11` columns (same column names)
- **Missing Values / Duplicates:** `0` nulls, `0` exact duplicates
- **Cities (7):** Chennai (244), Lucknow (233), Mumbai (226), Kanpur (216), Kolkata (210), Surat (188), Delhi (183). Notice mismatch with root dataset (`Surat` present; `Ahmedabad`, `Hyderabad` absent).
- **Factories (5):** Chemical (312), Steel (311), Textile (303), Cement (288), Power Plant (286)
- **Synthetic Generation Artifacts:**
  - Each `Factory_Type` sits inside rigid artificial AQI intervals: `Textile` `[50, 119]`, `Cement` `[120, 199]`, `Steel` `[180, 259]`, `Chemical` `[200, 299]`, `Power Plant` `[250, 349]`.
  - `CO` (`0.30`–`2.50`) is statistically uncorrelated with `AQI` ($r = 0.0190$) and `PM2.5` ($r = -0.0013$), confirming uniform random sampling.
- **Severe Target Leakage in `predictor/ml/model.pkl`:** The legacy Random Forest (`n_features_in_=8`) uses `AQI` itself as an input feature (`feature_importance = 0.443`) to predict `Risk = get_risk(AQI)`.
- **Timestamps / Clinical Outcomes:** **None.**

### Legacy Suitability Verdict
Neither legacy `.pkl` dataset can support:
1. Genuine future AQI forecasting (no timestamps, no sequential ordering, synthetic factory banding).
2. Clinical disease prediction (no patient outcomes, no medical histories, no clinical cohort provenance).

---

## 2. Legitimate Historical Air Quality & Weather Data Integrated

To build a genuine, reproducible time-series forecasting pipeline within free, zero-key, hardware-friendly constraints:

### Primary Historical Sources
1. **Open-Meteo Air Quality Historical Archive (CAMS Global Atmospheric Composition)**
   - **Endpoint:** `https://air-quality-api.open-meteo.com/v1/air-quality`
   - **License:** CC-BY 4.0 (Open-Meteo / Copernicus Atmosphere Monitoring Service)
   - **Verified Availability:** Mid-August 2022 onwards (hourly resolution)
   - **Variables:** `pm2_5`, `pm10`, `carbon_monoxide` (converted $\mu\text{g/m}^3 \to \text{mg/m}^3$), `nitrogen_dioxide`, `sulphur_dioxide`, `ozone`, `dust`
2. **Open-Meteo Historical Weather API (ERA5 Reanalysis)**
   - **Endpoint:** `https://archive-api.open-meteo.com/v1/archive`
   - **License:** CC-BY 4.0 (Copernicus Climate Change Service ERA5)
   - **Variables:** `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`, `wind_direction_10m`, `surface_pressure`, `precipitation`

### Coverage & Cities Ingested
- **Date Range:** `2023-01-01` to `2026-12-20` (~3.97 years of continuous hourly records per city, IST `Asia/Kolkata`)
- **Initial Cities (6 Major North/West Indian Cities):** Delhi, Mathura, Mumbai, Lucknow, Kanpur, Jaipur
- **Storage Format:** Compact chunked Parquet (`data/processed/historical_aqi_weather.parquet`) with `float32` numeric precision for 4 GB RAM efficiency.
- **Target Variable:** Rolling 24h/8h CPCB-scale AQI computed strictly from historical pollutant series (validating 16/24h & 6/8h completeness windows) and shifted chronologically per city (`t+1h`, `t+3h`, `t+6h`, `t+12h`, `t+24h`, `t+48h`) with zero cross-city leakage.

### Known Limitations & Scientific Transparency
- **Gridded Model Reanalysis vs Ground Sensor Stations:** CAMS Global (~40 km) and ERA5 (~25 km) represent regional gridded atmospheric reanalysis rather than street-level CAAQMS point sensors; localized roadside or industrial plume spikes can exceed gridded means.
- **Real-Time Ground Validation:** Live dashboard lookups pair Open-Meteo regional estimates with nearest live CPCB CAAQMS monitoring station observations (when within 65 km in India) and label both distinctly.
- **Clinical Health Outcomes:** No public clinical patient-level cohort dataset exists in the repository; therefore, BreatheIQ performs evidence-based personalized exposure risk assessment grounded in WHO/CPCB/EPA guidelines rather than claiming clinical diagnosis.
