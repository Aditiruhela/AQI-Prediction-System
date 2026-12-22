# BreatheIQ – API & Route Documentation (`API_DOCUMENTATION.md`)

## 1. Web Application Routes

| Route | Method(s) | View | Description |
| :--- | :--- | :--- | :--- |
| `/` | `GET` | `home` | Dynamic city search, featured cities, live snapshot, ML forecast preview |
| `/predict/` | `GET`, `POST` | `predict` | Live AQI Dashboard (CPCB station + Open-Meteo model + weather + 24h trend) |
| `/forecast/` | `GET`, `POST` | `forecast` | 24h external CAMS forecast curve, peak/low exposure windows, +1h..+48h local ML table |
| `/disease/` & `/health/` | `GET`, `POST` | `disease` | Personalized Health Risk Assessment (in-memory only, zero DB persistence) |
| `/industrial/` | `GET`, `POST` | `industrial` | Industrial sector exposure analysis + manual pollutant AQI mode |
| `/result/` & `/compare/` | `GET`, `POST` | `result` | Multi-city CPCB NAQI comparison with invalid/unavailable exclusion |
| `/models/` | `GET` | `model_insights` | Trained ML metrics, baseline comparisons, coverage, and limitations |
| `/about/` | `GET` | `about` | Team credits, architecture overview, and scientific boundaries |
| `/contact/` | `GET`, `POST` | `contact` | CSRF-protected support/feedback inquiry submission |
| `/api/geocode/` | `GET` | `api_geocode` | JSON city/district search autocomplete (`?q=...`) |
| `/healthz/` | `GET` | `healthz` | Readiness check returning DB status, ML readiness, and IST timestamp |

---

## 2. JSON Endpoint Specifications

### `GET /api/geocode/?q=<query>`
- **Query Param:** `q` (string, 2–100 characters)
- **Rate Limit:** 90 requests/minute per IP (`HTTP 429` on limit breach)
- **Response (`200 OK`):**
```json
{
  "results": [
    {
      "name": "Mathura",
      "state": "Uttar Pradesh",
      "district": "",
      "country": "India",
      "country_code": "IN",
      "latitude": 27.5035,
      "longitude": 77.67215,
      "elevation_m": 181.0,
      "timezone_name": "Asia/Kolkata",
      "population": 330511,
      "display_name": "Mathura, Uttar Pradesh, India"
    }
  ],
  "is_stale": false
}
```

### `GET /healthz/`
- **Response (`200 OK` or `503 Service Unavailable`):**
```json
{
  "status": "ok",
  "database": "ok",
  "ml_model_loaded": true,
  "ml_version": "v2.0.0-cpcb-aqi-...",
  "timestamp_ist": "2026-12-22T15:15:00+05:30"
}
```

---

## 3. External Upstream Providers Integrated

| Provider | Endpoint | Key Required | Data Classification | Caching TTL |
| :--- | :--- | :--- | :--- | :--- |
| **Open-Meteo Geocoding** | `https://geocoding-api.open-meteo.com/v1/search` | No | Geographic coordinates & timezone | 24h fresh / 7d stale |
| **Open-Meteo Air Quality** | `https://air-quality-api.open-meteo.com/v1/air-quality` | No | CAMS Regional Model estimates & forecast | 15m fresh / 24h stale |
| **Open-Meteo Weather** | `https://api.open-meteo.com/v1/forecast` | No | NWP Weather observations & forecast | 15m fresh / 24h stale |
| **Open-Meteo ERA5 Archive** | `https://archive-api.open-meteo.com/v1/archive` | No | Historical weather reanalysis (training CLI) | Parquet offline |
| **CPCB CAAQMS Feed** | `https://airquality.cpcb.gov.in/caaqms/iit_rss_feed_with_coordinates` | No | Official Indian ground station AQI & sub-indices | 15m fresh / 12h stale |
| **WAQI (Optional)** | `https://api.waqi.info/feed/geo:{lat};{lon}/` | Optional `WAQI_API_KEY` | Station feed | 15m fresh |
| **OpenWeather (Optional)** | `https://api.openweathermap.org/data/2.5/air_pollution` | Optional `OPENWEATHER_API_KEY` | Model pollutant concentrations | 15m fresh |

---

## 4. Resilience & Unit Guarantees
- **Timeouts & Retries:** Default `10s` HTTPS timeout (`API_TIMEOUT_SECONDS`), up to `2` exponential-backoff retries on `429`/`5xx`/timeouts.
- **Unit Standardization:** Open-Meteo & OpenWeather `carbon_monoxide` in $\mu\text{g/m}^3$ is converted to $\text{mg/m}^3$ (`value / 1000.0`) before CPCB sub-index calculation.
- **CPCB CAAQMS Distinction:** CPCB RSS `avg` and `Hourly_sub_index` fields represent AQI sub-indices rather than raw $\mu\text{g/m}^3$ concentrations and are explicitly rendered as sub-indices.
- **No Fabricated Readings:** Upstream outages return `Data Unavailable` or explicitly badged stale cached readings—never `0`, `500`, or `999`.
