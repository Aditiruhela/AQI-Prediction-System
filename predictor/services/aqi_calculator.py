"""
Scientifically rigorous AQI calculation engine supporting:
1. Indian National AQI (CPCB / IIT Kanpur methodology) across 8 pollutants.
2. US EPA AQI (including May 2024 updated PM2.5 breakpoints).

Explicitly handles:
- Continuous piecewise linear interpolation without integer gaps.
- Negative, NaN, and Inf input rejection.
- Out-of-range concentrations (> upper breakpoint) without silent bogus 500s.
- CO and gas unit conversions (ug/m3 <-> mg/m3 <-> ppm / ppb).
- CPCB averaging-window completeness (16/24h, 6/8h) and >=3 pollutants rule (incl. PM2.5 or PM10).
- Clear distinction between official time-averaged CPCB AQI and instantaneous estimates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Mapping, Sequence

# ---------------------------------------------------------------------------
# CPCB NATIONAL AQI (NAQI) BREAKPOINTS
# Concentrations in ug/m3 for PM2.5, PM10, NO2, SO2, O3, NH3, Pb; mg/m3 for CO.
# Continuous segments (b_lo, b_hi, i_lo, i_hi) eliminate decimal gaps.
# ---------------------------------------------------------------------------
CPCB_BREAKPOINTS: dict[str, list[tuple[float, float, float, float]]] = {
    'PM2.5': [
        (0.0, 30.0, 0.0, 50.0),
        (30.0, 60.0, 50.0, 100.0),
        (60.0, 90.0, 100.0, 200.0),
        (90.0, 120.0, 200.0, 300.0),
        (120.0, 250.0, 300.0, 400.0),
        (250.0, 380.0, 400.0, 500.0),
    ],
    'PM10': [
        (0.0, 50.0, 0.0, 50.0),
        (50.0, 100.0, 50.0, 100.0),
        (100.0, 250.0, 100.0, 200.0),
        (250.0, 350.0, 200.0, 300.0),
        (350.0, 430.0, 300.0, 400.0),
        (430.0, 510.0, 400.0, 500.0),
    ],
    'NO2': [
        (0.0, 40.0, 0.0, 50.0),
        (40.0, 80.0, 50.0, 100.0),
        (80.0, 180.0, 100.0, 200.0),
        (180.0, 280.0, 200.0, 300.0),
        (280.0, 400.0, 300.0, 400.0),
        (400.0, 520.0, 400.0, 500.0),
    ],
    'O3': [
        (0.0, 50.0, 0.0, 50.0),
        (50.0, 100.0, 50.0, 100.0),
        (100.0, 168.0, 100.0, 200.0),
        (168.0, 208.0, 200.0, 300.0),
        (208.0, 748.0, 300.0, 400.0),
        (748.0, 1288.0, 400.0, 500.0),
    ],
    'CO': [
        (0.0, 1.0, 0.0, 50.0),
        (1.0, 2.0, 50.0, 100.0),
        (2.0, 10.0, 100.0, 200.0),
        (10.0, 17.0, 200.0, 300.0),
        (17.0, 34.0, 300.0, 400.0),
        (34.0, 51.0, 400.0, 500.0),
    ],
    'SO2': [
        (0.0, 40.0, 0.0, 50.0),
        (40.0, 80.0, 50.0, 100.0),
        (80.0, 380.0, 100.0, 200.0),
        (380.0, 800.0, 200.0, 300.0),
        (800.0, 1600.0, 300.0, 400.0),
        (1600.0, 2400.0, 400.0, 500.0),
    ],
    'NH3': [
        (0.0, 200.0, 0.0, 50.0),
        (200.0, 400.0, 50.0, 100.0),
        (400.0, 800.0, 100.0, 200.0),
        (800.0, 1200.0, 200.0, 300.0),
        (1200.0, 1800.0, 300.0, 400.0),
        (1800.0, 2400.0, 400.0, 500.0),
    ],
    'Pb': [
        (0.0, 0.5, 0.0, 50.0),
        (0.5, 1.0, 50.0, 100.0),
        (1.0, 2.0, 100.0, 200.0),
        (2.0, 3.0, 200.0, 300.0),
        (3.0, 3.5, 300.0, 400.0),
        (3.5, 4.0, 400.0, 500.0),
    ],
}

CPCB_AVERAGING_HOURS: dict[str, tuple[int, int]] = {
    # pollutant: (window_hours, min_valid_hours)
    'PM2.5': (24, 16),
    'PM10': (24, 16),
    'NO2': (24, 16),
    'SO2': (24, 16),
    'NH3': (24, 16),
    'Pb': (24, 16),
    'CO': (8, 6),
    'O3': (8, 6),
}

CPCB_UNITS: dict[str, str] = {
    'PM2.5': 'µg/m³',
    'PM10': 'µg/m³',
    'NO2': 'µg/m³',
    'SO2': 'µg/m³',
    'O3': 'µg/m³',
    'NH3': 'µg/m³',
    'Pb': 'µg/m³',
    'CO': 'mg/m³',
}

CPCB_CATEGORIES: list[dict[str, Any]] = [
    {
        'max_aqi': 50.0,
        'label': 'Good',
        'color': '#10b981',
        'badge_class': 'aqi-good',
        'impact': 'Minimal health impact.',
    },
    {
        'max_aqi': 100.0,
        'label': 'Satisfactory',
        'color': '#84cc16',
        'badge_class': 'aqi-satisfactory',
        'impact': 'May cause minor breathing discomfort to sensitive people.',
    },
    {
        'max_aqi': 200.0,
        'label': 'Moderately Polluted',
        'color': '#f59e0b',
        'badge_class': 'aqi-moderate',
        'impact': 'May cause breathing discomfort to people with lung disease, asthma, and heart disease.',
    },
    {
        'max_aqi': 300.0,
        'label': 'Poor',
        'color': '#f97316',
        'badge_class': 'aqi-poor',
        'impact': 'May cause breathing discomfort to most people on prolonged exposure, and heart discomfort.',
    },
    {
        'max_aqi': 400.0,
        'label': 'Very Poor',
        'color': '#ef4444',
        'badge_class': 'aqi-very-poor',
        'impact': 'May cause respiratory illness on prolonged exposure; pronounced effect on heart/lung patients.',
    },
    {
        'max_aqi': float('inf'),
        'label': 'Severe',
        'color': '#991b1b',
        'badge_class': 'aqi-severe',
        'impact': 'May affect healthy people and seriously impact those with existing respiratory or cardiac diseases.',
    },
]

# ---------------------------------------------------------------------------
# US EPA AQI BREAKPOINTS (Updated May 6, 2024 for PM2.5)
# Continuous segments built upon EPA breakpoints; concentrations truncated per 40 CFR 58 App G.
# ---------------------------------------------------------------------------
US_EPA_BREAKPOINTS: dict[str, list[tuple[float, float, float, float]]] = {
    # PM2.5 (ug/m3, 24h avg) — 2024 EPA rule (0-9.0 Good, 9.1-35.4 Moderate, etc.)
    'PM2.5': [
        (0.0, 9.0, 0.0, 50.0),
        (9.0, 35.4, 50.0, 100.0),
        (35.4, 55.4, 100.0, 150.0),
        (55.4, 125.4, 150.0, 200.0),
        (125.4, 225.4, 200.0, 300.0),
        (225.4, 325.4, 300.0, 400.0),
        (325.4, 500.4, 400.0, 500.0),
    ],
    # PM10 (ug/m3, 24h avg)
    'PM10': [
        (0.0, 54.0, 0.0, 50.0),
        (54.0, 154.0, 50.0, 100.0),
        (154.0, 254.0, 100.0, 150.0),
        (254.0, 354.0, 150.0, 200.0),
        (354.0, 424.0, 200.0, 300.0),
        (424.0, 504.0, 300.0, 400.0),
        (504.0, 604.0, 400.0, 500.0),
    ],
    # O3 (ppm, 8h avg)
    'O3_PPM': [
        (0.000, 0.054, 0.0, 50.0),
        (0.054, 0.070, 50.0, 100.0),
        (0.070, 0.085, 100.0, 150.0),
        (0.085, 0.105, 150.0, 200.0),
        (0.105, 0.200, 200.0, 300.0),
    ],
    # CO (ppm, 8h avg)
    'CO_PPM': [
        (0.0, 4.4, 0.0, 50.0),
        (4.4, 9.4, 50.0, 100.0),
        (9.4, 12.4, 100.0, 150.0),
        (12.4, 15.4, 150.0, 200.0),
        (15.4, 30.4, 200.0, 300.0),
        (30.4, 40.4, 300.0, 400.0),
        (40.4, 50.4, 400.0, 500.0),
    ],
    # NO2 (ppb, 1h avg)
    'NO2_PPB': [
        (0.0, 53.0, 0.0, 50.0),
        (53.0, 100.0, 50.0, 100.0),
        (100.0, 360.0, 100.0, 150.0),
        (360.0, 649.0, 150.0, 200.0),
        (649.0, 1249.0, 200.0, 300.0),
        (1249.0, 1649.0, 300.0, 400.0),
        (1649.0, 2049.0, 400.0, 500.0),
    ],
    # SO2 (ppb, 1h/24h avg)
    'SO2_PPB': [
        (0.0, 35.0, 0.0, 50.0),
        (35.0, 75.0, 50.0, 100.0),
        (75.0, 185.0, 100.0, 150.0),
        (185.0, 304.0, 150.0, 200.0),
        (304.0, 604.0, 200.0, 300.0),
        (604.0, 804.0, 300.0, 400.0),
        (804.0, 1004.0, 400.0, 500.0),
    ],
}

US_EPA_CATEGORIES: list[dict[str, Any]] = [
    {'max_aqi': 50.0, 'label': 'Good', 'color': '#10b981', 'badge_class': 'aqi-good'},
    {'max_aqi': 100.0, 'label': 'Moderate', 'color': '#eab308', 'badge_class': 'aqi-satisfactory'},
    {
        'max_aqi': 150.0,
        'label': 'Unhealthy for Sensitive Groups',
        'color': '#f97316',
        'badge_class': 'aqi-moderate',
    },
    {'max_aqi': 200.0, 'label': 'Unhealthy', 'color': '#ef4444', 'badge_class': 'aqi-poor'},
    {'max_aqi': 300.0, 'label': 'Very Unhealthy', 'color': '#a855f7', 'badge_class': 'aqi-very-poor'},
    {'max_aqi': float('inf'), 'label': 'Hazardous', 'color': '#7f1d1d', 'badge_class': 'aqi-severe'},
]


@dataclass
class SubIndexResult:
    pollutant: str
    concentration: float
    unit: str
    sub_index: float
    exceeds_upper_breakpoint: bool = False
    averaging_hours_used: int | None = None
    valid_sample_count: int | None = None


@dataclass
class AQIResult:
    aqi: float | None
    standard: str
    category: str
    color: str
    badge_class: str
    health_impact: str
    dominant_pollutant: str | None
    sub_indices: dict[str, SubIndexResult] = field(default_factory=dict)
    is_official_compliant: bool = False
    calculation_mode: str = 'unavailable'
    warnings: list[str] = field(default_factory=list)
    exceeds_published_range: bool = False


def validate_concentration(value: Any, name: str = 'concentration') -> float | None:
    """Validate pollutant input; returns float or None; raises ValueError on negative/NaN/Inf."""
    if value is None or value == '':
        return None
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'Invalid numeric value for {name}: {value!r}') from exc
    if math.isnan(num) or math.isinf(num):
        raise ValueError(f'{name} cannot be NaN or Infinity.')
    if num < 0:
        raise ValueError(f'{name} cannot be negative ({num}).')
    return num


def co_ug_m3_to_mg_m3(co_ug_m3: float) -> float:
    """Convert Carbon Monoxide from ug/m3 (Open-Meteo/OpenWeather) to mg/m3 (CPCB)."""
    val = validate_concentration(co_ug_m3, 'CO (ug/m3)')
    assert val is not None
    return val / 1000.0


def co_mg_m3_to_ppm(co_mg_m3: float) -> float:
    """Convert CO from mg/m3 to ppm at 25 C, 1 atm (MW = 28.01 -> 1.145 mg/m3 per ppm)."""
    val = validate_concentration(co_mg_m3, 'CO (mg/m3)')
    assert val is not None
    return val / 1.145


def o3_ug_m3_to_ppm(o3_ug_m3: float) -> float:
    """Convert O3 from ug/m3 to ppm at 25 C, 1 atm (MW = 48.0 -> 1963 ug/m3 per ppm)."""
    val = validate_concentration(o3_ug_m3, 'O3 (ug/m3)')
    assert val is not None
    return val / 1963.0


def no2_ug_m3_to_ppb(no2_ug_m3: float) -> float:
    """Convert NO2 from ug/m3 to ppb at 25 C, 1 atm (MW = 46.01 -> 1.882 ug/m3 per ppb)."""
    val = validate_concentration(no2_ug_m3, 'NO2 (ug/m3)')
    assert val is not None
    return val / 1.882


def so2_ug_m3_to_ppb(so2_ug_m3: float) -> float:
    """Convert SO2 from ug/m3 to ppb at 25 C, 1 atm (MW = 64.07 -> 2.620 ug/m3 per ppb)."""
    val = validate_concentration(so2_ug_m3, 'SO2 (ug/m3)')
    assert val is not None
    return val / 2.620


def interpolate_piecewise(
    concentration: float,
    breakpoints: Sequence[tuple[float, float, float, float]],
    *,
    pollutant_name: str = 'pollutant',
) -> tuple[float, bool]:
    """
    Linear piecewise interpolation:
      I = ((I_high - I_low) / (B_high - B_low)) * (C - B_low) + I_low
    Returns (sub_index, exceeds_upper_breakpoint).
    """
    val = validate_concentration(concentration, pollutant_name)
    if val is None:
        raise ValueError(f'{pollutant_name} value is required.')

    for b_lo, b_hi, i_lo, i_hi in breakpoints:
        if b_lo <= val <= b_hi:
            sub = ((i_hi - i_lo) / (b_hi - b_lo)) * (val - b_lo) + i_lo
            return round(sub, 2), False

    # Value exceeds the highest defined breakpoint (never fall back silently from gaps)
    _, max_b, _, max_i = breakpoints[-1]
    if val > max_b:
        return float(max_i), True

    raise ValueError(f'{pollutant_name} value {val} could not be matched to breakpoints.')


def classify_cpcb_aqi(aqi: float | None) -> dict[str, Any]:
    if aqi is None or math.isnan(aqi) or math.isinf(aqi) or aqi < 0:
        return {
            'label': 'Unavailable',
            'color': '#64748b',
            'badge_class': 'aqi-unavailable',
            'impact': 'Insufficient valid data to classify air quality.',
        }
    for tier in CPCB_CATEGORIES:
        if aqi <= tier['max_aqi']:
            return tier
    return CPCB_CATEGORIES[-1]


def classify_us_aqi(aqi: float | None) -> dict[str, Any]:
    if aqi is None or math.isnan(aqi) or math.isinf(aqi) or aqi < 0:
        return {
            'label': 'Unavailable',
            'color': '#64748b',
            'badge_class': 'aqi-unavailable',
            'impact': 'Insufficient valid data to classify air quality.',
        }
    for tier in US_EPA_CATEGORIES:
        if aqi <= tier['max_aqi']:
            return tier
    return US_EPA_CATEGORIES[-1]


def calculate_cpcb_aqi(
    pollutants: Mapping[str, float | None],
    *,
    is_time_averaged: bool = False,
    sample_counts: Mapping[str, int] | None = None,
) -> AQIResult:
    """
    Calculate Indian National AQI (CPCB) from pollutant concentrations.

    Expected keys in `pollutants` (missing/None omitted):
    - PM2.5, PM10, NO2, SO2, O3, NH3, Pb in ug/m3
    - CO in mg/m3 (callers receiving ug/m3 must convert via co_ug_m3_to_mg_m3)
    """
    warnings: list[str] = []
    sub_indices: dict[str, SubIndexResult] = {}
    exceeds_any = False

    for name, raw_val in pollutants.items():
        if name not in CPCB_BREAKPOINTS or raw_val is None or raw_val == '':
            continue
        val = validate_concentration(raw_val, name)
        if val is None:
            continue

        count = sample_counts.get(name) if sample_counts else None
        req_window, req_min = CPCB_AVERAGING_HOURS[name]
        if is_time_averaged and count is not None and count < req_min:
            warnings.append(
                f'{name} excluded from official AQI: only {count}/{req_window}h valid readings '
                f'(CPCB requires >= {req_min}h).'
            )
            continue

        sub, exceeds = interpolate_piecewise(
            val, CPCB_BREAKPOINTS[name], pollutant_name=name
        )
        if exceeds:
            exceeds_any = True
            warnings.append(f'{name} ({val} {CPCB_UNITS[name]}) exceeds upper CPCB scale (>500).')

        sub_indices[name] = SubIndexResult(
            pollutant=name,
            concentration=round(val, 3),
            unit=CPCB_UNITS[name],
            sub_index=sub,
            exceeds_upper_breakpoint=exceeds,
            averaging_hours_used=req_window if is_time_averaged else None,
            valid_sample_count=count,
        )

    if not sub_indices:
        return AQIResult(
            aqi=None,
            standard='CPCB_NAQI',
            category='Unavailable',
            color='#64748b',
            badge_class='aqi-unavailable',
            health_impact='No valid pollutant measurements provided.',
            dominant_pollutant=None,
            sub_indices={},
            is_official_compliant=False,
            calculation_mode='unavailable',
            warnings=warnings or ['No valid pollutant values provided.'],
        )

    has_pm = ('PM2.5' in sub_indices) or ('PM10' in sub_indices)
    meets_count = len(sub_indices) >= 3
    official_compliant = bool(is_time_averaged and has_pm and meets_count)

    if not is_time_averaged:
        warnings.append(
            'Calculated from instantaneous/single-point concentrations; official CPCB NAQI '
            'requires 24-hour (PM/NO2/SO2/NH3) and 8-hour (CO/O3) averages.'
        )
    if not meets_count:
        warnings.append(
            f'Only {len(sub_indices)} pollutant(s) available; CPCB NAQI requires at least 3 pollutants.'
        )
    if not has_pm:
        warnings.append(
            'Neither PM2.5 nor PM10 is available; CPCB NAQI requires at least one particulate metric.'
        )

    dominant_key = max(sub_indices, key=lambda k: sub_indices[k].sub_index)
    overall_aqi = round(sub_indices[dominant_key].sub_index, 1)
    cat = classify_cpcb_aqi(overall_aqi)

    mode = 'official_cpcb' if official_compliant else (
        'averaged_partial_estimate' if is_time_averaged else 'instantaneous_estimate'
    )

    return AQIResult(
        aqi=overall_aqi,
        standard='CPCB_NAQI',
        category=cat['label'],
        color=cat['color'],
        badge_class=cat['badge_class'],
        health_impact=cat['impact'],
        dominant_pollutant=dominant_key,
        sub_indices=sub_indices,
        is_official_compliant=official_compliant,
        calculation_mode=mode,
        warnings=warnings,
        exceeds_published_range=exceeds_any,
    )


def calculate_cpcb_aqi_from_hourly_series(
    hourly_records: Sequence[Mapping[str, Any]],
    *,
    reference_time: datetime | None = None,
    use_max_8h_in_24h: bool = False,
) -> AQIResult:
    """
    Compute CPCB National AQI strictly adhering to 24-hour (min 16h) and 8-hour (min 6h)
    averaging periods ending at `reference_time` (defaults to latest timestamp in series).
    When `use_max_8h_in_24h=True`, uses the maximum 8-hour running average over the 24-hour
    period for CO and O3 per daily CPCB NAQI reporting protocol.
    """
    if not hourly_records:
        return calculate_cpcb_aqi({}, is_time_averaged=True)

    parsed: list[tuple[datetime, Mapping[str, Any]]] = []
    for rec in hourly_records:
        ts = rec.get('timestamp')
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts.replace('Z', '+00:00'))
        if isinstance(ts, datetime):
            parsed.append((ts, rec))

    if not parsed:
        return calculate_cpcb_aqi({}, is_time_averaged=True)

    parsed.sort(key=lambda item: item[0])
    ref_ts = reference_time or parsed[-1][0]

    averaged: dict[str, float] = {}
    counts: dict[str, int] = {}

    for pollutant, (win_hours, min_hours) in CPCB_AVERAGING_HOURS.items():
        if pollutant == 'Pb':
            continue
        if use_max_8h_in_24h and win_hours == 8:
            best_avg: float | None = None
            best_cnt = 0
            for end_offset in range(17):  # sliding 8h windows inside the 24h day
                sub_end = ref_ts - timedelta(hours=end_offset)
                sub_start = sub_end - timedelta(hours=8)
                sub_vals: list[float] = []
                for ts, rec in parsed:
                    if sub_start < ts <= sub_end:
                        raw = rec.get(pollutant)
                        if raw is not None:
                            try:
                                v = validate_concentration(raw, pollutant)
                                if v is not None:
                                    sub_vals.append(v)
                            except ValueError:
                                continue
                if len(sub_vals) >= min_hours:
                    mean_v = sum(sub_vals) / len(sub_vals)
                    if best_avg is None or mean_v > best_avg:
                        best_avg = mean_v
                        best_cnt = len(sub_vals)
            counts[pollutant] = best_cnt
            if best_avg is not None:
                averaged[pollutant] = best_avg
            continue

        cutoff = ref_ts - timedelta(hours=win_hours)
        vals: list[float] = []
        for ts, rec in parsed:
            if cutoff < ts <= ref_ts:
                raw = rec.get(pollutant)
                if raw is not None:
                    try:
                        v = validate_concentration(raw, pollutant)
                        if v is not None:
                            vals.append(v)
                    except ValueError:
                        continue
        counts[pollutant] = len(vals)
        if len(vals) >= min_hours:
            averaged[pollutant] = sum(vals) / len(vals)

    return calculate_cpcb_aqi(averaged, is_time_averaged=True, sample_counts=counts)


def calculate_us_aqi(pollutants: Mapping[str, float | None]) -> AQIResult:
    """
    Calculate US EPA AQI (separate implementation from CPCB).
    Expects PM2.5, PM10, NO2, SO2, O3 in ug/m3 and CO in mg/m3.
    """
    warnings: list[str] = []
    sub_indices: dict[str, SubIndexResult] = {}
    exceeds_any = False

    if pollutants.get('PM2.5') is not None:
        v = validate_concentration(pollutants['PM2.5'], 'PM2.5')
        if v is not None:
            v_trunc = math.floor(v * 10.0) / 10.0
            sub, exc = interpolate_piecewise(v_trunc, US_EPA_BREAKPOINTS['PM2.5'], pollutant_name='PM2.5')
            exceeds_any = exceeds_any or exc
            sub_indices['PM2.5'] = SubIndexResult('PM2.5', v_trunc, 'µg/m³', sub, exc)

    if pollutants.get('PM10') is not None:
        v = validate_concentration(pollutants['PM10'], 'PM10')
        if v is not None:
            v_trunc = float(math.floor(v))
            sub, exc = interpolate_piecewise(v_trunc, US_EPA_BREAKPOINTS['PM10'], pollutant_name='PM10')
            exceeds_any = exceeds_any or exc
            sub_indices['PM10'] = SubIndexResult('PM10', v_trunc, 'µg/m³', sub, exc)

    if pollutants.get('O3') is not None:
        v = validate_concentration(pollutants['O3'], 'O3')
        if v is not None:
            ppm = math.floor(o3_ug_m3_to_ppm(v) * 1000.0) / 1000.0
            if ppm > 0.200:
                sub, exc = 300.0, True
                warnings.append('8-hr O3 exceeds 0.200 ppm; 1-hr O3 required above 200 US AQI.')
            else:
                sub, exc = interpolate_piecewise(ppm, US_EPA_BREAKPOINTS['O3_PPM'], pollutant_name='O3')
            exceeds_any = exceeds_any or exc
            sub_indices['O3'] = SubIndexResult('O3', round(v, 2), 'µg/m³', sub, exc)

    if pollutants.get('CO') is not None:
        v = validate_concentration(pollutants['CO'], 'CO')
        if v is not None:
            ppm = math.floor(co_mg_m3_to_ppm(v) * 10.0) / 10.0
            sub, exc = interpolate_piecewise(ppm, US_EPA_BREAKPOINTS['CO_PPM'], pollutant_name='CO')
            exceeds_any = exceeds_any or exc
            sub_indices['CO'] = SubIndexResult('CO', round(v, 3), 'mg/m³', sub, exc)

    if pollutants.get('NO2') is not None:
        v = validate_concentration(pollutants['NO2'], 'NO2')
        if v is not None:
            ppb = float(math.floor(no2_ug_m3_to_ppb(v)))
            sub, exc = interpolate_piecewise(ppb, US_EPA_BREAKPOINTS['NO2_PPB'], pollutant_name='NO2')
            exceeds_any = exceeds_any or exc
            sub_indices['NO2'] = SubIndexResult('NO2', round(v, 2), 'µg/m³', sub, exc)

    if pollutants.get('SO2') is not None:
        v = validate_concentration(pollutants['SO2'], 'SO2')
        if v is not None:
            ppb = float(math.floor(so2_ug_m3_to_ppb(v)))
            sub, exc = interpolate_piecewise(ppb, US_EPA_BREAKPOINTS['SO2_PPB'], pollutant_name='SO2')
            exceeds_any = exceeds_any or exc
            sub_indices['SO2'] = SubIndexResult('SO2', round(v, 2), 'µg/m³', sub, exc)

    if not sub_indices:
        return AQIResult(
            aqi=None,
            standard='US_EPA_AQI',
            category='Unavailable',
            color='#64748b',
            badge_class='aqi-unavailable',
            health_impact='No valid pollutant measurements provided.',
            dominant_pollutant=None,
            calculation_mode='unavailable',
            warnings=['No valid pollutant measurements provided.'],
        )

    dominant_key = max(sub_indices, key=lambda k: sub_indices[k].sub_index)
    overall = round(sub_indices[dominant_key].sub_index, 1)
    cat = classify_us_aqi(overall)

    return AQIResult(
        aqi=overall,
        standard='US_EPA_AQI',
        category=cat['label'],
        color=cat['color'],
        badge_class=cat['badge_class'],
        health_impact='Calculated using US EPA AQI breakpoints (May 2024 PM2.5 update).',
        dominant_pollutant=dominant_key,
        sub_indices=sub_indices,
        is_official_compliant=True,
        calculation_mode='us_epa_formula',
        warnings=warnings,
        exceeds_published_range=exceeds_any,
    )
