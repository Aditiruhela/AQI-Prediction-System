# BreatheIQ – AI-Based Air Quality Forecasting & Personalized Health Risk Assessment

**BreatheIQ** is a production-ready Django web platform for real-time air quality intelligence, scientifically compliant Indian National AQI (CPCB) and US EPA AQI calculation, genuine multi-horizon machine learning forecasting (`+1h` to `+48h`), industrial exposure awareness, and evidence-based personalized health guidance—engineered to run cleanly on a 4 GB RAM laptop without paid API keys.

---

## Key Capabilities

1. **Dynamic Location Intelligence (Keyless):** Searches any Indian city, district, or global location via Open-Meteo Geocoding with exact-match ranking and state disambiguation.
2. **Ground Station vs Regional Model Transparency:** Displays official **CPCB CAAQMS** monitoring station AQI and pollutant sub-indices side-by-side with **Open-Meteo CAMS** raw pollutant concentrations ($\text{PM}_{2.5}, \text{PM}_{10}, \text{NO}_2, \text{SO}_2, \text{CO}, \text{O}_3$) and **Open-Meteo Weather** meteorology.
3. **Scientifically Compliant AQI Engines:** Continuous piecewise linear interpolation across all 8 CPCB pollutants (with 24h/8h averaging completeness checks and unit conversion $\text{CO}\ \mu\text{g/m}^3 \to \text{mg/m}^3$) plus separate May 2024 US EPA AQI calculation.
4. **Genuine Multi-Horizon ML Forecasting:** Chronological regression models (`HistGradientBoosting` / `RandomForestRegressor`) trained on `208,800` hourly records (`2023–2026`) across 6 Indian cities, benchmarked against Persistence and Seasonal Naive baselines with empirical 80% prediction intervals.
5. **Privacy-First Personalized Health Risk Assessment:** Evidence-based rules (`WHO 2021`, `CPCB`, `US EPA`) tailored across 7 population groups, with transparent explanations, urgent red-flag symptom warnings, and **zero DB persistence** of personal health data.
6. **Industrial Pollution Analysis:** Distinguishes ambient monitoring from workplace shift exposure across 6 industrial sectors and supports manual measured pollutant input.
7. **Multi-City Comparison & ML Insights:** Parallel city comparisons excluding unavailable readings (never fabricating `999`), plus a transparent ML validation dashboard.

---

## Quick Start (Windows PowerShell)

```powershell
# 1. Create virtual environment & install dependencies
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt

# 2. Configure environment
Copy-Item .env.example .env

# 3. Initialize database & seed reference data
python manage.py migrate
python manage.py seed_reference_data

# 4. Collect static assets & start server
python manage.py collectstatic --noinput
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser (`http://127.0.0.1:8000/healthz/` for health status).

### Optional ML Data & Retraining CLI
```powershell
python manage.py ingest_historical_data --start-date 2023-01-01
python manage.py validate_dataset
python manage.py train_aqi_models
python manage.py evaluate_aqi_models
python manage.py generate_forecasts Mathura
```

---

## Project Documentation

- [PROJECT_AUDIT.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/PROJECT_AUDIT.md) — Complete Phase 1 audit (25 verified findings & fixes)
- [DATASET_AUDIT.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/DATASET_AUDIT.md) — Legacy `.pkl` audit & CAMS/ERA5 historical provenance
- [ARCHITECTURE.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/ARCHITECTURE.md) — Layered system architecture & Mermaid diagrams
- [API_DOCUMENTATION.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/API_DOCUMENTATION.md) — Internal routes, JSON specs & upstream APIs
- [ML_METHODOLOGY.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/ML_METHODOLOGY.md) — Leak-free features, baselines & 2026 holdout metrics
- [HEALTH_METHODOLOGY.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/HEALTH_METHODOLOGY.md) — WHO/CPCB/EPA rules, ethics & disclaimers
- [SECURITY_CHECKLIST.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/SECURITY_CHECKLIST.md) — Credential rotation advisory & security controls
- [DEPLOYMENT.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/DEPLOYMENT.md) — Windows PowerShell & Render deployment guide
- [TEST_REPORT.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/TEST_REPORT.md) — Automated, live API & HTTP server test results
- [PROJECT_REPORT_CONTENT.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/PROJECT_REPORT_CONTENT.md) — Academic project report chapters & diagrams
- [VIVA_PREPARATION.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/VIVA_PREPARATION.md) — Technical Q&A for project defense
- [RESUME_PROJECT_DESCRIPTION.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/RESUME_PROJECT_DESCRIPTION.md) — Verified resume & interview summary
- [FINAL_COMPLETION_REPORT.md](file:///c:/Users/Dell/Downloads/AQI-Prediction-System/FINAL_COMPLETION_REPORT.md) — Full 22-section audit & completion summary
