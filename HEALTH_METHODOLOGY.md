# BreatheIQ – Personalized Health Risk Assessment Methodology (`HEALTH_METHODOLOGY.md`)

**Knowledge Base Version:** `2026.12`  
**Last Reviewed:** `2026-12-22`

---

## 1. Scientific & Ethical Principles

1. **No Clinical Diagnosis:** Air quality exposure alone cannot diagnose asthma, bronchitis, COPD, heart disease, or lung cancer. BreatheIQ never outputs statements such as `"You have asthma"` or `"You have bronchitis"`.
2. **No Fabricated Disease Probabilities:** Because no verified clinical cohort dataset with longitudinal patient outcomes exists in this project, BreatheIQ never invents synthetic probabilities (e.g., `"Asthma risk 85%"`).
3. **Evidence-Based Personalized Exposure Assessment:** Combines environmental burden (current AQI + 24h forecast peak AQI + dominant pollutant) with self-reported physiological and occupational exposure factors using published public health guidelines.
4. **Privacy by Design:** User health inputs (age group, conditions, smoking exposure, outdoor/industrial hours, symptoms) are processed strictly in RAM during the HTTP request, **never written to the database**, **never logged**, and **never sent to external APIs**.
5. **Urgent Symptom Safety Guard:** If a user reports potentially severe cardiorespiratory red-flag symptoms (chest pain/pressure, shortness of breath at rest, severe wheezing, dizziness/confusion), the system immediately surfaces an **Urgent Symptom Evaluation Recommended** notice regardless of the outdoor AQI level, preventing false reassurance.

---

## 2. Authoritative Reference Knowledge Base

All rules are separated from Python code in version-controlled `data/reference/health_knowledge_base.json` and mirrored in `HealthReference` DB records:

| Standard / Agency | Scope & Key Thresholds Used | Reference |
| :--- | :--- | :--- |
| **CPCB National AQI (India)** | 6-tier scale (`0–50` Good, `51–100` Satisfactory, `101–200` Moderately Polluted, `201–300` Poor, `301–400` Very Poor, `401–500` Severe) | [CPCB NAQI](https://cpcb.gov.in/National-Air-Quality-Index/) |
| **WHO Global Air Quality Guidelines (2021)** | Short-term 24h guidelines: PM2.5 `15 µg/m³`, PM10 `45 µg/m³`, NO2 `25 µg/m³`, SO2 `40 µg/m³`, CO `4 mg/m³`; 8h O3 `100 µg/m³` | [WHO AQG 2021](https://www.who.int/publications/i/item/9789240034228) |
| **US EPA AirNow & Pollutant Guides** | Sensitive-group thresholds, ozone/CO mask limitations, and May 2024 PM2.5 AQI revision | [EPA AirNow](https://www.airnow.gov/aqi/aqi-basics/) |

---

## 3. Factor Integration & Explainability

The module evaluates:
- **Effective Environmental Burden:** Maximum of current CPCB-scale AQI and 24-hour forecast peak AQI.
- **Dominant Pollutant Mechanism:**
  - *PM2.5 / PM10:* Alveolar/bronchial penetration, airway inflammation, cardiovascular strain.
  - *NO2 / SO2:* Airway hyper-responsiveness and bronchoconstriction.
  - *O3:* Photochemical oxidative airway irritation (note: particulate masks do not filter O3).
  - *CO:* Carboxyhemoglobin formation reducing myocardial oxygen delivery (note: particulate masks do not filter CO).
- **Vulnerability & Exposure Modifiers:** Age (`child`, `older_adult`), existing asthma/respiratory/cardiovascular conditions, smoke exposure, daily outdoor hours ($\ge 4\text{h}$), industrial shift context, and vigorous exertion.
- **Explainable Output:** Every triggered modifier appears in an explicit **"Why This Assessment Was Generated"** audit trail alongside separate **Short-Term (Acute)** and **Long-Term Exposure Association** summaries.
- **7 Population-Specific Guidance Panels:** General Population, Children & Adolescents, Older Adults (65+), Respiratory Conditions, Cardiovascular Conditions, Outdoor Workers, and Industrial Workers.

---

## 4. Limitations & Medical Disclaimer

- Qualitative exposure concern tiers (`Low` through `Very High` / `Urgent Symptom Evaluation Recommended`) communicate relative exposure risk rather than a medical diagnosis.
- BreatheIQ does not recommend prescription drugs or clinical treatments.
- Indoor pollution sources (biomass cooking, incense, unvented gas appliances, workplace shop-floor fumes) can exceed outdoor ambient readings.
