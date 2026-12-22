"""
Scientifically responsible Industrial Pollution Analysis Service.

Distinguishes:
1. City-wide / nearby ambient monitoring data (does NOT change based on selected industry).
2. Typical industry-associated pollutants & workplace exposure awareness (from CPCB/EPA references).
3. Manual measured pollutant calculation mode (validates inputs and labels user-entered source).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.conf import settings

from predictor.services.aqi_calculator import calculate_cpcb_aqi, calculate_us_aqi


@lru_cache(maxsize=2)
def load_industrial_profiles() -> dict[str, Any]:
    path = Path(settings.REFERENCE_DATA_DIR) / 'industrial_pollutants.json'
    return json.loads(path.read_text(encoding='utf-8'))


def get_industry_choices() -> list[tuple[str, str]]:
    data = load_industrial_profiles()
    return [(k, v['label']) for k, v in data.get('industries', {}).items()]


def analyze_industrial_exposure(
    *,
    industry_type: str,
    exposure_hours: float = 8.0,
    ambient_context: dict[str, Any] | None = None,
    manual_pollutants: dict[str, float | None] | None = None,
) -> dict[str, Any]:
    """
    Build industrial pollution & occupational awareness assessment.

    Never invents factory AQI multipliers and never attributes ambient pollution
    to a specific facility without stack emissions & dispersion evidence.
    """
    profiles = load_industrial_profiles()
    industries = profiles.get('industries', {})
    selected = industries.get(industry_type) or industries.get('Other Industrial Facilities')
    selected_key = industry_type if industry_type in industries else 'Other Industrial Facilities'

    manual_analysis = None
    if manual_pollutants and any(v is not None for v in manual_pollutants.values()):
        cpcb_res = calculate_cpcb_aqi(manual_pollutants, is_time_averaged=False)
        us_res = calculate_us_aqi(manual_pollutants)
        manual_analysis = {
            'data_source': 'User-Entered Measured Concentrations (Instantaneous / Site Input)',
            'cpcb_aqi': cpcb_res.aqi,
            'cpcb_category': cpcb_res.category,
            'cpcb_color': cpcb_res.color,
            'dominant_pollutant': cpcb_res.dominant_pollutant,
            'cpcb_warnings': cpcb_res.warnings,
            'sub_indices': {
                k: {
                    'concentration': s.concentration,
                    'unit': s.unit,
                    'sub_index': s.sub_index,
                }
                for k, s in cpcb_res.sub_indices.items()
            },
            'us_aqi': us_res.aqi,
            'us_category': us_res.category,
        }

    # Extract 24h ambient trend from ambient_context if present
    ambient_trend: list[dict[str, Any]] = []
    ambient_summary = None
    if ambient_context and ambient_context.get('open_meteo'):
        om = ambient_context['open_meteo']
        cpcb_amb = om.get('cpcb_aqi_result') or {}
        ambient_summary = {
            'cpcb_aqi': cpcb_amb.get('aqi'),
            'category': cpcb_amb.get('category'),
            'color': cpcb_amb.get('color'),
            'dominant_pollutant': cpcb_amb.get('dominant_pollutant'),
            'observed_at': om.get('observed_at'),
            'provider_name': om.get('provider_name'),
            'pollutants': om.get('pollutants') or {},
            'cpcb_station': ambient_context.get('cpcb_station'),
        }
        # Last 24 hourly pollutant points for trend visualization
        for row in (om.get('hourly') or [])[-48:]:
            if row.get('PM2.5') is not None:
                ambient_trend.append({
                    'time': row['time_iso'],
                    'pm25': row.get('PM2.5'),
                    'pm10': row.get('PM10'),
                    'no2': row.get('NO2'),
                    'so2': row.get('SO2'),
                })
        ambient_trend = ambient_trend[-24:]

    return {
        'industry_key': selected_key,
        'industry_profile': selected,
        'exposure_hours': exposure_hours,
        'scientific_note': profiles.get('scientific_note'),
        'reviewed_date': profiles.get('reviewed_date'),
        'ambient_summary': ambient_summary,
        'ambient_trend': ambient_trend,
        'manual_analysis': manual_analysis,
        'limitations': [
            'Selecting an industry sector provides reference emission profiles and occupational guidance—it does NOT alter measured ambient AQI.',
            'Facility-specific emission attribution requires stack continuous emission monitoring (CEMS) and local meteorological dispersion modeling.',
            'Workplace shift exposures (8-hr TWA) near industrial processes can differ substantially from outdoor ambient air quality.',
        ],
    }
