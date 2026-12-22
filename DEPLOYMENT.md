# BreatheIQ – Deployment & Operations Guide (`DEPLOYMENT.md`)

## 1. Local Windows PowerShell Runbook

Run the following commands from the repository root (`AQI-Prediction-System`) in Windows PowerShell:

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install runtime dependencies
pip install --upgrade pip
pip install -r requirements.txt

# 3. Configure environment variables
Copy-Item .env.example .env
# Edit .env to set a strong DJANGO_SECRET_KEY (and optional WAQI_API_KEY / OPENWEATHER_API_KEY if desired)

# 4. Initialize SQLite database and seed authoritative references
python manage.py migrate
python manage.py seed_reference_data

# 5. (Optional if retraining locally) Ingest historical data & train ML forecaster
python manage.py ingest_historical_data --start-date 2023-01-01
python manage.py validate_dataset
python manage.py train_aqi_models

# 6. Collect static assets and launch development server
python manage.py collectstatic --noinput
python manage.py runserver
```

Verify locally at `http://127.0.0.1:8000/` and `http://127.0.0.1:8000/healthz/`.

---

## 2. Low-Cost / Free Cloud Deployment (Render Compatibility)

The repository ships with `render.yaml`, `Procfile`, `runtime.txt`, and `gunicorn.conf.py` pre-tuned for low-memory Linux containers (e.g. Render Free Web Service, 512 MB RAM).

### Build & Start Configuration
- **Build Command:**
  ```bash
  pip install --upgrade pip && pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput && python manage.py seed_reference_data
  ```
- **Start Command:**
  ```bash
  gunicorn myproject.wsgi:application --config gunicorn.conf.py
  ```
- **Health Check Path:** `/healthz/`
- **Gunicorn Tuning (`gunicorn.conf.py`):** `workers = 1`, `threads = 4`, `worker_class = gthread`, `max_requests = 800` (keeps peak RSS well under 250 MB and prevents memory creep).

> **Important Note:** ML training (`train_aqi_models`) is NEVER executed during web deployment startup. Pre-trained artifacts in `predictor/ml/artifacts/` are loaded lazily on first forecast request.

---

## 3. Required Production Environment Variables

| Variable | Recommended Value | Notes |
| :--- | :--- | :--- |
| `DJANGO_SECRET_KEY` | 50+ char random string | Required when `DEBUG=False` |
| `DEBUG` | `False` | Enforces production security checks |
| `ALLOWED_HOSTS` | `your-app.onrender.com` | `RENDER_EXTERNAL_HOSTNAME` is auto-added |
| `CSRF_TRUSTED_ORIGINS` | `https://your-app.onrender.com` | Auto-populated when `RENDER_EXTERNAL_HOSTNAME` is set |
| `SECURE_SSL_REDIRECT` | `True` | Enabled behind HTTPS proxy |
| `SESSION_COOKIE_SECURE` | `True` | HTTPS-only session cookies |
| `CSRF_COOKIE_SECURE` | `True` | HTTPS-only CSRF cookies |
| `CACHE_TIMEOUT` | `900` | 15-minute API response cache |
| `API_TIMEOUT_SECONDS` | `10` | Per-request upstream HTTP timeout |
| `RATE_LIMIT_PER_MINUTE` | `60` | Bounded per-IP rate limit |
| `WAQI_API_KEY` | *(Optional)* | Core app runs 100% via Open-Meteo + CPCB without this |
| `OPENWEATHER_API_KEY` | *(Optional)* | Core app runs 100% via Open-Meteo + CPCB without this |
| `DATABASE_URL` | *(Optional PostgreSQL URL)* | Defaults to local SQLite when unset |

---

## 4. Render Free-Tier Limitations & Database Persistence

- **15-Minute Sleep / Spin-Down:** Free web services automatically spin down after 15 minutes with no inbound traffic; cold starts typically take ~30–60 seconds on wake. (`/healthz/` is exempted from HTTP->HTTPS redirect via `SECURE_REDIRECT_EXEMPT` so Render health checks receive `200 OK` immediately.)
- **Resource Caps:** Free Web Services provide `512 MB` RAM and fractional shared CPU (`gunicorn.conf.py` uses `workers = 1, threads = 4` so lazy-loaded worker RSS stays around `~205 MB`).
- **Monthly Instance Quota:** `750` free instance hours per workspace per month.
- **SQLite on Ephemeral Disks:** Free Render disks are ephemeral — any writes to `db.sqlite3` (`ContactInquiry`, cached readings) are wiped on spin-down or redeploy. For durable storage across restarts, attach an external managed PostgreSQL database via `DATABASE_URL` and add `psycopg[binary]` to `requirements.txt` (note: Render Free Postgres databases expire after 30 days unless upgraded).
- **Pre-Built Artifacts:** Version-controlled `predictor/ml/artifacts/` (`~2.8 MB` joblib model + metadata) and `data/reference/` load lazily as read-only assets at runtime without retraining or downloading multi-year datasets at startup.

---

## 5. Production Verification & Troubleshooting

Run Django's deployment security check locally using PowerShell before shipping:
```powershell
$env:DEBUG="False"; $env:DJANGO_SECRET_KEY="replace-with-50-char-production-test-secret-key-0123456789abcdef"; python manage.py check --deploy
```

### Common Troubleshooting
- **502 / Slow Cold Start:** Free instances sleep after 15 minutes of inactivity; `/healthz/` takes ~2–5s on cold boot because DB connection is verified without external API calls.
- **Static Files Missing (404):** Ensure `python manage.py collectstatic --noinput` runs in build step and `WhiteNoiseMiddleware` is active in `myproject/settings.py`.
- **Upstream API Timeout:** Check outbound HTTPS connectivity to `open-meteo.com` and `airquality.cpcb.gov.in`; stale cached readings will display automatically if available.
