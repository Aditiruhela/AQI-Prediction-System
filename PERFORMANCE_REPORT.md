# BreatheIQ – Failure Resilience, Concurrency & Performance Report (`PERFORMANCE_REPORT.md`)

**Verification Date:** 2026-12-22 (IST)  
**Test Environment:** Windows 11 laptop target (~4 GB RAM constraint), Python `3.11.9`, Django `5.2.x`, `psutil` RSS instrumentation, and mocked 50 ms upstream latencies (`scratch/task9_failure_perf_audit.py`).

---

## 1. Failure & Resilience Verification (`8 / 8` Modes Handled Gracefully)

| Failure Scenario Simulated | Route / Component | Observed HTTP / Return | Graceful Behavior Verified |
| :--- | :--- | :---: | :--- |
| **Internet Disconnection** (`ConnectionError`, cold cache) | `/predict/?city=Pune` | `200` | Renders user-friendly message (`Network connection failed` / temporary unavailability); zero uncaught exceptions or fabricated `999`/`500` AQI. |
| **API Timeout with Populated Stale Cache** | `/predict/?city=Delhi` | `200` | Serves cached last-known data explicitly marked with `<span class="biq-pill biq-pill-stale">Stale Data Warning</span>` badge (`shows_stale_badge: true`). |
| **Upstream HTTP `429` Rate Limit** | `/predict/?city=Pune` | `200` | Retries bounded; renders clean rate-limit notice without HTTP `500`. |
| **Upstream Provider `503` Downtime** | `/result/?cities=Delhi,Mumbai` | `200` | Renders `"Data Unavailable"` cleanly and verifies `>999<` is absent (`no_999: true`). |
| **Malformed Provider JSON** | `/predict/?city=Pune` | `200` | Parser catches invalid JSON payload safely without crashing the request. |
| **Missing ML Artifact Bundle** | `LocalMLForecaster("missing/...")` | `is_ready: false` | Sets explicit `"Local ML forecasting artifacts have not been trained yet."` status; app remains operational via external CAMS forecasts. |
| **Unsupported Out-of-Coverage City** | `predict_from_hourly_history(city="London")` | `available: false` | Enforces 6-city LOCO gate (`out_of_coverage: true`); never silently substitutes another city's coordinates or model. |
| **Completely Empty Migrated Database** | `/`, `/models/`, `/predict/?city=Delhi` | `200 / 200 / 200` | Tested against an unseeded blank SQLite DB (`migrate` only, `0` rows in `Location`, `ModelVersion`, `AirQualityReading`); all routes render cleanly. |

---

## 2. Latency, Memory, Query & Concurrency Measurements

### Application Serving Telemetry (`scratch/task9_failure_perf_audit.py`)
- **Django Cold Process Boot (`django.setup()`):** `717.07 ms` at `48.05 MB` baseline RSS (no ML artifacts loaded or external calls made at startup).
- **Cold `/forecast/?city=Delhi` (lazy `joblib.load()` of 2.78 MB bundle + first 6-horizon inference + mocked 50 ms parallel API fetches):** `2,952.23 ms`, HTTP `200`, **`0` DB queries**.
- **Warm Cached `/forecast/?city=Delhi`:** `130.81 ms`, HTTP `200`, **`0` DB queries** (**`22.6x` speedup** over cold first load via bounded `LocMemCache` `MAX_ENTRIES = 600`).
- **Warm 6-Horizon Direct ML Inference (`LocalMLForecaster`):** `106.67 ms` across all 6 horizons (`+1h` to `+48h`).
- **Peak Worker RSS After ML Bundle Load & Inference:** **`204.80 MB`** (fits comfortably inside both a 4 GB Windows laptop and a 512 MB free Linux container).
- **Bounded Local Concurrency (`12` concurrent requests across `6` workers):** `12 / 12` returned HTTP `200` across `/predict/`, `/forecast/`, `/disease/`, `/models/` in **`1,369.99 ms`** (`all_200: true`, `0` thread errors).

### Training Pipeline Memory Footprint (`4 GB` Laptop Verification)
Measured live while loading `data/processed/historical_aqi_weather.parquet` (`208,800` rows, `float32`), building all 6 supervised lag/rolling horizon frames (`46` features × `6` horizons), and fitting `HistGradientBoostingRegressor`:
- **Base Python Process:** `152.16 MB`
- **After Parquet Read (`4.30 MB` Snappy):** `200.37 MB`
- **After Building All 6 Supervised Horizon Frames:** `469.44 MB`
- **After `HistGradientBoosting` Fit (Horizon `+1h`):** **`475.57 MB`** (`7.92 s` elapsed)
- Peak training footprint (`~476 MB`) leaves >3.5 GB headroom on a 4 GB laptop cleanly without OOM or swap thrashing.

---

## 3. Performance Optimization Notes & Bottleneck Fixes Verified

1. **Lazy Singleton Artifact Loading (`get_forecaster()`):** Eliminated loading `2.78 MB` scikit-learn ensembles at Django import or per-request.
2. **Thread-Bounded Parallel Upstream Fetches:** Geocoding/AQ/Weather/CPCB lookups execute cleanly within configured timeouts and bounded retries.
3. **Compact Numeric Representation (`float32` + `category` dtypes):** Kept the 208,800-row Parquet dataset at `4.30 MB` on disk and `200.37 MB` uncompressed DataFrame memory instead of >1 GB `float64`.
4. **Zero-Query Serving Hot Path:** Repeated forecast/dashboard requests hit bounded in-memory cache (`0` SQL queries on `/forecast/`).
5. **Constrained Production Worker Topology (`gunicorn.conf.py`):** Configured `workers = 1, threads = 4` (`gthread`) so peak ML memory (`~205 MB`) is never duplicated across forked worker processes.
