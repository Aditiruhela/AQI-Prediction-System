"""
Evidence-based Personalized Health Risk Assessment Service.

Scientifically responsible design:
- Uses version-controlled WHO 2021 / CPCB NAQI / US EPA rules from data/reference/health_knowledge_base.json.
- Never diagnoses medical conditions ("You have asthma/bronchitis/lung cancer").
- Never invents unvalidated disease probability percentages ("Asthma risk 85%").
- Separates acute short-term effects from long-term exposure associations.
- Never persists user health inputs to database or sends them to external APIs.
- Flags severe symptoms immediately to prevent false reassurance even on low-AQI days.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.conf import settings

from predictor.services.aqi_calculator import classify_cpcb_aqi
from predictor.services.recommendation_service import build_population_recommendations

SEVERE_SYMPTOM_FLAGS = {
    'chest_pain': 'Chest pain or pressure',
    'shortness_of_breath_rest': 'Shortness of breath at rest',
    'severe_wheezing': 'Severe wheezing or difficulty speaking full sentences',
    'dizziness_confusion': 'Dizziness, confusion, or fainting sensation',
}

MILD_SYMPTOM_LABELS = {
    'mild_cough': 'Mild cough or throat irritation',
    'eye_nose_irritation': 'Watery eyes or nasal irritation',
    'fatigue_headache': 'Unusual headache or fatigue outdoors',
}


@lru_cache(maxsize=2)
def load_health_knowledge_base() -> dict[str, Any]:
    path = Path(settings.REFERENCE_DATA_DIR) / 'health_knowledge_base.json'
    return json.loads(path.read_text(encoding='utf-8'))


def _find_band_rule(kb: dict[str, Any], aqi_val: float | None) -> dict[str, Any]:
    val = aqi_val if aqi_val is not None else 100.0
    for rule in kb.get('aqi_band_guidance', []):
        if rule['min_aqi'] <= val <= rule['max_aqi']:
            return rule
    return kb['aqi_band_guidance'][-1]


def assess_personalized_health_risk(
    *,
    current_aqi: float | None,
    forecast_peak_aqi: float | None = None,
    dominant_pollutant: str | None = None,
    pollutants: dict[str, float | None] | None = None,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Compute personalized exposure risk level, transparent rule explanations,
    acute vs long-term concerns, symptom safety alerts, and group precautions.
    """
    kb = load_health_knowledge_base()
    prof = profile or {}
    dom = dominant_pollutant or 'PM2.5'
    poll_rules = kb.get('pollutant_rules', {})
    dom_rule = poll_rules.get(dom, poll_rules.get('PM2.5'))

    effective_aqi = max(
        [v for v in (current_aqi, forecast_peak_aqi) if v is not None],
        default=None,
    )
    band_rule = _find_band_rule(kb, effective_aqi)
    cat_info = classify_cpcb_aqi(effective_aqi)

    # Check severe clinical red-flag symptoms FIRST (prevent false reassurance!)
    reported_symptoms = set(prof.get('symptoms') or [])
    severe_reported = [
        SEVERE_SYMPTOM_FLAGS[s] for s in reported_symptoms if s in SEVERE_SYMPTOM_FLAGS
    ]
    mild_reported = [
        MILD_SYMPTOM_LABELS[s] for s in reported_symptoms if s in MILD_SYMPTOM_LABELS
    ]

    # Exposure & vulnerability factor scoring (transparent additive points -> qualitative tier, NOT disease %)
    explanations: list[dict[str, str]] = []
    score = 0

    if effective_aqi is not None:
        if effective_aqi <= 50:
            score += 0
            explanations.append({
                'factor': f'Ambient CPCB AQI ({effective_aqi:.0f} — {cat_info["label"]})',
                'effect': 'Baseline low ambient pollution load.',
            })
        elif effective_aqi <= 100:
            score += 1
            explanations.append({
                'factor': f'Ambient CPCB AQI ({effective_aqi:.0f} — {cat_info["label"]})',
                'effect': 'Mild ambient burden; sensitive airways may notice minor discomfort.',
            })
        elif effective_aqi <= 200:
            score += 2
            explanations.append({
                'factor': f'Ambient CPCB AQI ({effective_aqi:.0f} — {cat_info["label"]})',
                'effect': 'Moderate ambient burden increases respiratory irritation during exertion.',
            })
        elif effective_aqi <= 300:
            score += 3
            explanations.append({
                'factor': f'Ambient CPCB AQI ({effective_aqi:.0f} — {cat_info["label"]})',
                'effect': 'Poor air quality affects most exposed individuals over prolonged periods.',
            })
        elif effective_aqi <= 400:
            score += 4
            explanations.append({
                'factor': f'Ambient CPCB AQI ({effective_aqi:.0f} — {cat_info["label"]})',
                'effect': 'Very Poor air quality poses significant acute respiratory and cardiac stress.',
            })
        else:
            score += 5
            explanations.append({
                'factor': f'Ambient CPCB AQI ({effective_aqi:.0f} — {cat_info["label"]})',
                'effect': 'Severe episode affects healthy people as well as vulnerable groups.',
            })

    if forecast_peak_aqi is not None and current_aqi is not None and forecast_peak_aqi - current_aqi >= 30:
        explanations.append({
            'factor': f'Upcoming Forecast Peak ({forecast_peak_aqi:.0f} vs Current {current_aqi:.0f})',
            'effect': 'Assessment reflects expected peak exposure in the next 24 hours rather than current snapshot alone.',
        })

    age_group = prof.get('age_group') or 'adult'
    if age_group == 'child':
        score += 1
        explanations.append({
            'factor': 'Age Group: Child / Adolescent',
            'effect': 'Developing lungs and higher minute ventilation per kg body weight raise inhaled dose.',
        })
    elif age_group == 'older_adult':
        score += 1
        explanations.append({
            'factor': 'Age Group: Older Adult (65+)',
            'effect': 'Lower cardiopulmonary reserve increases sensitivity to PM2.5, NO2, and O3.',
        })

    if prof.get('has_asthma') or prof.get('has_respiratory_condition'):
        score += 2
        explanations.append({
            'factor': 'Existing Respiratory Condition (Asthma / COPD / Chronic Bronchitis)',
            'effect': 'Heightened airway hyper-responsiveness lowers the threshold for irritation and flare-ups.',
        })

    if prof.get('has_cardiovascular_condition'):
        score += 2
        explanations.append({
            'factor': 'Existing Cardiovascular Condition',
            'effect': 'Fine PM2.5 and carbon monoxide increase vascular inflammation and cardiac oxygen strain.',
        })

    if prof.get('smoking_status') in ('current', 'regular_secondhand'):
        score += 1
        explanations.append({
            'factor': 'Tobacco Smoke / Secondhand Smoke Exposure',
            'effect': 'Combines additively with ambient particulates to impair mucociliary clearance.',
        })

    outdoor_hrs = float(prof.get('daily_outdoor_hours') or 0)
    if outdoor_hrs >= 4:
        score += 1
        explanations.append({
            'factor': f'Extended Outdoor Exposure ({outdoor_hrs:g} hrs/day)',
            'effect': 'Cumulative inhaled dose rises proportionally with outdoor duration.',
        })

    ind_hrs = float(prof.get('industrial_working_hours') or 0)
    if ind_hrs > 0 or prof.get('occupational_exposure') == 'industrial':
        score += 1
        explanations.append({
            'factor': f'Industrial Workplace Context ({ind_hrs:g} hrs/day)',
            'effect': 'Localized industrial fumes or dusts may exceed city-wide ambient monitors.',
        })

    if prof.get('activity_level') == 'vigorous' and (effective_aqi or 0) > 100:
        score += 1
        explanations.append({
            'factor': 'Vigorous Physical Activity',
            'effect': 'Mouth breathing and 5–10x ventilation rate pull pollutants deeper into lower airways.',
        })

    # Map score to qualitative Exposure Risk Tier (NOT medical diagnosis or fake %)
    if score <= 1:
        risk_tier = 'Low Exposure Concern'
        tier_color = '#10b981'
    elif score <= 3:
        risk_tier = 'Moderate Exposure Concern'
        tier_color = '#f59e0b'
    elif score <= 5:
        risk_tier = 'Elevated Exposure Concern'
        tier_color = '#f97316'
    elif score <= 7:
        risk_tier = 'High Exposure Concern'
        tier_color = '#ef4444'
    else:
        risk_tier = 'Very High Exposure Concern'
        tier_color = '#991b1b'

    if severe_reported:
        risk_tier = 'Urgent Symptom Evaluation Recommended'
        tier_color = '#dc2626'

    group_recommendations = build_population_recommendations(
        aqi=effective_aqi,
        dominant_pollutant=dom,
        pollutant_rule=dom_rule,
        profile=prof,
    )

    references = [
        {
            'name': band_rule['source_name'],
            'url': band_rule['source_url'],
            'rule_id': band_rule['rule_id'],
        },
        {
            'name': dom_rule['source_name'],
            'url': dom_rule['source_url'],
            'rule_id': dom_rule['rule_id'],
        },
    ]

    return {
        'risk_tier': risk_tier,
        'tier_color': tier_color,
        'effective_aqi': effective_aqi,
        'aqi_category': cat_info['label'],
        'dominant_pollutant': dom,
        'pollutants': pollutants or {},
        'explanations': explanations,
        'acute_effects': list(band_rule.get('acute_concerns', [])) + [dom_rule['acute_effects']],
        'long_term_associations': list(band_rule.get('chronic_notes', [])) + [dom_rule['chronic_effects']],
        'severe_symptom_alert': {
            'triggered': len(severe_reported) > 0,
            'symptoms': severe_reported,
            'message': (
                'You reported potentially serious cardiorespiratory symptoms '
                f'({", ".join(severe_reported)}). Regardless of the outdoor AQI level, '
                'do NOT rely on an environmental dashboard for reassurance—seek prompt in-person '
                'medical attention or emergency care.'
            )
            if severe_reported
            else '',
        },
        'mild_symptoms_noted': mild_reported,
        'group_recommendations': group_recommendations,
        'references': references,
        'reviewed_date': kb.get('reviewed_date'),
        'medical_disclaimer': kb.get('medical_disclaimer'),
        'limitations': [
            'Exposure tiers reflect environmental and self-reported vulnerability factors based on WHO/CPCB/EPA public health guidelines—not a clinical diagnostic score.',
            'No personal health inputs are stored in the BreatheIQ database or sent to external APIs.',
            'Does not prescribe medications or replace individualized medical advice.',
        ],
    }
