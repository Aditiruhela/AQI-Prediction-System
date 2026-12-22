# BreatheIQ – Resume & Portfolio Project Description (`RESUME_PROJECT_DESCRIPTION.md`)

## Concise Project Title
**BreatheIQ – AI-Based Air Quality Forecasting & Personalized Health Risk Assessment Platform**

## Verified Tech Stack
`Python 3.11` • `Django 5` • `scikit-learn` • `Pandas / PyArrow` • `SQLite` • `Open-Meteo APIs (CAMS / ERA5)` • `CPCB CAAQMS` • `Bootstrap 5` • `Chart.js` • `WhiteNoise` • `Gunicorn`

---

## Resume Bullet Points (Verified & Measurable)

- **Architected and refactored a production-ready Django environmental intelligence platform**, migrating fragmented Streamlit/Django scripts into modular domain services, 10 indexed ORM models, and validated forms—reducing uncached multi-provider API bundle fetch latency via 3-way `ThreadPoolExecutor` concurrency and bounded caching (`~111–136 ms` cached page responses).
- **Engineered a scientifically compliant Indian National AQI (CPCB) & US EPA AQI (2024) engine**, eliminating breakpoint decimal gaps, $\text{CO}$ unit mismatches ($\mu\text{g/m}^3 \to \text{mg/m}^3$), and fabricated error values (`999`), while enforcing 24h/8h averaging windows and $\ge 3$-pollutant rules across live CPCB monitoring stations and Open-Meteo telemetry.
- **Built an end-to-end chronological ML AQI forecasting pipeline (`+1h` to `+48h`)** on `208,800` hourly atmospheric and ERA5 weather records (`2023–2026`) across 6 Indian cities with zero target or future-weather leakage; `HistGradientBoosting` and `RandomForestRegressor` reduced unseen 2026 holdout MAE from `6.18 -> 2.19` (`+1h`, $R^2=0.9989$), `17.71 -> 6.49` (`+3h`, $R^2=0.9914$), `31.86 -> 13.62` (`+6h`), `47.43 -> 22.63` (`+12h`), `42.10 -> 36.77` (`+24h`), and `56.95 -> 50.64` (`+48h`) inside a `2.78 MB` lazy-loaded artifact (`46.7 MB` boot RSS, `185.9 MB` peak RSS).
- **Designed a privacy-preserving, evidence-based health risk & industrial exposure engine** grounded in WHO 2021, CPCB, and US EPA guidelines across 7 population groups with zero persistence of medical inputs, red-flag symptom overrides, and `34` automated unit, security, and live API tests.

---

## Short Interview Pitch (60 Seconds)

> "BreatheIQ is an air quality forecasting and exposure-risk platform built with Django and scikit-learn. When I audited the initial prototype, I found conflicting `.pkl` models causing silent inference failures, integer gaps in CPCB breakpoints returning bogus `500` scores, fabricated `999` error fallbacks, hardcoded API keys, and unsupported disease diagnoses. I consolidated the app onto a modular Django architecture, integrated keyless Open-Meteo and live CPCB monitoring station feeds with parallel fetching and bounded caching, ingested 4 years (`208,800` hourly rows) of historical pollutant and weather data to train leak-free multi-horizon regressors (`+1h` MAE `2.19` vs `6.18` persistence baseline on the 2026 holdout year), and replaced static disease lists with a privacy-first WHO/CPCB exposure assessment engine verified by 34 automated tests."
