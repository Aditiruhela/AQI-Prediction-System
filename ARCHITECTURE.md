# BreatheIQ – System Architecture (`ARCHITECTURE.md`)

## 1. Original vs Updated Architecture

### Original Pre-Audit Architecture
- **Dual conflicting applications:** `app.py` (Streamlit) and `predictor/views.py` (Django) implemented separate AQI math, separate city lists, and read two incompatible `.pkl` folders (`./*.pkl` vs `predictor/ml/*.pkl`).
- **Monolithic views:** `predictor/views.py` combined HTTP requests with hardcoded API keys, integer-gapped AQI breakpoints, unscientific disease lookup dictionaries, and broken 6-vs-8-feature ML calls.
- **Empty database:** `db.sqlite3` was 0 bytes with no models or migrations.

### Updated Modular Architecture (BreatheIQ v2)
- **Single Primary Web Platform:** Django 5 (`myproject/`, `predictor/`) with legacy Streamlit scripts moved/pointed strictly to `legacy_archive/` for reference.
- **Layered Separation of Concerns:**
  1. **Presentation Layer (`predictor/templates/predictor/`, `predictor/static/`):** Responsive Bootstrap 5 + Chart.js templates and keyboard-accessible geocoding JS.
  2. **Controller & Validation Layer (`predictor/views.py`, `predictor/forms.py`, `predictor/urls.py`):** Thin rate-limited views with Django form validation and CSRF enforcement.
  3. **Domain Services Layer (`predictor/services/`):**
     - `http_client.py`: HTTPS-only transport with timeouts and exponential backoff retries.
     - `cache_service.py`: Bounded `LocMemCache` with secondary stale fallback and sliding-window IP rate limiting.
     - `geocoding_service.py`: Open-Meteo dynamic city/district search and disambiguation.
     - `air_quality_service.py`: Open-Meteo CAMS regional model + CPCB CAAQMS official ground-station feed + optional keyed WAQI/OpenWeather providers.
     - `weather_service.py`: Open-Meteo live and hourly meteorological parameters.
     - `aqi_calculator.py`: Continuous CPCB National AQI (8 pollutants, 24h/8h averaging windows, >=3 pollutant rule) and US EPA AQI (May 2024 PM2.5 update).
     - `forecast_service.py`: Parallel `ThreadPoolExecutor` data aggregation combining external CAMS hourly forecast with local ML multi-horizon forecasts.
     - `health_risk_service.py` & `recommendation_service.py`: Evidence-based personalized exposure assessment backed by `data/reference/health_knowledge_base.json`.
     - `industrial_analysis_service.py`: Ambient vs workplace exposure analysis and manual measured input calculator backed by `data/reference/industrial_pollutants.json`.
  4. **Machine Learning Pipeline (`predictor/ml/`):**
     - `preprocessing/`: Chunked CAMS + ERA5 Parquet ingestion and leak-free chronological feature engineering.
     - `training/` & `evaluation/`: Multi-horizon baseline competition (`Persistence`, `SeasonalNaive`, `RidgeRegression`, `RandomForestRegressor`, `HistGradientBoosting`) with holdout & walk-forward metrics.
     - `inference/`: Thread-safe lazy singleton loader (`LocalMLForecaster`) with schema validation.
     - `artifacts/`: Single authoritative model store (`cpcb_aqi_forecaster.joblib` + `model_metadata.json`).
  5. **Persistence Layer (`predictor/models.py`, SQLite):** Indexed schema for `DataSource`, `Location`, `MonitoringStation`, `AirQualityReading`, `WeatherReading`, `ModelVersion`, `ModelEvaluation`, `AQIForecast`, `HealthReference`, and `ContactInquiry` (never persisting personal health inputs).

---

## 2. System Data Flow Diagram

```mermaid
flowchart LR
    U[User / Browser] -->|HTTPS GET/POST| V[Django Views & Forms]
    V -->|Rate Limit + Cache Check| C[Bounded Cache & Stale Store]
    C -->|Miss / Refresh| P[ThreadPoolExecutor Parallel Fetch]
    P --> G[Open-Meteo Geocoding API]
    P --> OM[Open-Meteo Air Quality & Weather]
    P --> CP[CPCB CAAQMS Station Feed]
    OM -->|Hourly Concentrations| AQI[CPCB & US AQI Engine]
    OM -->|Last 96h Series| ML[Lazy Singleton Local ML Forecaster]
    AQI --> F[Forecast & Assessment Orchestrator]
    ML --> F
    CP --> F
    KB[(Versioned JSON Rules)] --> H[Health & Industrial Services]
    F --> H
    H --> T[Responsive UI + Chart.js]
```

---

## 3. Hardware & Resource Optimization (4 GB RAM Target)

- **Compact Historical Storage:** `float32` numeric columns in Snappy-compressed Parquet (`4.3 MB` for `208,800` hourly rows).
- **Bounded Cache:** Django `LocMemCache` capped at `MAX_ENTRIES = 600` to prevent unbounded memory growth.
- **Lazy ML Loading:** Models load once on first forecast request rather than during `manage.py` startup or per HTTP request.
- **Controlled Concurrency:** Parallel 3-worker `ThreadPoolExecutor` for independent upstream API requests; single Gunicorn worker with 4 threads (`gthread`) in production.
