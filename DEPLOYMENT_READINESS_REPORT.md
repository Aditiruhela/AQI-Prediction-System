# BreatheIQ – Independent Deployment Readiness Report (`DEPLOYMENT_READINESS_REPORT.md`)

**Verification Date:** 2026-12-22 (IST)  
**Target Platform:** Low-cost / Free Linux Containers (Render Free Web Service, 512 MB RAM) & 4 GB RAM Windows Local Environments

---

## 1. Configuration File Audit

| File | Verified Contents & Assessment |
| :--- | :--- |
| **`render.yaml`** | Defines `runtime: python`, `PYTHON_VERSION: 3.11.9`, `buildCommand` (`pip install -r requirements.txt && collectstatic && migrate && seed_reference_data`), `startCommand` (`gunicorn myproject.wsgi:application --config gunicorn.conf.py`), `healthCheckPath: /healthz/`, `DEBUG: "False"`, auto-generated `DJANGO_SECRET_KEY`, and HTTPS cookie/redirect flags. **No model training or multi-year historical download runs at startup or build.** |
| **`Procfile`** | `web: gunicorn myproject.wsgi:application --config gunicorn.conf.py` — aligns cleanly with `render.yaml`. |
| **`runtime.txt`** | `python-3.11.9` — matches verified Python runtime. |
| **`gunicorn.conf.py`** | Tuned conservatively for memory-constrained containers: `workers = 1`, `threads = 4`, `worker_class = 'gthread'`, `timeout = 60`, `max_requests = 800`, `max_requests_jitter = 100`. Prevents multi-worker memory multiplication on 512 MB instances. |
| **`requirements.txt`** | Lean 10-line dependency list (`Django>=5.2,<5.3`, `whitenoise`, `requests`, `python-dotenv`, `joblib`, `numpy`, `pandas`, `pyarrow`, `scikit-learn`, and `gunicorn; sys_platform != 'win32'`). Excludes heavy optional UI/legacy packages (`streamlit`, `matplotlib`, `tensorflow`, `playwright`). |
| **`myproject/settings.py`** | Uses `Path(__file__).resolve().parent.parent` exclusively (zero hardcoded Windows paths). Enforces `ImproperlyConfigured` when `DEBUG=False` and `DJANGO_SECRET_KEY` is missing or insecure. Configures `WhiteNoiseMiddleware` (`CompressedStaticFilesStorage`), `TIME_ZONE = 'Asia/Kolkata'`, bounded `LocMemCache` (`MAX_ENTRIES = 600`), and `SensitiveDataFilter` log redaction. |

---

## 2. Hardcoded Path & Startup Checks

- **Windows Path Scan:** Scanned all Python files under `myproject/`, `predictor/`, `render.yaml`, `Procfile`, and `gunicorn.conf.py` for `C:\`, `Users\Dell`, or UNC paths — **0 matches found**.
- **Startup Behavior:** Verified `django.setup()` executes in `~1.29s` at `~46.7 MB` RSS with **zero** outbound API calls, **zero** historical data downloads, and **zero** ML training on startup. ML artifacts load lazily only when forecasting is requested.
- **Optional Paid Credentials:** Verified `WAQI_API_KEY=''` and `OPENWEATHER_API_KEY=''` cause zero errors; optional providers skip cleanly while Open-Meteo and CPCB public feeds power 100% of core features.
- **Health Check (`/healthz/`):** Checks DB connection and reports ML artifact readiness in `<10 ms` without hitting external APIs.
- **Deployment Check (`python manage.py check --deploy`):** Executed with `DEBUG=False` and production security flags -> **0 errors**, 1 intentional advisory (`security.W021`: `SECURE_HSTS_PRELOAD=False` left for domain-owner opt-in).

---

## 3. Repository Availability & Persistence Caveats

- **Pre-Trained ML Artifacts (`predictor/ml/artifacts/`):** Not excluded by `.gitignore`, so `cpcb_aqi_forecaster.joblib` (`~2.8 MB`) and `model_metadata.json` are included in a repository checkout.
- **Reference JSON Knowledge Bases (`data/reference/`):** Included in repository checkout.
- **Database Persistence Limitation:** SQLite (`db.sqlite3`) is properly ignored in `.gitignore` and initialized during build via `migrate` + `seed_reference_data`. On ephemeral free cloud filesystems (such as Render Free Tier), runtime SQLite writes (`ContactInquiry`, cached readings) reset on redeploy or container spin-down unless `DATABASE_URL` points to an external managed PostgreSQL database (in which case `psycopg[binary]` should also be added to `requirements.txt` if Postgres is used).
