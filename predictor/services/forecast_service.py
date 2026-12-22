"""
Environmental bundle & forecast orchestrator combining:
1. Bounded concurrent fetching (Open-Meteo AQ, Open-Meteo Weather, optional CPCB CAAQMS)
   with non-blocking ThreadPoolExecutor shutdown and optional-provider deadline caps.
2. Cached external provider hourly forecast (next 24h trend, peak period, lower exposure period).
3. Cached local trained ML multi-horizon forecast (+1h..+48h with empirical uncertainty intervals).
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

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
from predictor.services.cache_service import make_cache_key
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
    horizon_end = now_dt + timedelta(hours=hours_ahead)

    points: list[dict[str, Any]] = []
    # Since aq_hourly is sorted chronologically, slide window of at most 30 prior rows
    # (covering >24h inclusive) rather than scanning all 168 items for every forecast hour.
    for idx, row in enumerate(aq_hourly):
        ts = row['timestamp']
        if ts <= now_dt:
            continue
        if ts > horizon_end:
            break

        window_slice = aq_hourly[max(0, idx - 30) : idx + 1]
        res = calculate_cpcb_aqi_from_hourly_series(window_slice, reference_time=ts)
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


def _get_cached_external_forecast(
    geo: GeocodedLocation,
    om_aq: dict[str, Any],
    wx_data: dict[str, Any] | None,
    now_dt: datetime,
) -> dict[str, Any]:
    lat_r = round(float(geo.latitude), 4)
    lon_r = round(float(geo.longitude), 4)
    aq_obs = om_aq.get('observed_at') or ''
    wx_obs = (wx_data or {}).get('observed_at') or ''
    hour_slot = now_dt.strftime('%Y-%m-%dT%H')
    key = make_cache_key('ext_fc_v2', lat_r, lon_r, aq_obs, wx_obs, hour_slot)
    cached = cache.get(key)
    if cached is not None:
        return cached

    aq_hourly = om_aq.get('hourly') or []
    wx_hourly = (wx_data or {}).get('hourly') or []
    built = _build_external_forecast_series(aq_hourly, wx_hourly, now_dt, hours_ahead=24)
    ttl = getattr(settings, 'CACHE_TIMEOUT', 900)
    cache.set(key, built, timeout=min(ttl, 900))
    return built


def _get_cached_local_ml_forecast(
    geo: GeocodedLocation,
    om_aq: dict[str, Any],
    wx_data: dict[str, Any],
    now_dt: datetime,
) -> dict[str, Any]:
    from predictor.ml.inference.predictor import get_forecaster

    forecaster = get_forecaster()
    version_tag = (forecaster.get_metadata() or {}).get('version_tag') or 'untrained'
    lat_r = round(float(geo.latitude), 4)
    lon_r = round(float(geo.longitude), 4)
    aq_obs = om_aq.get('observed_at') or ''
    wx_obs = wx_data.get('observed_at') or ''
    hour_slot = now_dt.strftime('%Y-%m-%dT%H')

    key = make_cache_key('ml_fc_v2', geo.name.lower(), lat_r, lon_r, aq_obs, wx_obs, hour_slot, version_tag)
    cached = cache.get(key)
    if cached is not None:
        return cached

    result = forecaster.predict_from_hourly_history(
        city_name=geo.name,
        state=geo.state,
        latitude=geo.latitude,
        longitude=geo.longitude,
        aq_hourly=om_aq.get('hourly') or [],
        wx_hourly=wx_data.get('hourly') or [],
        issue_time=now_dt,
    )
    ttl = getattr(settings, 'CACHE_TIMEOUT', 900)
    cache.set(key, result, timeout=min(ttl, 900))
    return result


def get_location_environmental_bundle(
    geo: GeocodedLocation,
    *,
    include_weather: bool = True,
    include_cpcb: bool = True,
    include_optional_providers: bool = True,
    include_external_forecast: bool = True,
    include_local_ml: bool = True,
    past_days: int = 4,
    forecast_days: int = 3,
    deadline_seconds: float = 6.5,
) -> dict[str, Any]:
    """
    Fetch only the environmental inputs, forecasts, and ML predictions requested by the caller.

    Executes primary and optional provider fetches concurrently with an explicit total deadline
    and shuts down the executor non-blockingly (`wait=False`) so a slow optional provider never
    stalls the web response.
    """
    errors: list[str] = []
    om_aq: dict[str, Any] | None = None
    wx_data: dict[str, Any] | None = None
    cpcb_station: dict[str, Any] | None = None
    waqi_opt: dict[str, Any] | None = None
    ow_opt: dict[str, Any] | None = None

    need_weather = include_weather or include_local_ml
    start_mono = time.monotonic()
    overall_deadline = start_mono + max(1.0, float(deadline_seconds))

    pool = ThreadPoolExecutor(max_workers=4)
    critical_futs: dict[str, Future[Any]] = {}
    optional_futs: dict[str, Future[Any]] = {}
    try:
        tz_arg = geo.timezone_name or 'Asia/Kolkata'
        critical_futs['om_aq'] = pool.submit(
            fetch_open_meteo_air_quality,
            geo.latitude,
            geo.longitude,
            timezone_name=tz_arg,
            past_days=past_days,
            forecast_days=forecast_days,
            deadline=overall_deadline,
        )
        if need_weather:
            critical_futs['wx'] = pool.submit(
                fetch_weather_data,
                geo.latitude,
                geo.longitude,
                timezone_name=tz_arg,
                past_days=past_days,
                forecast_days=forecast_days,
                deadline=overall_deadline,
            )

        opt_deadline = start_mono + min(3.2, float(deadline_seconds))
        if include_cpcb and (geo.country_code or 'IN').upper() == 'IN':
            optional_futs['cpcb'] = pool.submit(
                fetch_nearest_cpcb_station,
                geo.latitude,
                geo.longitude,
                deadline=opt_deadline,
            )

        if include_optional_providers and getattr(settings, 'WAQI_API_KEY', '').strip():
            optional_futs['waqi'] = pool.submit(fetch_optional_waqi_station, geo.latitude, geo.longitude)
        if include_optional_providers and getattr(settings, 'OPENWEATHER_API_KEY', '').strip():
            optional_futs['ow'] = pool.submit(fetch_optional_openweather_pollution, geo.latitude, geo.longitude)

        # Wait strictly within overall deadline for critical primary providers
        rem_crit = max(0.1, overall_deadline - time.monotonic())
        wait(critical_futs.values(), timeout=rem_crit)

        # Give any still-pending optional futures a tight cap so CPCB can never stall the response
        pending_opt = [f for f in optional_futs.values() if not f.done()]
        if pending_opt:
            opt_grace = min(1.5, max(0.0, opt_deadline - time.monotonic()))
            if opt_grace > 0.05:
                wait(pending_opt, timeout=opt_grace)

        # Collect critical results safely
        fut_aq = critical_futs['om_aq']
        if fut_aq.done():
            try:
                om_aq = fut_aq.result()
            except ExternalServiceError as exc:
                errors.append(str(exc))
            except Exception as exc:
                logger.exception('Unexpected AQ error for %s: %s', geo.name, exc)
                errors.append('Open-Meteo Air Quality temporarily unavailable.')
        else:
            errors.append('Open-Meteo Air Quality timed out within request budget.')

        if 'wx' in critical_futs:
            fut_wx = critical_futs['wx']
            if fut_wx.done():
                try:
                    wx_data = fut_wx.result()
                except ExternalServiceError as exc:
                    errors.append(str(exc))
                except Exception as exc:
                    logger.exception('Unexpected Weather error for %s: %s', geo.name, exc)
                    errors.append('Open-Meteo Weather temporarily unavailable.')
            else:
                errors.append('Open-Meteo Weather timed out within request budget.')

        # Collect optional results ONLY if completed cleanly before deadline
        if 'cpcb' in optional_futs and optional_futs['cpcb'].done():
            try:
                cpcb_station = optional_futs['cpcb'].result()
            except Exception as exc:
                logger.warning('CPCB station lookup failed: %s', exc)

        if 'waqi' in optional_futs and optional_futs['waqi'].done():
            try:
                waqi_opt = optional_futs['waqi'].result()
            except Exception:
                waqi_opt = None

        if 'ow' in optional_futs and optional_futs['ow'].done():
            try:
                ow_opt = optional_futs['ow'].result()
            except Exception:
                ow_opt = None
    finally:
        # Cancel unstarted futures & return immediately without waiting on hung optional threads
        pool.shutdown(wait=False, cancel_futures=True)

    now_dt = timezone.now().astimezone(IST_TZ)
    recent_history: list[dict[str, Any]] = []
    ext_forecast: dict[str, Any] = {
        'provider_name': 'Open-Meteo CAMS',
        'points': [],
        'peak_period': None,
        'lower_exposure_period': None,
    }
    local_ml: dict[str, Any] = {
        'available': False,
        'reason': 'Not requested for this view.' if not include_local_ml else 'No hourly series available.',
        'forecasts': [],
    }

    if om_aq and om_aq.get('hourly'):
        aq_hourly = om_aq['hourly']
        if include_external_forecast:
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
            ext_forecast = _get_cached_external_forecast(geo, om_aq, wx_data, now_dt)

        if include_local_ml:
            if wx_data and wx_data.get('hourly'):
                local_ml = _get_cached_local_ml_forecast(geo, om_aq, wx_data, now_dt)
            else:
                local_ml = {
                    'available': False,
                    'reason': 'Weather hourly series unavailable for local ML inference.',
                    'forecasts': [],
                }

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
