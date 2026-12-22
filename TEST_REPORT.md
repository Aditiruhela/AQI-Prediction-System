# BreatheIQ – Automated & Live Test Report (`TEST_REPORT.md`)

**Execution Date:** 2026-12-22 (IST)  
**Environment:** Windows, Python `3.11.9`, Django `5.2.13`, scikit-learn `1.8.0`

---

## 1. Django System & Migration Checks

| Check Command | Result | Details |
| :--- | :--- | :--- |
| `python manage.py check` | **PASS** | `System check identified no issues (0 silenced).` |
| `python manage.py makemigrations --check --dry-run` | **PASS** | `No changes detected` |
| `python manage.py collectstatic --noinput` | **PASS** | `129 static files copied ... 129 post-processed.` |
| `python manage.py check --deploy` (`DEBUG=False`, HTTPS flags) | **PASS** | 0 errors; 1 optional advisory (`security.W021`: `SECURE_HSTS_PRELOAD` intentionally left `False` for user decision) |

---

## 2. Automated Unit & Integration Suite (`python manage.py test -v 2`)

- **Total Executed:** `37` tests across `7` test modules (`36` passed, `1` skipped because `LIVE_API_SMOKE=1` runs separately).
- **Duration:** `2.364s` | **Failures:** `0` | **Errors:** `0`

### Coverage Matrix
- **AQI Engine (`test_aqi_calculator.py`, `8` tests):** Decimal breakpoint continuity (`30.5`, `60.5`, `1.05`), exact boundary precision (`0, 30, 60, 90, 120, 250, 380`), `>500` out-of-range flag, negative/`NaN`/`Inf` rejection, CO $\mu\text{g/m}^3 \to \text{mg/m}^3$ conversion, 16/24h & 6/8h averaging windows, max-8h-in-24h CPCB CO/O3 protocol + worked examples, $\ge 3$ pollutant + PM requirement, instantaneous non-official flagging, US EPA May 2024 $\text{PM}_{2.5}$ separation.
- **External Services & Resilience (`test_services.py`):** City search & ambiguity handling, exact-name match priority (`Mathura` vs `Madurai`), invalid query handling, graceful skip when paid keys absent, HTTP timeout & 429 retries, malformed JSON rejection, cache expiry & stale fallback, CPCB RSS parsing & stale detection, missing pollutant handling.
- **ML Pipeline (`test_ml_pipeline.py`):** Cross-city shift boundary isolation, zero future-observed weather in features, missing artifact fallback, strict `issue_time` cutoff alignment ignoring future forecast slots, `72h` purged split non-overlap check, and future perturbation bit-invariance + 6-city spatial coverage gate.
- **Health & Industrial (`test_health_and_industrial.py`):** Multi-factor exposure scoring without diagnosis/fake probabilities, urgent red-flag symptom safety override at low AQI, sector selection non-interference with ambient AQI, manual measured pollutant calculation.
- **Database (`test_models_and_cache.py`):** `Location` persistence and `UniqueConstraint` duplicate rejection.
- **Views & Security (`test_views_and_security.py`):** `/healthz/`, all 9 UI routes + internal link verification, `/api/geocode/`, per-IP rate limiting (`429`), CSRF enforcement (`403` without token), zero DB persistence of health form, optional omitted health profile fields handling, log token redaction (`SensitiveDataFilter`), negative industrial input rejection, ambiguous/invalid city UI states, production `DJANGO_SECRET_KEY` check.

---

## 3. Live External API Smoke Tests (`LIVE_API_SMOKE=1`)

- **Command:** `$env:LIVE_API_SMOKE="1"; python manage.py test predictor.tests.test_live_smoke -v 2`
- **Result:** **PASS** (`Ran 1 test in 19.088s — OK`, verified again post-audit)

### Observed Live Readings Across 6 Target Cities (`2026-12-22 ~15:30 IST`)

| City | Geocoded Coordinates | Open-Meteo CPCB-Scale AQI | Category (Dominant) | US AQI | Nearest CPCB CAAQMS Station (Distance) | Official Station AQI |
| :--- | :--- | ---: | :--- | ---: | :--- | ---: |
| **Mathura** | `27.5035, 77.6722` | `306.8` | Very Poor (`PM2.5`) | `203` | Omex Eternity, Vrindavan - UPPCB (`7.72 km`) | `209` |
| **Delhi** | `28.6519, 77.2315` | `364.0` | Very Poor (`PM2.5`) | `277` | Chandni Chowk, Delhi - IITM (`0.68 km`) | `335` |
| **Mumbai** | `19.0728, 72.8826` | `182.7` | Moderately Polluted (`O3`) | `159` | Kurla, Mumbai - MPCB (`1.63 km`) | `142` |
| **Lucknow** | `26.8393, 80.9231` | `374.9` | Very Poor (`PM2.5`) | `292` | Lalbagh, Lucknow - CPCB (`1.52 km`) | `251` |
| **Kanpur** | `26.4652, 80.3498` | `331.3` | Very Poor (`PM2.5`) | `236` | Nehru Nagar, Kanpur - UPPCB (`2.72 km`) | `349` |
| **Jaipur** | `26.9196, 75.7878` | `117.7` | Moderately Polluted (`O3`) | `151` | Police Commissionerate, Jaipur (`1.21 km`) | `117` |

---

## 4. Live Local HTTP Server & Form Verification

Started `python manage.py runserver 127.0.0.1:8000 --noreload` and probed all routes via `requests.Session` with CSRF cookies:
- **GET `200 OK`:** `/healthz/` (`158 B`), `/api/geocode/?q=Mathura` (`2,379 B`), `/` (`3.89s` uncached), `/predict/?city=Mathura` (`2.17s` uncached), `/forecast/?city=Mathura` (`136 ms` cached), `/disease/?city=Mathura` (`112 ms` cached), `/industrial/?city=Mathura` (`111 ms` cached), `/result/` (`3.32s` 6-city parallel), `/models/` (`7.8 ms`), `/about/` (`4.1 ms`), `/contact/` (`6.3 ms`), `/static/predictor/css/breatheiq.css` (`200 OK`), `/static/predictor/js/breatheiq.js` (`200 OK`).
- **POST `200 OK` (CSRF-verified):** `/disease/` returned exposure tier + medical disclaimer; `/industrial/` computed manual CPCB & US AQI from entered pollutant concentrations.

---

## 5. Browser Automation Status

- **Isolated Headless Browser QA (Playwright `1.66.1` + Local Microsoft Edge):** Resolved the initial Chrome remote-debugging host limitation by running an isolated Playwright suite across `5` viewports (`360×800`, `390×844`, `768×1024`, `1366×768`, `1920×1080`) covering all `10` page routes (`32` page renders, `22` PNG screenshots) and `5` end-to-end interactive workflows.
- **Verified Post-Fix Re-Run Telemetry:** `0` console errors, `0` uncaught page exceptions, `0` failed network requests (`>=400`), `0` horizontal overflows, and all Chart.js `<canvas>` elements rendered cleanly. Full details in [BROWSER_TEST_REPORT.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/BROWSER_TEST_REPORT.md).
