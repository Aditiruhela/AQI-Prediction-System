# BreatheIQ – Independent Data Provenance Report (`DATA_PROVENANCE_REPORT.md`)

**Verification Date:** 2026-12-22 (IST)  
**Target Artifact Audited:** `data/processed/historical_aqi_weather.parquet`

---

## 1. Structural & Integrity Verification

Independent inspection via `scratch/audit_parquet.py` verified:
- **File Exists:** Yes (`4,511,639` bytes / `4.30 MB`, Snappy-compressed Parquet)
- **Exact Row Count:** `208,800` rows (`34,800` hourly rows × `6` cities)
- **Columns (`20`):** `timestamp` (`datetime64[us, Asia/Kolkata]`), `pm2_5`, `pm10`, `no2`, `so2`, `o3`, `dust`, `co_mg_m3`, `temperature_c`, `humidity_pct`, `wind_speed_kmh`, `wind_direction_deg`, `pressure_hpa`, `precipitation_mm`, `latitude`, `longitude`, `cpcb_aqi` (all `float32`), `city`, `state` (`category`), `cpcb_is_official_window` (`bool`)
- **Unique Cities (`6`):** `Delhi`, `Jaipur`, `Kanpur`, `Lucknow`, `Mathura`, `Mumbai`
- **Temporal Coverage:** `2023-01-01T00:00:00+05:30` through `2026-12-20T23:00:00+05:30`
- **Yearly Coverage Per City:**
  - `2023`: `8,760` rows (01 Jan – 31 Dec)
  - `2024`: `8,784` rows (leap year, 01 Jan – 31 Dec)
  - `2025`: `8,760` rows (01 Jan – 31 Dec)
  - `2026`: `8,496` rows (01 Jan – 20 Dec)
- **Missing Timestamps / Gaps:** `0` non-hourly gaps across all 6 cities
- **Duplicate `(city, timestamp)` Rows:** `0`
- **Null Values:** `0` nulls in all 13 pollutant & meteorological columns; `90` nulls in `cpcb_aqi` (`15` hours per city at `2023-01-01 00:00..14:00` before the CPCB 16-of-24-hour completeness minimum is reached)
- **Negatives / NaN / Inf:** `0` across all pollutant and numeric columns
- **Artificial Flatlines:** Maximum consecutive identical `pm2_5` run is `3–5` hours (`0` flatlines $\ge 12$ hours)

---

## 2. Pollutant & Meteorological Distributions Observed

| Column | Unit | Min | P01 | Median (P50) | Mean | P99 | Max |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `pm2_5` | $\mu\text{g/m}^3$ | 1.60 | 10.10 | 44.20 | 55.27 | 194.60 | 581.10 |
| `pm10` | $\mu\text{g/m}^3$ | 2.00 | 13.20 | 78.00 | 120.58 | 782.30 | 2,957.90 |
| `no2` | $\mu\text{g/m}^3$ | 0.00 | 0.80 | 15.20 | 22.04 | 102.00 | 280.30 |
| `so2` | $\mu\text{g/m}^3$ | 0.30 | 2.50 | 13.30 | 17.99 | 86.30 | 424.60 |
| `co_mg_m3` | $\text{mg/m}^3$ | 0.065 | 0.125 | 0.420 | 0.549 | 2.264 | 12.074 |
| `o3` | $\mu\text{g/m}^3$ | 0.00 | 3.00 | 78.00 | 91.11 | 260.00 | 930.00 |
| `dust` | $\mu\text{g/m}^3$ | 0.00 | 0.00 | 18.00 | 114.86 | 1,335.00 | 5,132.00 |
| `cpcb_aqi` | Index | 19.53 | 39.92 | 130.26 | 158.55 | 500.00 | 500.00 |
| `temperature_c` | °C | 2.90 | 7.90 | 26.60 | 25.52 | 41.10 | 47.00 |
| `humidity_pct` | % | 3.00 | 12.00 | 67.00 | 63.34 | 99.00 | 100.00 |
| `wind_speed_kmh` | km/h | 0.00 | 0.80 | 7.70 | 8.53 | 23.50 | 42.60 |

*Note on high `pm10`/`dust` maxima:* `pm10 = 2,957.9` and `dust = 5,132.0` reflect real severe pre-monsoon dust storm plumes modeled in CAMS Global over North-West India (no artificial clamping or distortion).

---

## 3. Direct Provider Cross-Check (36 Random Samples)

- **Script:** `scratch/verify_36_samples.py` (`seed=42`, 6 random timestamps per city across `2023–2026`).
- **Endpoints Queried Directly:**
  - `https://air-quality-api.open-meteo.com/v1/air-quality`
  - `https://archive-api.open-meteo.com/v1/archive`
- **Result:** **`36 / 36` exact matches (`0` mismatches)** across `pm2_5`, `pm10`, `co_mg_m3` ($\text{CO}_{\mu\text{g/m}^3} / 1000$), `temperature_c`, and `humidity_pct`.

---

## 4. Scientific Nature & Provenance Classification

- **What this dataset IS:** Gridded hourly atmospheric composition reanalysis/forecast archive (**Copernicus Atmosphere Monitoring Service – CAMS Global** via Open-Meteo, ~40 km grid) paired with **ECMWF ERA5** meteorological reanalysis (~25 km grid), CC-BY 4.0.
- **What this dataset is NOT:** It is **not** ground-level physical CAAQMS sensor measurements. CPCB CAAQMS live station feeds (`https://airquality.cpcb.gov.in/caaqms/iit_rss_feed_with_coordinates`) provide real-time sub-indices without a free unauthenticated 4-year bulk hourly archive.
- **Imputation & Fallback Audit:** In `data_ingestion.py`, `ffill().bfill()` was applied strictly to static geographic labels (`city`, `state`, `latitude`, `longitude`) after hourly reindexing—**never** to pollutant or meteorological time series. Any missing hourly pollutant reads remain `NaN` and are respected by CPCB's `min_periods=16` (24h) and `min_periods=6` (8h) completeness rules.
