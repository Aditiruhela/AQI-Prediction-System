# BreatheIQ – Academic Project Report Content (`PROJECT_REPORT_CONTENT.md`)

**Project Title:** BreatheIQ – AI-Based Air Quality Forecasting and Personalized Health Risk Assessment System  
**Platform Stack:** Python 3.11, Django 5, scikit-learn, Pandas/PyArrow, SQLite, Open-Meteo (CAMS/ERA5), CPCB CAAQMS, Chart.js  
**Team Members:** Aditi Ruhela, Meenakshi, Anjali, Ainakshi Mishra, Ananya Kushwah

---

## 1. Abstract

Urban and industrial air pollution poses an acute public health hazard across India, where particulate matter ($\text{PM}_{2.5}$, $\text{PM}_{10}$) and combustion gases ($\text{NO}_2$, $\text{SO}_2$, $\text{CO}$, $\text{O}_3$) frequently exceed safe thresholds. Existing student prototypes and static air-quality apps often rely on hardcoded city coordinates, broken pollutant breakpoint arithmetic, synthetic datasets lacking timestamps, and medically unsupported disease mappings. **BreatheIQ** resolves these flaws through a refactored, production-ready Django platform combining: (1) dynamic global and Indian geocoding via Open-Meteo; (2) live atmospheric pollutant and meteorological integration with official CPCB CAAQMS monitoring station distinction; (3) continuous piecewise linear Indian National AQI (CPCB) and US EPA AQI (May 2024 $\text{PM}_{2.5}$) calculation engines enforcing averaging-window completeness; (4) leak-free chronological multi-horizon machine learning forecasting (`+1h` to `+48h`) benchmarked strictly against persistence and seasonal naive baselines on 208,800 hourly historical records (2023–2026); (5) an evidence-based, privacy-preserving personalized health exposure assessment module anchored in WHO 2021, CPCB, and US EPA guidelines; and (6) an industrial exposure awareness module distinguishing ambient air quality from workplace conditions.

---

## 2. Introduction

Air quality index (AQI) systems translate complex multi-pollutant measurements into actionable public guidance. Under India's Central Pollution Control Board (CPCB) National Air Quality Index (NAQI), eight criteria pollutants ($\text{PM}_{2.5}$, $\text{PM}_{10}$, $\text{NO}_2$, $\text{SO}_2$, $\text{CO}$, $\text{O}_3$, $\text{NH}_3$, $\text{Pb}$) are mapped onto a 0–500 scale across six categories (*Good* through *Severe*) using time-averaged concentrations and a maximum-sub-index operator. However, actionable environmental intelligence requires not only accurate current reporting, but also short-to-medium-term forecasting (so commuters, schools, and vulnerable patients can plan lower-exposure windows) and contextualized health communication that respects medical boundaries.

BreatheIQ bridges raw atmospheric telemetry, reproducible time-series machine learning, and personalized exposure awareness inside a lightweight, 4 GB RAM-compatible web architecture requiring zero paid API keys.

---

## 3. Problem Statement

Audit of the initial codebase (`AQI-Prediction-System`, commit `00c2f94`) uncovered critical technical and scientific gaps:
1. **Conflicting Prototypes & Artifacts:** Separate Streamlit (`app.py`, `train_model.py`) and Django workflows loaded incompatible `.pkl` models (`6` vs `8` features) and inconsistent city/factory mappings, causing runtime `ValueError` failures on every ML form submission.
2. **Broken AQI Calculations:** Integer gaps in CPCB breakpoints caused decimal pollutant inputs (e.g., $\text{PM}_{2.5} = 30.5\,\mu\text{g/m}^3$) to default to AQI `500`, CO unit mismatches ($\mu\text{g/m}^3$ vs $\text{mg/m}^3$) inflated values, and API errors injected fabricated AQI `999`.
3. **Absence of Genuine Forecasting:** Static Random Forest classifiers predicted derived `Risk` categories from contemporaneous AQI (direct target leakage) on synthetic datasets lacking timestamps.
4. **Unsupported Health Claims:** Hardcoded dictionaries mapped AQI bands directly to diagnoses such as `"Asthma attacks"`, `"Bronchitis"`, and `"Heart diseases"` without patient context, clinical validation, or disclaimers.
5. **Security & Missing Features:** Hardcoded API tokens, missing `result.html` (`TemplateDoesNotExist`), empty SQLite database, and zero automated tests prevented reliable deployment.

---

## 4. Objectives

1. Establish a single clean, modular Django service architecture with environment-driven security (`Asia/Kolkata` timezone, HTTPS, CSRF, bounded caching, rate limiting).
2. Integrate keyless live geocoding, weather, regional air quality (Open-Meteo), and official Indian monitoring stations (CPCB CAAQMS) with strict attribution and zero fabricated values.
3. Implement mathematically continuous, completeness-checked CPCB NAQI and US EPA AQI engines.
4. Acquire multi-year historical air quality and meteorological telemetry (`2023–2026`), engineer leak-free temporal features, and validate lightweight forecasting models against naive baselines across `+1h` to `+48h`.
5. Deliver a privacy-first, evidence-based personalized health exposure assessment and scientifically grounded industrial analysis dashboard.
6. Verify reliability via comprehensive automated tests, live API smoke checks, performance benchmarks, and Render-compatible deployment configs.

---

## 5. Existing System vs Proposed System

| Dimension | Existing Pre-Audit System | Proposed BreatheIQ v2 System |
| :--- | :--- | :--- |
| **Framework** | Conflicting Streamlit + Django prototypes | Unified modular Django 5 (`services/`, `ml/`, `forms.py`) |
| **City Coverage** | 6 hardcoded coordinates | Dynamic global/Indian geocoding + disambiguation |
| **Data Sources** | Keyed WAQI/OpenWeather hardcoded in `views.py` | Keyless Open-Meteo (CAMS/Weather) + CPCB CAAQMS + optional keyed providers |
| **AQI Calculation** | Integer gaps returning `500`; `999` on error; CO unit risk | Continuous CPCB (8 pollutants, 16/24h & 6/8h rules) + separate US EPA (2024) |
| **ML Model** | Static classifier with `AQI` leakage on synthetic rows | Chronological regression (`+1h..+48h`) trained on 208,800 hourly records, baseline-verified |
| **Health Module** | Static disease dicts (`Asthma`, `Bronchitis`) | WHO/CPCB/EPA exposure risk scoring, 7 population groups, red-flag symptom guard |
| **Industrial Module** | Synthetic factory AQI tiers (`50–119`, `250–349`) | Ambient vs workplace distinction + sector profiles + manual measured calculator |
| **Database & Tests** | 0-byte `db.sqlite3`, 0 tests | 10 indexed ORM models, idempotent migrations, 30+ automated tests |

---

## 6. Literature Review (Verified References)

1. **Central Pollution Control Board (CPCB), Ministry of Environment, Forest & Climate Change, Government of India (2014).** *National Air Quality Index (NAQI) – Technical Study with IIT Kanpur.* Establishes the 8-pollutant segmented linear interpolation formula, 24-hr/8-hr averaging windows, minimum 16-hour data capture, and 3-pollutant minimum rule requiring $\text{PM}_{2.5}$ or $\text{PM}_{10}$.
2. **World Health Organization (WHO) (2021).** *WHO Global Air Quality Guidelines: Particulate Matter ($\text{PM}_{2.5}$ and $\text{PM}_{10}$), Ozone, Nitrogen Dioxide, Sulfur Dioxide and Carbon Monoxide.* Establishes evidence-based short-term (24h/8h) and long-term thresholds linking fine particulates and reactive gases to acute airway inflammation, asthma exacerbation, and cardiovascular mortality.
3. **U.S. Environmental Protection Agency (US EPA) (2024).** *Reconsideration of the National Ambient Air Quality Standards for Particulate Matter (89 FR 16202).* Updates primary annual $\text{PM}_{2.5}$ standard to $9.0\,\mu\text{g/m}^3$ and lowers the upper Good AQI breakpoint to $9.0\,\mu\text{g/m}^3$ (effective May 6, 2024).
4. **Copernicus Atmosphere Monitoring Service (CAMS) & ECMWF ERA5 via Open-Meteo.** Provides hourly atmospheric composition modeling ($\text{PM}_{2.5}$, $\text{PM}_{10}$, $\text{NO}_2$, $\text{SO}_2$, $\text{CO}$, $\text{O}_3$) and historical meteorological reanalysis under CC-BY 4.0 licensing.
5. **Ke, G., et al. (2017) & Friedman, J. H. (2001).** *Gradient Boosting Decision Trees & Histogram-Based Splitting.* Demonstrates that histogram binning enables fast, memory-efficient, accurate non-linear regression on tabular environmental lag features with low CPU overhead.

---

## 7. Functional & Non-Functional Requirements

### Functional Requirements
- **FR-1:** Dynamic city/district autocomplete and disambiguation across India and globally.
- **FR-2:** Real-time air quality display clearly separating ground station observations (CPCB CAAQMS) from regional model estimates (Open-Meteo CAMS).
- **FR-3:** Exact CPCB and US EPA AQI calculation with unit standardization ($\text{CO}: \mu\text{g/m}^3 \to \text{mg/m}^3$).
- **FR-4:** Multi-horizon forecasting (`+1h, +3h, +6h, +12h, +24h, +48h`) combining external CAMS forecast curves and local ML predictions with 80% empirical prediction intervals.
- **FR-5:** Personalized health exposure assessment across 7 population groups without clinical diagnosis or DB storage of medical profiles.
- **FR-6:** Industrial sector exposure analysis supporting ambient monitoring and manual measured pollutant input.
- **FR-7:** Multi-city comparison excluding unavailable cities from rankings.

### Non-Functional Requirements
- **NFR-1 (Resource Efficiency):** Runs reliably on 4 GB RAM Windows laptops and 512 MB Linux cloud containers.
- **NFR-2 (Security & Privacy):** Zero hardcoded credentials; HTTPS external requests; CSRF protection; log secret redaction; zero PII/health persistence.
- **NFR-3 (Resilience):** Configurable HTTP timeouts, bounded exponential backoff, and stale-cache fallback (`Data Unavailable` when offline).
- **NFR-4 (Maintainability):** Modular service separation, versioned JSON knowledge rules, and automated CI-ready Django test coverage.

---

## 8. System Architecture, DFD & Use Case Diagrams

### System Architecture
```mermaid
flowchart TB
    subgraph Client["Presentation Layer (Bootstrap 5 + Chart.js)"]
        UI[Home / Live AQI / Forecast / Health / Industrial / Compare / ML Insights]
    end
    subgraph Web["Django Controller & Security Layer"]
        VW[Thin Views + Forms + Rate Limiter + CSRF]
    end
    subgraph Services["Domain Services Layer"]
        GEO[Geocoding Service]
        AQ[Air Quality & CPCB Service]
        WX[Weather Service]
        CALC[CPCB & US AQI Engine]
        FC[Forecast Orchestrator]
        HLTH[Health & Recommendation Engine]
        IND[Industrial Analysis Service]
    end
    subgraph ML["Local ML Pipeline"]
        ING[CAMS+ERA5 Parquet Ingestion]
        FE[Leak-Free Feature Engineering]
        TR[Multi-Horizon Trainer & Evaluator]
        INF[Lazy Singleton Forecaster]
    end
    subgraph Data["Storage & External Feeds"]
        DB[(SQLite ORM)]
        JSON[(WHO/CPCB Reference JSON)]
        EXT[Open-Meteo + CPCB CAAQMS]
    end
    UI --> VW
    VW --> GEO & FC & HLTH & IND
    FC --> AQ & WX & INF
    AQ & WX & GEO --> EXT
    AQ --> CALC
    HLTH & IND --> JSON
    ING --> FE --> TR --> INF
    VW & TR --> DB
```

### Level-1 Data Flow Diagram (DFD)
```mermaid
flowchart LR
    User((User)) -->|City Query / Health Profile / Manual Readings| WebApp[BreatheIQ Django App]
    WebApp -->|HTTPS Geocoding & Telemetry| OpenMeteo[(Open-Meteo APIs)]
    WebApp -->|HTTPS Station Feed| CPCB[(CPCB CAAQMS Feed)]
    OpenMeteo -->|Hourly Pollutants & Weather| WebApp
    CPCB -->|Station AQI & Sub-Indices| WebApp
    WebApp -->|96h Lag Features| MLModel[(Local ML Bundle)]
    MLModel -->|Forecasts + 80% Intervals| WebApp
    WebApp -->|Read/Write Metadata & Cache| SQLite[(SQLite DB)]
    WebApp -->|AQI Dashboards, Charts & Precautions| User
```

### Use Case Diagram
```mermaid
flowchart LR
    Citizen((Citizen / Commuter))
    Patient((Sensitive Group / Patient))
    Worker((Industrial / Outdoor Worker))
    Admin((Engineer / Researcher))

    UC1([Search City & Inspect Live AQI])
    UC2([View 24h Forecast & Low-Exposure Window])
    UC3([Run Personalized Health Exposure Check])
    UC4([Analyze Industrial Sector & Manual Readings])
    UC5([Compare Multiple Cities])
    UC6([Inspect ML Metrics & Retrain via CLI])

    Citizen --> UC1 & UC2 & UC5
    Patient --> UC1 & UC2 & UC3
    Worker --> UC3 & UC4
    Admin --> UC6
```

---

## 9. Database Design

BreatheIQ uses 10 normalized, indexed Django ORM tables (`predictor/models.py`):
- `DataSource`: Provider provenance (`open_meteo_aq`, `open_meteo_wx`, `cpcb_caaqms`, `local_ml`).
- `Location`: Geocoded coordinates, state, country, timezone, featured status.
- `MonitoringStation`: Ground station metadata linked to `Location` and `DataSource`.
- `AirQualityReading` & `WeatherReading`: Indexed time-series storage with `UniqueConstraint` preventing duplicate ingestion.
- `ModelVersion` & `ModelEvaluation`: Tracks active model version, feature schema, dataset coverage, per-horizon and per-city test MAE/RMSE/R², baseline skill, residual quantiles, and inference latency.
- `AQIForecast`: Stores multi-horizon external or local forecasts.
- `HealthReference`: Mirrors versioned WHO/CPCB/EPA guidelines.
- `ContactInquiry`: Stores non-medical support messages. *(Personal health questionnaire inputs are deliberately NOT stored in any table.)*

---

## 10. Mathematical & Algorithmic Methodology

### A. CPCB National AQI Interpolation
For concentration $C_p$ within continuous bracket $[B_{LO}, B_{HI}]$ mapping to $[I_{LO}, I_{HI}]$:
$$I_p = \frac{I_{HI} - I_{LO}}{B_{HI} - B_{LO}} (C_p - B_{LO}) + I_{LO}$$
Overall AQI is $\max_p(I_p)$ over valid pollutants satisfying 24h ($\ge 16$ hourly samples for $\text{PM}_{2.5}, \text{PM}_{10}, \text{NO}_2, \text{SO}_2, \text{NH}_3$) or 8h ($\ge 6$ hourly samples for $\text{CO}, \text{O}_3$) windows, requiring $\ge 3$ pollutants including $\text{PM}_{2.5}$ or $\text{PM}_{10}$.

### B. Multi-Horizon ML Forecasting Algorithm
For each horizon $h \in \{1, 3, 6, 12, 24, 48\}$ hours:
1. Construct $46$ leak-free features strictly from issue time $\le t$ (lags `1..48h`, rolling 6h/24h mean & std, meteorological state at $t$, spatial coordinates, and deterministic calendar Fourier cycles for $t+h$).
2. Evaluate five candidates chronologically (`Train <= 2025-06-30`, `Val = 2025-07..12`, `Test = 2026`): Persistence, Seasonal Naive, Ridge Regression, Random Forest Regressor, and Histogram Gradient Boosting Regressor.
3. Promote the ML regressor only if it improves upon both baselines on Validation MAE.
4. Derive empirical 80% uncertainty bounds from Validation residual quantiles ($q_{10}, q_{90}$).

---

## 11. Implementation Summary

The refactored platform organizes implementation across clean responsibilities:
- `predictor/services/aqi_calculator.py`: Continuous CPCB NAQI (8 pollutants) & US EPA AQI (May 2024 $\text{PM}_{2.5}$) engines.
- `predictor/services/geocoding_service.py`: Exact-match-prioritized Open-Meteo city/district search & disambiguation.
- `predictor/services/air_quality_service.py` & `weather_service.py`: HTTPS clients with bounded retries, 15-minute cache + stale fallback, and live CPCB CAAQMS matching.
- `predictor/services/forecast_service.py`: Concurrent 3-thread data orchestrator combining CAMS forecasts and lazy-loaded local ML horizon models.
- `predictor/services/health_risk_service.py` & `recommendation_service.py`: Evidence-based exposure scoring grounded in `data/reference/health_knowledge_base.json`.
- `predictor/services/industrial_analysis_service.py`: Sector profiles and manual concentration calculator grounded in `data/reference/industrial_pollutants.json`.

---

## 12. Actual Model Evaluation Results (Unseen 2026 Holdout Year, $N = 50,976$)

| Horizon | Selected Model | Test MAE | Persistence MAE | Seasonal Naive MAE | Skill vs Persistence | RMSE | $R^2$ | 80% Coverage | 1-Row Latency |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **+1h** | `HistGradientBoosting` | 2.188 | 6.181 | 42.096 | +64.61% | 4.044 | 0.9989 | 74.50% | 5.37 ms |
| **+3h** | `RandomForestRegressor` | 6.492 | 17.711 | 42.096 | +63.35% | 11.185 | 0.9914 | 71.51% | 3.69 ms |
| **+6h** | `HistGradientBoosting` | 13.615 | 31.859 | 42.096 | +57.27% | 21.456 | 0.9682 | 70.28% | 9.45 ms |
| **+12h** | `HistGradientBoosting` | 22.625 | 47.430 | 42.096 | +52.30% | 35.732 | 0.9119 | 70.42% | 7.73 ms |
| **+24h** | `HistGradientBoosting` | 36.766 | 42.096 | 42.096 | +12.66% | 57.232 | 0.7739 | 68.20% | 4.84 ms |
| **+48h** | `HistGradientBoosting` | 50.638 | 56.949 | 56.949 | +11.08% | 74.541 | 0.6164 | 67.90% | 3.56 ms |

---

## 13. Actual Testing & Performance Results

- **Automated Test Suite:** `34` tests (`33` deterministic tests passed in `4.107s`; `1` live smoke test passed separately in `19.672s` across Mathura, Delhi, Mumbai, Lucknow, Kanpur, and Jaipur).
- **Resource & Latency Benchmarks:** Django boot RSS `46.66 MB` (`1.29s`), lazy-loaded 6-horizon bundle size `2,776.27 KB` (vs `7.29 MB` legacy static model), peak RSS after ML inference `185.89 MB`, cached page delivery `111–136 ms`, `ThreadPoolExecutor` concurrency speedup `2.96×` (`451.4 ms -> 152.7 ms`).
- **Live HTTP Server Verification:** All 13 tested GET routes/static assets and CSRF-protected health/industrial POST endpoints returned `HTTP 200`.

---

## 14. Limitations, Future Scope & Conclusion

### Limitations
1. Trained on gridded CAMS/ERA5 reanalysis over 6 Indian cities rather than localized street-level CAAQMS historical archives.
2. Empirical 80% validation intervals under-cover (`67.9–74.5%`) during sharp winter `Severe` episodes at `+24h/+48h`.
3. Health assessment communicates guideline-based exposure tiers rather than clinical diagnoses due to absence of patient cohort data.
4. Chrome DevTools automated UI screenshot walkthrough was blocked in this environment due to Chrome remote debugging port not being active; visual browser verification is left to local developer launch.

### Future Scope
- Expand historical training ingestion to 25+ Indian Tier-1/Tier-2 cities and integrate multi-year station-level CPCB historical archives when openly accessible via API.
- Add conformalized quantile regression to sharpen 80%/90% uncertainty bounds during winter pollution episodes.
- Connect optional PostgreSQL persistence (`DATABASE_URL`) for long-term station reading retention in cloud deployments.

### Conclusion
BreatheIQ achieves a scientifically defensible, memory-efficient, secure, and thoroughly tested end-to-end air quality intelligence platform suitable for academic defense, real-world civic awareness, and resource-constrained deployment.

---

## 15. References

1. Central Pollution Control Board (CPCB) & IIT Kanpur (2014). *National Air Quality Index (NAQI)*. https://cpcb.gov.in/National-Air-Quality-Index/
2. World Health Organization (2021). *WHO Global Air Quality Guidelines*. https://www.who.int/publications/i/item/9789240034228
3. US Environmental Protection Agency (2024). *Update to the PM2.5 National Ambient Air Quality Standards & AQI Breakpoints*. https://www.epa.gov/pm-pollution
4. Open-Meteo APIs (CAMS Air Quality, Geocoding, Weather & ERA5 Archive). https://open-meteo.com/en/docs/air-quality-api
5. Scikit-learn Documentation: `HistGradientBoostingRegressor` & `RandomForestRegressor`. https://scikit-learn.org/

