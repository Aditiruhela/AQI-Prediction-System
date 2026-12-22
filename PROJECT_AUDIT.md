# BreatheIQ – Complete Project Audit (`PROJECT_AUDIT.md`)

**Audit Date:** 2026-12-22 (IST)  
**Repository:** `https://github.com/Aditiruhela/AQI-Prediction-System.git`  
**Audited Commit:** `00c2f94` (`Updated project UI and added new features`)  
**Backup Snapshot:** Preserved in local scratch backup and archived legacy directory prior to refactoring.

---

## 1. Executive Summary

The repository contains two disconnected prototypes sharing one workspace:
1. A **Streamlit prototype** (`app.py`, `train_model.py`) reading/writing root-level `.pkl` artifacts (`model.pkl`, `city_mapping.pkl`, `factory_mapping.pkl`, `training_dataset.pkl`).
2. A **Django 5 web application** (`myproject/`, `predictor/`) reading separate `.pkl` artifacts inside `predictor/ml/` and calling external APIs (`api.waqi.info`, `api.openweathermap.org`) directly inside `predictor/views.py`.

While the Django UI (`base.html`, `home.html`, `predict.html`, `disease.html`, `about.html`, `contact.html`) established the **BreatheIQ** visual identity, critical scientific, security, architectural, ML, and functional defects prevent the system from working reliably or defensibly in production.

---

## 2. Original Entry Points & Dependency Map

| Component | Entry Point | Reads / Depends On | Status at Audit |
| :--- | :--- | :--- | :--- |
| Django App | `manage.py` -> `myproject/urls.py` -> `predictor/urls.py` | `predictor/views.py`, `predictor/ml/*.pkl`, `predictor/templates/predictor/*.html`, WAQI & OpenWeather APIs | Starts cleanly (`manage.py check`), `/result/` crashes (`TemplateDoesNotExist`), `/disease/` ML predict silently fails |
| Streamlit App | `app.py` | Root `model.pkl`, `city_mapping.pkl`, `factory_mapping.pkl`, `training_dataset.pkl` | Uses arbitrary linear AQI formula, non-clinical disease dicts |
| Streamlit Trainer | `train_model.py` | CSV upload -> overwrites root `*.pkl` | Generates `Risk` from `AQI` thresholds, trains classifier |
| Database | `db.sqlite3` | `predictor/models.py` (empty) | 0 bytes; zero migrations or tables |

---

## 3. Confirmed Issues Register (25 Verified Findings)

### Critical Severity

| ID | Issue | Root Cause | Affected Files | Proposed Fix |
| :--- | :--- | :--- | :--- | :--- |
| **AUD-01** | **Hardcoded third-party API credentials & Django `SECRET_KEY` in source** | `AQICN_TOKEN`, `WEATHER_KEY`, and `SECRET_KEY` are committed directly in Python source (`views.py` L232, L253, L342; `settings.py` L23), and `OpenWeather` is called over plaintext `http://`. | `predictor/views.py`, `myproject/settings.py` | Move all secrets to environment variables (`os.environ` / `.env`), provide `.env.example`, enforce HTTPS, remove hardcoded keys, and require owner-side key rotation. |
| **AUD-02** | **Broken ML inference & silent failure (`ValueError`)** | `predictor/ml/model.pkl` expects **8 features** (`['City_Code', 'Factory_Code', 'AQI', 'PM2.5', 'PM10', 'NO2', 'SO2', 'CO']`), while `views.py` L291 passes **6 features** (`[factory_code, pm25, pm10, no2, so2, co]`). Broad `except:` swallows the error as `"Prediction Error"`, and `disease.html` never renders `result.ml`. | `predictor/views.py` L287–329, `predictor/ml/model.pkl`, `predictor/templates/predictor/disease.html` | Replace legacy classifier with a genuine time-series ML forecasting pipeline (`predictor/ml/`), strict feature schema validation, lazy model loading, and transparent Model Insights UI. |
| **AUD-03** | **Missing `result.html` template (`TemplateDoesNotExist`)** | `views.py` `result()` (L364) renders `predictor/result.html`, which does not exist in `predictor/templates/predictor/`. Navigation links to `/predict/` and `/result/` were also commented out in `base.html`. | `predictor/views.py` L364, `predictor/templates/predictor/base.html` | Implement responsive City Comparison (`result.html` / `/compare/`) and Live AQI Dashboard (`predict.html`), and restore complete navigation. |
| **AUD-04** | **Decimal CPCB breakpoint gaps produce bogus AQI 500** | `calc_aqi()` defines discrete integer intervals (`(0, 30)`, `(31, 60)`, `(61, 90)`, `(1.0, 2.0)` with `(1.1, 2.0)`, etc.). Any float between `30 < C < 31` or `1.0 < CO < 1.1`, negative input, or `C > 500` exits the loop and hits `return 500`. | `predictor/views.py` L25–89 | Implement continuous CPCB piecewise breakpoints `(0..30]`, `(30..60]`, validate negative/`NaN`/`Inf` inputs, enforce averaging-window and 3-pollutant minimum rules, and separate CPCB vs US EPA AQI standards. |
| **AUD-05** | **API failure fabricates AQI = `999`** | `result()` assigns `aqi = 999` whenever WAQI returns non-`ok` or throws an exception (`views.py` L349–351), categorizing failed lookups as `"Severe"` and distorting rankings. | `predictor/views.py` L339–366 | Never fabricate AQI numbers (`0`, `500`, `999`). Return explicit `Data Unavailable` / cached last-known timestamped status and exclude invalid readings from rankings. |
| **AUD-06** | **No genuine future forecasting & target/synthetic data leakage** | Both models classify static `Risk = get_risk(AQI)` from contemporaneous pollutants (`predictor/ml/model.pkl` even includes `AQI` as an input feature). Both datasets lack timestamps, and `predictor/ml/training_dataset.pkl` encodes synthetic factory-band AQI ranges (`Textile: 50–119` up to `Power Plant: 250–349`). | `train_model.py`, `training_dataset.pkl`, `predictor/ml/training_dataset.pkl`, `predictor/ml/model.pkl` | Ingest legitimate multi-year historical air quality + weather data, build chronological lag/rolling regression models for `t+1h..t+48h`, evaluate against baselines, and clearly separate API forecasts from local ML forecasts. |

### High Severity

| ID | Issue | Root Cause | Affected Files | Proposed Fix |
| :--- | :--- | :--- | :--- | :--- |
| **AUD-07** | **Duplicate & conflicting ML models, datasets, and mappings** | Root has 10,000-row dataset, 8 cities, 6 factories, 6-feature RF (`7.64 MB`). `predictor/ml/` has 1,500-row dataset, 7 cities (`Surat` instead of `Ahmedabad`/`Hyderabad`), 5 factories with inverted codes, 8-feature RF (`466 KB`). `views.py` hardcodes a 3rd list of 6 cities (`Bhopal`, `Jaipur`). | Root `*.pkl`, `predictor/ml/*.pkl`, `app.py`, `train_model.py`, `predictor/views.py` | Archive legacy `.pkl` files safely; establish one authoritative `predictor/ml/artifacts/` store with versioned JSON metadata & schema. |
| **AUD-08** | **Unscientific hardcoded disease diagnosis & static precautions** | `diseases()` and `precautions_by_disease()` map AQI tiers directly to medical diagnoses (`Asthma attacks`, `Bronchitis`, `Heart diseases`) and home remedies without patient context, clinical outcomes, or disclaimers. | `predictor/views.py` L97–220, `app.py` L20–50 | Replace with evidence-based Personalized Health Risk Assessment backed by version-controlled WHO/CPCB/EPA knowledge rules, optional non-persisted profile, sensitive-group guidance, and medical disclaimers. |
| **AUD-09** | **Conflicting AQI formulas & category standards across pages** | `app.py` uses `0.35*PM2.5 + 0.25*PM10 + ...`; `views.py` uses integer-gapped CPCB; `predict.html` applies US-style `<=150 Unhealthy` labels to WAQI/CPCB values; `train_model.py` uses `Healthy/Moderate/Unhealthy/Hazardous`. | `app.py`, `train_model.py`, `predictor/views.py`, `predictor/templates/predictor/predict.html` | Centralize CPCB NAQI and US EPA AQI calculators in `predictor/services/aqi_calculator.py` with explicit standard labels everywhere. |
| **AUD-10** | **CO unit mismatch risk (OpenWeather `μg/m³` vs CPCB `mg/m³`)** | OpenWeather returns `co` in `μg/m³`, while CPCB breakpoints expect `mg/m³`. Passing OpenWeather `co` directly into `calc_aqi` triggers false AQI 500. | `predictor/views.py` L261 | Explicitly convert units (`co_mg_m3 = co_ug_m3 / 1000.0`) inside provider parsers and display units consistently. |
| **AUD-11** | **Incomplete `requirements.txt` & missing runtime deps** | Only 5 packages listed (`streamlit`, `pandas`, `numpy`, `matplotlib`, `scikit-learn`) without versions; `Django`, `requests`, `joblib`, `python-dotenv`, `whitenoise`, `gunicorn`, `pyarrow` are missing. | `requirements.txt` | Update `requirements.txt` with pinned, lightweight production/ML dependencies and remove unused heavy dependencies from production web runtime. |
| **AUD-12** | **Dual conflicting frameworks (Streamlit + Django)** | `app.py` and `train_model.py` duplicate logic and mutate root `.pkl` files independently of Django. | `app.py`, `train_model.py`, `predictor/views.py` | Standardize on Django as the primary web platform; clearly mark/archive legacy Streamlit scripts as standalone optional dev tools if retained. |

### Medium Severity

| ID | Issue | Root Cause | Affected Files | Proposed Fix |
| :--- | :--- | :--- | :--- | :--- |
| **AUD-13** | **6 hardcoded cities instead of dynamic geocoding search** | `home.html`, `views.py` (`city_coords` & `result()`), and `.pkl` maps restrict users to 6–8 static cities. | `predictor/views.py`, `predictor/templates/predictor/home.html` | Integrate Open-Meteo Geocoding API with Indian city/district disambiguation, state metadata, coordinates, and search autocomplete. |
| **AUD-14** | **No timeouts, retries, caching, or schema validation on API calls** | Synchronous `requests.get(url)` calls lack `timeout=`, retries, response schema checks, and caching; slow/offline APIs block workers indefinitely. | `predictor/views.py` L235, L255, L348 | Build `predictor/services/` HTTP client with timeouts, bounded retries/backoff, bounded Django caching, and stale-data fallback. |
| **AUD-15** | **Broad `except:` blocks conceal errors** | Bare `except:` statements in `views.py` (L15, L237, L263, L293, L350) and `app.py` (L55) hide failures with no structured logging or user-friendly error state. | `predictor/views.py`, `app.py` | Replace with specific exception handling, structured logging (excluding PII/health data), and clear UI error banners. |
| **AUD-16** | **Empty database (`db.sqlite3` 0 bytes) & no persistence** | `predictor/models.py` is empty; no migrations exist; no historical readings, cached locations, model metadata, or evaluations are stored. | `predictor/models.py`, `predictor/migrations/`, `db.sqlite3` | Design lightweight SQLite/Django ORM schema (`Location`, `AirQualityReading`, `WeatherReading`, `AQIForecast`, `ModelVersion`, `ModelEvaluation`, `DataSource`, `HealthReference`) with indexes and idempotent ingestion. |
| **AUD-17** | **Zero automated tests** | `predictor/tests.py` contains only boilerplate comments. | `predictor/tests.py` | Implement comprehensive unit, integration, API-mock, AQI-boundary, ML-leakage, security, and template tests under `predictor/tests/`. |
| **AUD-18** | **Insecure Django defaults & UTC timezone** | `DEBUG = True`, `ALLOWED_HOSTS = []`, `TIME_ZONE = 'UTC'`, no production security headers or static file handling (`WhiteNoise`). | `myproject/settings.py` | Configure environment-driven `DEBUG`/`ALLOWED_HOSTS`, `TIME_ZONE = 'Asia/Kolkata'`, production HTTPS/CSRF/cookie flags, and `WhiteNoise`. |
| **AUD-19** | **No input validation on pollutant or form inputs** | `disease()` accepts negative values, `NaN`/`Inf`, or missing inputs without validation; `predict.html` divides/renders `None` awkwardly; `contact` form ignores `POST`. | `predictor/views.py`, `predictor/templates/predictor/contact.html` | Add Django `forms.py` validation, reject negative/`NaN`/`Inf` pollutant concentrations, and handle contact form submissions cleanly. |
| **AUD-20** | **Industrial analysis misattribution & synthetic bias** | `disease()` passes `Factory_Code` into a synthetic classifier where `Factory_Type` artificially dictates AQI bands, misleading users about factory impact. | `predictor/views.py`, `predictor/ml/training_dataset.pkl` | Build a scientifically responsible Industrial Pollution Analysis module distinguishing ambient AQI from industry-associated workplace pollutants, keeping manual pollutant analysis separate. |

### Low Severity

| ID | Issue | Root Cause | Affected Files | Proposed Fix |
| :--- | :--- | :--- | :--- | :--- |
| **AUD-21** | **Inconsistent branding & broken footer/title** | `contact.html` says `Contact Support AI` / `AirSense AI` / `support@airsense.ai`; `base.html` footer says `AQI Disease Predictor | Mini Project`; `disease.html` title is lowercase `prediction`. | `predictor/templates/predictor/*.html` | Unify consistent **BreatheIQ** branding, titles, metadata, and responsive UI across all templates. |
| **AUD-22** | **Tracked bytecode `.pyc` files and `db.sqlite3` in Git** | `.gitignore` was added after commit `bba6dc9`, leaving `__pycache__/*.pyc` (`cpython-314.pyc`) and `db.sqlite3` tracked in git. | `.gitignore`, tracked `__pycache__/` | Expand `.gitignore` (venv, `.env`, `*.pyc`, `db.sqlite3`, caches, logs) and untrack generated caches where safe. |
| **AUD-23** | **`predict.html` hides retrieved `PM10` & lacks weather context** | `views.py` passes `pm10` to `predict.html`, which omits `PM10` from the pollutant cards and fetches zero weather parameters (wind, humidity, temp, pressure). | `predictor/templates/predictor/predict.html`, `predictor/views.py` | Display all available pollutants (`PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `O3`, `NH3` where available) with units and full weather context. |
| **AUD-24** | **Eager startup model loading without metadata/versioning** | `views.py` loads `.pkl` at import time (`manage.py check`, migrations, tests all trigger `joblib.load`). | `predictor/views.py` L11–18 | Implement lazy thread-safe singleton model loader in `predictor/ml/inference/`. |
| **AUD-25** | **Unbounded client-side animations & lack of accessibility/charts** | `home.html` attaches unthrottled `mousemove` blur calculations; no forecast/trend charts or keyboard/ARIA accessibility labels. | `predictor/templates/predictor/home.html`, `disease.html` | Replace heavy visual gimmicks with clean, accessible, responsive Environmental Intelligence UI and lightweight `Chart.js` visualizations. |
