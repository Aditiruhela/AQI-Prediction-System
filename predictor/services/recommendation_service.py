"""
Evidence-based population-group precautions generator backed by versioned JSON rules.
Generates tailored guidance for 7 distinct groups without arbitrary static disease dicts.
"""

from __future__ import annotations

from typing import Any


def build_population_recommendations(
    *,
    aqi: float | None,
    dominant_pollutant: str | None,
    pollutant_rule: dict[str, Any] | None,
    profile: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """
    Generate structured recommendations for:
    - general_population
    - children
    - older_adults
    - respiratory_conditions
    - cardiovascular_conditions
    - outdoor_workers
    - industrial_workers
    """
    level = aqi if aqi is not None else 100.0
    dom = dominant_pollutant or 'PM2.5'
    profile = profile or {}

    is_particulate = dom in ('PM2.5', 'PM10')
    is_gas = dom in ('O3', 'CO', 'NO2', 'SO2')

    # Common protective action anchored to AQI severity
    if level <= 50:
        intensity = 'normal'
        mask_note = 'No mask needed for ambient air quality.'
    elif level <= 100:
        intensity = 'watchful'
        mask_note = 'Sensitive individuals may carry a well-fitted N95/FFP2 mask near busy roads.'
    elif level <= 200:
        intensity = 'moderate_precaution'
        mask_note = (
            'Wear a well-fitted N95/FFP2 respirator during prolonged roadside or dusty exposure.'
            if is_particulate
            else 'Limit exertion near emission corridors; particulate masks do not filter O3/CO gases.'
        )
    elif level <= 300:
        intensity = 'high_precaution'
        mask_note = (
            'Wear a snug N95/FFP2 respirator outdoors; avoid prolonged outdoor exertion.'
            if is_particulate
            else 'Minimize outdoor time during peak pollution; indoor clean air is strongly advised.'
        )
    else:
        intensity = 'strict_precaution'
        mask_note = 'Stay indoors with filtered air as much as possible; use fitted N95/FFP2 only for essential outdoor travel.'

    dom_tips = list((pollutant_rule or {}).get('primary_precautions', []))

    groups: dict[str, dict[str, Any]] = {
        'general_population': {
            'title': 'General Population',
            'items': [
                mask_note,
                'Prefer lower-exposure hours (see Forecast Dashboard) for commuting or outdoor fitness.'
                if level > 100
                else 'Normal outdoor activities are generally well tolerated.',
                *(dom_tips[:1]),
            ],
        },
        'children': {
            'title': 'Children & Adolescents',
            'items': [
                'Move outdoor sports and playground sessions indoors when AQI exceeds 200.'
                if level > 200
                else ('Shorten intense outdoor play and monitor for coughing if AQI > 100.'
                      if level > 100
                      else 'Normal outdoor play is appropriate; keep classrooms well ventilated.'),
                'Avoid routes along heavy diesel traffic during school commutes.',
                'Ensure adequate hydration and seek pediatric evaluation if persistent wheezing occurs.',
            ],
        },
        'older_adults': {
            'title': 'Older Adults (65+)',
            'items': [
                'Replace early-morning outdoor walks (when winter inversions trap pollutants) with midday or indoor walking.'
                if level > 100
                else 'Outdoor walks are generally safe; monitor forecast trends for afternoon ozone or evening spikes.',
                'Keep indoor living spaces sealed against dust during high-AQI periods; use HEPA air filtration if available.',
                'Continue prescribed routine medications without self-alteration and consult a clinician if fatigue or breathlessness increases.',
            ],
        },
        'respiratory_conditions': {
            'title': 'People with Respiratory Conditions (Asthma / COPD)',
            'items': [
                'Follow your clinician-prescribed asthma/COPD action plan and keep prescribed rescue inhalers accessible.'
                if level > 50
                else 'Continue your standard respiratory management plan.',
                'Avoid vigorous outdoor exercise and smoke/incense/dust exposure when AQI exceeds 100.'
                if level > 100
                else 'Take breaks if any mild airway discomfort occurs near traffic.',
                'Wear a well-fitted N95/FFP2 respirator outdoors during elevated PM2.5/PM10 episodes.'
                if is_particulate and level > 100
                else 'Avoid peak afternoon sun/traffic hours if gaseous pollutants (O3/NO2/SO2) dominate.',
            ],
        },
        'cardiovascular_conditions': {
            'title': 'People with Cardiovascular Conditions',
            'items': [
                'Avoid heavy physical exertion outdoors when AQI > 100, as fine PM2.5 and CO can increase cardiac oxygen demand.'
                if level > 100
                else 'Light-to-moderate activity is generally safe; monitor symptoms during sudden pollution spikes.',
                'Avoid enclosed garages, idling traffic, and unvented combustion sources (key CO risk).'
                if dom == 'CO' or level > 150
                else 'Monitor blood pressure and notify your physician promptly if unusual chest discomfort or palpitations occur.',
                'Maintain indoor clean air and avoid temperature/pollution shock during early mornings.',
            ],
        },
        'outdoor_workers': {
            'title': 'Outdoor Workers',
            'items': [
                'Use employer-provided certified N95/FFP2 respirators with proper seal check during high-particulate shifts.'
                if level > 100
                else 'Keep particulate PPE handy near high-dust roadsides or construction zones.',
                'Schedule heavy physical labor away from peak pollution hours and take clean-air rest breaks.',
                'Stay hydrated and rotate duties indoors when AQI exceeds 300 (Very Poor / Severe).',
            ],
        },
        'industrial_workers': {
            'title': 'Industrial Workers',
            'items': [
                'Follow site-specific occupational PPE (N95/P100 for dusts; chemical-cartridge or supplied-air respirators for gases/vapors—never rely on dust masks for toxic gases).',
                'Verify local exhaust ventilation, enclosed conveyance, and workplace gas/dust monitors remain active.',
                'Remember that ambient city AQI underestimates localized shop-floor or stack-vicinity exposures.',
            ],
        },
    }

    # Add note if non-particulate dominant gas
    if is_gas and level > 100:
        groups['general_population']['items'].append(
            f'Because {dom} is a gas, standard cloth/N95 masks do not filter {dom}; reducing exposure time outdoors is the primary safeguard.'
        )

    # Highlight profile-specific groups first in metadata if provided
    highlighted: list[str] = ['general_population']
    age = profile.get('age_group')
    if age == 'child':
        highlighted.append('children')
    elif age == 'older_adult':
        highlighted.append('older_adults')
    if profile.get('has_asthma') or profile.get('has_respiratory_condition'):
        highlighted.append('respiratory_conditions')
    if profile.get('has_cardiovascular_condition'):
        highlighted.append('cardiovascular_conditions')
    if (profile.get('daily_outdoor_hours') or 0) >= 4 or profile.get('occupational_exposure') == 'outdoor':
        highlighted.append('outdoor_workers')
    if (profile.get('industrial_working_hours') or 0) > 0 or profile.get('occupational_exposure') == 'industrial':
        highlighted.append('industrial_workers')

    for key, grp in groups.items():
        grp['is_relevant_to_user'] = key in highlighted
        grp['intensity'] = intensity

    return groups
