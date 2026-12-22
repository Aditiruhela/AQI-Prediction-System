"""
Environmental bundle & forecast orchestrator combining:
1. Controlled parallel fetching (Open-Meteo AQ, Open-Meteo Weather, CPCB CAAQMS).
2. External provider hourly forecast (next 24-48h trend, peak period, lower exposure period).
3. Local trained ML multi-horizon forecast (+1h..+48h with empirical uncertainty intervals).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.utils import timezone

from predictor.ml.inference.predictor import get_forecaster
from predictor.services.air_quality_service import (
    fetch_nearest_cpcb_station,
    fetch_open_meteo_air_quality,
    fetch_optional_openweather_pollution,
    fetch_optional_waqi_station,
)
from predictor.services.aqi_calculator import (
    calculate_cpcb_aqi,
    calculate_cpcb_aqi_from_hourly_series,
    classify_cpcb_aqi,
)
from predictor.services.geocoding_service import GeocodedLocation
from predictor.services.http_client import ExternalServiceError
from predictor.services.weather_service import fetch_weather_data

logger = logging.getLogger(__name__)
IST_TZ = ZoneInfo('Asia/Kolkata')


def _build_external_forecast_series(
    aq_hourly: list[dict[str, Any]],
    wx_hourly: list[dict[str, Any]],
    now_dt: datetime,
    hours_ahead: int = 24,
) -> dict[str, Any]:
    """
    Build hourly external forecast curve from Open-Meteo CAMS + NWP weather,
    computing rolling CPCB-scale AQI at each forecast hour and finding peak/best exposure windows.
    """
    wx_by_time = {row['time_iso']: row for row in wx_hourly}
    future_rows = [
        row for row in aq_hourly
        if row['timestamp'] > now_dt and row['timestamp'] <= now_dt + timedelta(hours=hours_ahead)
    ]

    points: list[dict[str, Any]] = []
    for row in future_rows:
        ts = row['timestamp']
        # Rolling CPCB AQI computed up to future hour `ts` using preceding 24h/8h hourly series
        res = calculate_cpcb_aqi_from_hourly_series(
            [r for r in aq_hourly if r['timestamp'] <= ts],
            reference_time=ts,
        )
        if res.aqi is None:
            res = calculate_cpcb_aqi(
                {k: row.get(k) for k in ('PM2.5', 'PM10', 'NO2', 'SO2', 'CO', 'O3')},
                is_time_averaged=False,
            )
        wx_match = wx_by_time.get(row['time_iso'], {})
        cat = classify_cpcb_aqi(res.aqi)
        points.append({
            'time_iso': row['time_iso'],
            'label': ts.strftime('%d %b %H:%M'),
            'short_hour': ts.strftime('%H:%M'),
            'cpcb_aqi': res.aqi,
            'category': cat['label'],
            'color': cat['color'],
            'us_aqi': row.get('provider_us_aqi'),
            'pm25': row.get('PM2.5'),
            'pm10': row.get('PM10'),
            'no2': row.get('NO2'),
            'o3': row.get('O3'),
            'temperature_c': wx_match.get('temperature_c'),
            'wind_speed_kmh': wx_match.get('wind_speed_kmh'),
            'humidity_pct': wx_match.get('humidity_pct'),
        })

    valid_pts = [p for p in points if p['cpcb_aqi'] is not None]
    peak_point = max(valid_pts, key=lambda p: p['cpcb_aqi']) if valid_pts else None
    best_point = min(valid_pts, key=lambda p: p['cpcb_aqi']) if valid_pts else None

    return {
        'provider_name': 'Open-Meteo Air Quality Forecast (CAMS Global Atmospheric Model)',
        'points': points,
        'peak_period': peak_point,
        'lower_exposure_period': best_point,
    }


def get_location_environmental_bundle(geo: GeocodedLocation) -> dict[str, Any]:
    """
    Fetch live air quality, weather, CPCB station observations, 24h recent trend,
    external CAMS forecast, and local ML multi-horizon forecasts for a GeocodedLocation.
    """
    errors: list[str] = []
    om_aq: dict[str, Any] | None = None
    wx_data: dict[str, Any] | None = None
    cpcb_station: dict[str, Any] | None = None

    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_aq = pool.submit(
            fetch_open_meteo_air_quality,
            geo.latitude,
            geo.longitude,
            timezone_name=geo.timezone_name or 'Asia/Kolkata',
            past_days=4,
            forecast_days=3,
        )
        fut_wx = pool.submit(
            fetch_weather_data,
            geo.latitude,
            geo.longitude,
            timezone_name=geo.timezone_name or 'Asia/Kolkata',
            past_days=4,
            forecast_days=3,
        )
        fut_cpcb = (
            pool.submit(fetch_nearest_cpcb_station, geo.latitude, geo.longitude)
            if (geo.country_code or 'IN').upper() == 'IN'
            else None
        )

        try:
            om_aq = fut_aq.result()
        except ExternalServiceError as exc:
            errors.append(str(exc))
        except Exception as exc:
            logger.exception('Unexpected AQ error for %s: %s', geo.name, exc)
            errors.append('Open-Meteo Air Quality temporarily unavailable.')

        try:
            wx_data = fut_wx.result()
        except ExternalServiceError as exc:
            errors.append(str(exc))
        except Exception as exc:
            logger.exception('Unexpected Weather error for %s: %s', geo.name, exc)
            errors.append('Open-Meteo Weather temporarily unavailable.')

        if fut_cpcb is not None:
            try:
                cpcb_station = fut_cpcb.result()
            except Exception as exc:
                logger.warning('CPCB station lookup failed: %s', exc)

    waqi_opt = fetch_optional_waqi_station(geo.latitude, geo.longitude)
    ow_opt = fetch_optional_openweather_pollution(geo.latitude, geo.longitude)

    now_dt = timezone.now().astimezone(IST_TZ)
    recent_history: list[dict[str, Any]] = []
    ext_forecast: dict[str, Any] = {'provider_name': 'Open-Meteo CAMS', 'points': [], 'peak_period': None, 'lower_exposure_period': None}
    local_ml: dict[str, Any] = {'available': False, 'reason': 'No hourly series available.', 'forecasts': []}

    if om_aq and om_aq.get('hourly'):
        aq_hourly = om_aq['hourly']
        # Last 24h observed trend
        past_pts = [r for r in aq_hourly if r['timestamp'] <= now_dt][-24:]
        for r in past_pts:
            recent_history.append({
                'label': r['timestamp'].strftime('%d %b %H:%M'),
                'short_hour': r['timestamp'].strftime('%H:%M'),
                'pm25': r.get('PM2.5'),
                'pm10': r.get('PM10'),
                'no2': r.get('NO2'),
                'o3': r.get('O3'),
            })

        wx_hourly = wx_data.get('hourly', []) if wx_data else []
        ext_forecast = _build_external_forecast_series(aq_hourly, wx_hourly, now_dt, hours_ahead=24)

        if wx_hourly:
            forecaster = get_forecaster()
            local_ml = forecaster.predict_from_hourly_history(
                city_name=geo.name,
                state=geo.state,
                latitude=geo.latitude,
                longitude=geo.longitude,
                aq_hourly=aq_hourly,
                wx_hourly=wx_hourly,
                issue_time=now_dt,
            )

    # Check data staleness (>3 hours old or stale cache fallback)
    is_stale = bool((om_aq and om_aq.get('is_stale')) or (wx_data and wx_data.get('is_stale')))
    if om_aq and om_aq.get('observed_at'):
        try:
            obs_dt = datetime.fromisoformat(om_aq['observed_at'])
            if (now_dt - obs_dt) > timedelta(hours=3):
                is_stale = True
        except Exception:
            pass

    return {
        'location': geo.to_dict(),
        'air_quality': {
            'open_meteo': om_aq,
            'cpcb_station': cpcb_station,
            'waqi_optional': waqi_opt,
            'openweather_optional': ow_opt,
        },
        'weather': wx_data,
        'recent_history': recent_history,
        'external_forecast': ext_forecast,
        'local_ml_forecast': local_ml,
        'is_stale': is_stale,
        'errors': errors,
        'has_data': bool(om_aq or cpcb_station or wx_data),
        'retrieved_at': now_dt.isoformat(),
    }
