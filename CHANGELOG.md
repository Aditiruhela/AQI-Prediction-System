# Changelog

## [2.0.0] – 2026-12-22 (End-to-End Audit & Production Refactor)

### Security & Configuration
- Removed hardcoded WAQI, OpenWeather, and Django `SECRET_KEY` credentials from active source code (`predictor/views.py`, `myproject/settings.py`).
- Added `.env.example`, environment-driven `myproject/settings.py`, `Asia/Kolkata` timezone, `SensitiveDataFilter` log redaction, per-IP rate limiting, HTTPS enforcement on upstream calls, and production `--deploy` security toggles.
- Expanded `.gitignore` to exclude `.env`, `.venv`, `db.sqlite3`, `staticfiles/`, and raw data caches.

### Architecture & Database
- Consolidated on Django 5 as the primary production web application; archived legacy `.pkl` files safely under `legacy_archive/` and marked `app.py` / `train_model.py` as legacy reference prototypes.
- Refactored `predictor/` into modular services (`predictor/services/`), validated Django forms (`predictor/forms.py`), ML pipeline (`predictor/ml/`), management commands (`predictor/management/commands/`), and 10 indexed ORM models (`predictor/models.py` + `0001_initial.py`).

### Environmental APIs & Scientific AQI
- Integrated Open-Meteo Geocoding, Open-Meteo Air Quality, Open-Meteo Weather, and CPCB CAAQMS live station feed with timeouts, exponential retries, bounded caching, and stale fallbacks.
- Fixed CPCB integer breakpoint gaps returning bogus `500`, CO unit conversions ($\mu\text{g/m}^3 \to \text{mg/m}^3$), negative/`NaN`/`Inf` validation, averaging window checks, and removed artificial `999` fallbacks.
- Separated Indian CPCB NAQI and US EPA AQI (May 2024 $\text{PM}_{2.5}$) implementations.

### Machine Learning Forecasting
- Ingested `208,800` hourly historical air quality & ERA5 weather rows (`2023-01-01` to `2026-12-20`) across 6 Indian cities into a `4.3 MB` Snappy Parquet archive.
- Built leak-free 46-feature chronological regression models (`+1h, +3h, +6h, +12h, +24h, +48h`) outperforming Persistence and Seasonal Naive baselines across all horizons on unseen 2026 holdout data (`HistGradientBoosting` / `RandomForestRegressor`, `2.78 MB` bundle).

### Health, Industrial, UI/UX & Testing
- Replaced static disease dicts with evidence-based WHO/CPCB/EPA exposure risk scoring across 7 population groups, red-flag symptom checks, and zero DB storage of medical profiles.
- Built missing `result.html`, plus `forecast.html`, `industrial.html`, `model_insights.html`, and responsive Bootstrap 5 + Chart.js UI with keyboard-accessible geocoding autocomplete.
- Added 34 automated tests (unit, mocked APIs, ML leakage, security, database, views, plus opt-in live API smoke test) and Render deployment configs (`render.yaml`, `Procfile`, `gunicorn.conf.py`, `runtime.txt`).
