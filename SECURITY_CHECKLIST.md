# BreatheIQ – Security & Configuration Checklist (`SECURITY_CHECKLIST.md`)

**Audit Date:** 2026-12-22  
**Status:** Hardcoded credentials removed from active Django source; rotation advisory issued for previously committed credentials.

---

## 1. Previously Exposed Credentials Identified (Without Exposing Secrets)

During the Phase 1 audit of commit `00c2f94`, the following sensitive values were confirmed in version-controlled source files:

1. **Django `SECRET_KEY`**
   - **Location:** `myproject/settings.py` (line 23 in pre-audit commit `00c2f94`)
   - **Risk:** Committed insecure development key directly in source code; anyone cloning the repository could forge session or CSRF signatures if deployed with that key.
   - **Owner Action Required:** Set a newly generated 50+ character random `DJANGO_SECRET_KEY` in the production environment / `.env`. Never reuse the previously committed key.

2. **WAQI / AQICN API Token (`AQICN_TOKEN`)**
   - **Location:** `predictor/views.py` (lines 232 and 342 in pre-audit commit `00c2f94`)
   - **Risk:** Hardcoded personal/project API token committed to public Git history. Anyone inspecting the repository or git history can extract and abuse the quota.
   - **Owner Action Required:** **Rotate / revoke** this token in the WAQI/AQICN developer dashboard (`https://aqicn.org/data-platform/token/`), and store the new token only in `.env` (`WAQI_API_KEY=...`) if optional WAQI station lookups are desired.

3. **OpenWeather API Key (`WEATHER_KEY`)**
   - **Location:** `predictor/views.py` (line 253 in pre-audit commit `00c2f94`), transmitted over unencrypted `http://api.openweathermap.org/...` (line 254).
   - **Risk:** Hardcoded API key committed to Git history and previously sent over plaintext HTTP (vulnerable to interception on transit networks).
   - **Owner Action Required:** **Revoke and regenerate** the key in the OpenWeatherMap API Keys portal (`https://home.openweathermap.org/api_keys`), and configure the new key solely via `.env` (`OPENWEATHER_API_KEY=...`) if optional OpenWeather support is enabled.

> **Important Note on Git History:** Removing secrets from current files does not erase them from prior commits (`bba6dc9`..`00c2f94`). Revoking and rotating all three credentials is mandatory even after cleanup. The core BreatheIQ system works 100% without `WAQI_API_KEY` or `OPENWEATHER_API_KEY` using Open-Meteo and CPCB public feeds.

---

## 2. Implemented Security Controls

| Control | Implementation | Verification |
| :--- | :--- | :--- |
| **Environment-Driven Secrets** | `myproject/settings.py` loads `.env` via `python-dotenv`; `DJANGO_SECRET_KEY` raises `ImproperlyConfigured` if missing or insecure when `DEBUG=False`. | Verified via settings tests |
| **`.env.example` Template** | Placeholder-only `.env.example` provided; `.env` excluded in `.gitignore`. | Verified in `.gitignore` |
| **HTTPS Enforcement for External Calls** | All Open-Meteo, CPCB, WAQI, and OpenWeather endpoints use `https://` exclusively. | Verified in `predictor/services/` |
| **Log Credential Redaction** | Custom `SensitiveDataFilter` redacts `token=`, `appid=`, `api_key=`, `key=`, and `secret=` query parameters from logs. | Tested in security suite |
| **No Sensitive Health Data Persistence** | Health profile inputs are processed transiently in memory; never stored in database models or sent to third-party APIs; never logged. | Verified in `models.py` & `health_risk_service.py` |
| **Input Validation & Bounds** | Django `forms.py` and service validators reject negative concentrations, `NaN`, `Infinity`, oversized city queries, and invalid industry codes. | Tested in unit tests |
| **CSRF & Security Headers** | Django `CsrfViewMiddleware`, `X_FRAME_OPTIONS='DENY'`, `SECURE_CONTENT_TYPE_NOSNIFF=True`, `SECURE_REFERRER_POLICY='same-origin'`, `HttpOnly` cookies, and production HSTS/SSL toggles. | Verified with `manage.py check --deploy` |
| **Request Timeouts & Retries** | All outbound HTTP calls enforce `API_TIMEOUT_SECONDS` (default `10s`) and bounded retries with exponential backoff. | Tested with mocked timeouts |
| **Rate Limiting** | Cache-backed per-IP sliding window rate limiter protects search, forecast, and API routes against abuse. | Tested in view security tests |
| **Safe Artifact Deserialization** | Legacy untrusted root `.pkl` loading removed from web requests; authoritative `predictor/ml/artifacts/` validated via JSON schema/metadata checksums. | Verified in `ml/inference/` |
| **Timezone Consistency** | `TIME_ZONE = 'Asia/Kolkata'`, `USE_TZ = True`; all DB timestamps stored timezone-aware. | Verified in `settings.py` & `models.py` |

---

## 3. Production Deployment Security Checklist

- [ ] Generate fresh `DJANGO_SECRET_KEY` (>=50 random characters).
- [ ] Set `DEBUG=False` in production environment.
- [ ] Restrict `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` to exact production domain(s).
- [ ] Rotate previously committed WAQI & OpenWeather keys (or leave blank to use Open-Meteo + CPCB).
- [ ] Enable `SECURE_SSL_REDIRECT=True`, `SESSION_COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True` behind HTTPS reverse proxy (e.g., Render).
- [ ] Run `python manage.py check --deploy` before release.
