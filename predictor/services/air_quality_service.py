"""
Multi-provider environmental air quality integration:
1. Open-Meteo Air Quality API (CAMS Global model concentrations + forecast, keyless).
2. CPCB India CAAQMS Feed (official monitoring station AQI & sub-indices, keyless).
3. Optional WAQI & OpenWeather Air Pollution providers (only when env keys exist).

Explicitly distinguishes ground-station observations vs regional model estimates,
converts units consistently (CO ug/m3 -> mg/m3), and never fabricates missing data.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from predictor.services.aqi_calculator import (
    AQIResult,
    calculate_cpcb_aqi,
    calculate_cpcb_aqi_from_hourly_series,
    calculate_us_aqi,
    classify_cpcb_aqi,
    co_ug_m3_to_mg_m3,
    validate_concentration,
)
from predictor.services.cache_service import NegativeCacheError, get_cached_with_stale, make_cache_key
from predictor.services.geocoding_service import haversine_km
from predictor.services.http_client import ExternalServiceError, fetch_json

logger = logging.getLogger(__name__)

OPEN_METEO_AQ_URL = 'https://air-quality-api.open-meteo.com/v1/air-quality'
CPCB_CAAQMS_FEED_URL = 'https://airquality.cpcb.gov.in/caaqms/iit_rss_feed_with_coordinates'
WAQI_FEED_URL = 'https://api.waqi.info/feed/geo:{lat};{lon}/'
OPENWEATHER_AQ_URL = 'https://api.openweathermap.org/data/2.5/air_pollution'

IST_TZ = ZoneInfo('Asia/Kolkata')


def _parse_iso_dt(ts_str: str | None, tz_name: str = 'Asia/Kolkata') -> datetime | None:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(ts_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo(tz_name))
        return dt.astimezone(IST_TZ)
    except Exception:
        return None


def _safe_float(val: Any) -> float | None:
    if val is None or val in ('', 'NA', 'N/A', '-'):
        return None
    try:
        num = float(val)
        return validate_concentration(num)
    except (TypeError, ValueError):
        return None


def fetch_open_meteo_air_quality(
    latitude: float,
    longitude: float,
    *,
    timezone_name: str = 'Asia/Kolkata',
    past_days: int = 4,
    forecast_days: int = 3,
    deadline: float | None = None,
) -> dict[str, Any]:
    """
    Fetch regional model air quality concentrations and hourly forecasts from Open-Meteo.
    Converts CO from ug/m3 to mg/m3 for CPCB consistency.
    Computes 24h/8h rolling CPCB-scale AQI + US EPA AQI.
    """
    lat_r = round(float(latitude), 4)
    lon_r = round(float(longitude), 4)
    cache_key = make_cache_key('om_aq_v2', lat_r, lon_r, past_days, forecast_days)

    def _fetch() -> dict[str, Any]:
        payload = fetch_json(
            OPEN_METEO_AQ_URL,
            provider='Open-Meteo Air Quality',
            params={
                'latitude': lat_r,
                'longitude': lon_r,
                'current': (
                    'pm10,pm2_5,carbon_monoxide,nitrogen_dioxide,'
                    'sulphur_dioxide,ozone,ammonia,dust,us_aqi,european_aqi'
                ),
                'hourly': (
                    'pm10,pm2_5,carbon_monoxide,nitrogen_dioxide,'
                    'sulphur_dioxide,ozone,ammonia,dust,us_aqi,european_aqi'
                ),
                'past_days': past_days,
                'forecast_days': forecast_days,
                'timezone': timezone_name or 'Asia/Kolkata',
            },
            timeout=(2.5, 5.5),
            max_retries=1,
            deadline=deadline,
        )
        if not isinstance(payload, dict) or 'hourly' not in payload:
            raise ExternalServiceError('Open-Meteo Air Quality', 'Missing hourly data block.')

        tz = str(payload.get('timezone') or timezone_name or 'Asia/Kolkata')
        cur = payload.get('current') or {}
        hourly = payload.get('hourly') or {}
        times = hourly.get('time') or []

        pm25_arr = hourly.get('pm2_5') or []
        pm10_arr = hourly.get('pm10') or []
        co_arr = hourly.get('carbon_monoxide') or []
        no2_arr = hourly.get('nitrogen_dioxide') or []
        so2_arr = hourly.get('sulphur_dioxide') or []
        o3_arr = hourly.get('ozone') or []
        nh3_arr = hourly.get('ammonia') or []
        dust_arr = hourly.get('dust') or []
        us_arr = hourly.get('us_aqi') or []
        eu_arr = hourly.get('european_aqi') or []

        hourly_series: list[dict[str, Any]] = []
        for idx, t_str in enumerate(times):
            dt = _parse_iso_dt(t_str, tz)
            if dt is None:
                continue
            co_ug = _safe_float(co_arr[idx]) if idx < len(co_arr) else None
            co_mg = round(co_ug_m3_to_mg_m3(co_ug), 4) if co_ug is not None else None
            hourly_series.append(
                {
                    'timestamp': dt,
                    'time_iso': dt.isoformat(),
                    'PM2.5': _safe_float(pm25_arr[idx]) if idx < len(pm25_arr) else None,
                    'PM10': _safe_float(pm10_arr[idx]) if idx < len(pm10_arr) else None,
                    'CO': co_mg,
                    'NO2': _safe_float(no2_arr[idx]) if idx < len(no2_arr) else None,
                    'SO2': _safe_float(so2_arr[idx]) if idx < len(so2_arr) else None,
                    'O3': _safe_float(o3_arr[idx]) if idx < len(o3_arr) else None,
                    'NH3': _safe_float(nh3_arr[idx]) if idx < len(nh3_arr) else None,
                    'dust': _safe_float(dust_arr[idx]) if idx < len(dust_arr) else None,
                    'provider_us_aqi': _safe_float(us_arr[idx]) if idx < len(us_arr) else None,
                    'provider_eu_aqi': _safe_float(eu_arr[idx]) if idx < len(eu_arr) else None,
                }
            )

        cur_dt = _parse_iso_dt(cur.get('time'), tz) or timezone.now().astimezone(IST_TZ)
        cur_co_ug = _safe_float(cur.get('carbon_monoxide'))
        cur_pollutants = {
            'PM2.5': _safe_float(cur.get('pm2_5')),
            'PM10': _safe_float(cur.get('pm10')),
            'NO2': _safe_float(cur.get('nitrogen_dioxide')),
            'SO2': _safe_float(cur.get('sulphur_dioxide')),
            'CO': round(co_ug_m3_to_mg_m3(cur_co_ug), 4) if cur_co_ug is not None else None,
            'O3': _safe_float(cur.get('ozone')),
            'NH3': _safe_float(cur.get('ammonia')),
        }

        # Compute time-averaged CPCB-scale AQI from past 24h/8h regional concentrations
        past_records = [row for row in hourly_series if row['timestamp'] <= cur_dt]
        cpcb_24h: AQIResult = calculate_cpcb_aqi_from_hourly_series(
            past_records, reference_time=cur_dt
        )
        # Also provide instantaneous estimate if time-averaged window was incomplete
        if cpcb_24h.aqi is None:
            cpcb_24h = calculate_cpcb_aqi(cur_pollutants, is_time_averaged=False)

        us_calc: AQIResult = calculate_us_aqi(cur_pollutants)

        return {
            'provider_name': 'Open-Meteo Air Quality (CAMS Atmospheric Model)',
            'provider_code': 'open_meteo_aq',
            'data_kind': 'Regional Atmospheric Model Estimate',
            'is_station_observation': False,
            'observed_at': cur_dt.isoformat(),
            'pollutants': cur_pollutants,
            'units': {
                'PM2.5': 'µg/m³',
                'PM10': 'µg/m³',
                'NO2': 'µg/m³',
                'SO2': 'µg/m³',
                'CO': 'mg/m³',
                'O3': 'µg/m³',
                'NH3': 'µg/m³',
            },
            'cpcb_aqi_result': {
                'aqi': cpcb_24h.aqi,
                'category': cpcb_24h.category,
                'color': cpcb_24h.color,
                'badge_class': cpcb_24h.badge_class,
                'health_impact': cpcb_24h.health_impact,
                'dominant_pollutant': cpcb_24h.dominant_pollutant,
                'is_official_compliant': cpcb_24h.is_official_compliant,
                'calculation_mode': cpcb_24h.calculation_mode,
                'warnings': cpcb_24h.warnings,
                'sub_indices': {
                    k: {
                        'concentration': v.concentration,
                        'unit': v.unit,
                        'sub_index': v.sub_index,
                        'averaging_hours_used': v.averaging_hours_used,
                        'valid_sample_count': v.valid_sample_count,
                    }
                    for k, v in cpcb_24h.sub_indices.items()
                },
            },
            'us_aqi_result': {
                'aqi': cur.get('us_aqi') if cur.get('us_aqi') is not None else us_calc.aqi,
                'computed_us_aqi': us_calc.aqi,
                'category': us_calc.category,
                'color': us_calc.color,
                'dominant_pollutant': us_calc.dominant_pollutant,
                'provider_us_aqi': cur.get('us_aqi'),
                'provider_european_aqi': cur.get('european_aqi'),
            },
            'hourly': hourly_series,
        }

    data, is_stale, cached_at = get_cached_with_stale(
        cache_key, _fetch, swr_ttl=900, stale_ttl=43200
    )
    data = dict(data)
    data['is_stale'] = is_stale
    data['cached_at'] = cached_at.isoformat() if cached_at else None
    return data


def _parse_cpcb_feed(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse CPCB CAAQMS JSON feed into normalized station records."""
    stations: list[dict[str, Any]] = []
    for state_obj in payload.get('country', []):
        state_name = str(state_obj.get('stateId') or '').strip()
        for city_obj in state_obj.get('citiesInState', []):
            city_name = str(city_obj.get('cityId') or '').strip()
            for st in city_obj.get('stationsInCity', []):
                try:
                    lat = float(st.get('latitude'))
                    lon = float(st.get('longitude'))
                except (TypeError, ValueError):
                    continue
                aqi_val = _safe_float(st.get('airQualityIndexValue'))
                last_up_str = str(st.get('lastUpdate') or '').strip()
                obs_dt: datetime | None = None
                if last_up_str:
                    for fmt in ('%d-%m-%Y %H:%M:%S', '%Y-%m-%d %H:%M:%S'):
                        try:
                            obs_dt = datetime.strptime(last_up_str, fmt).replace(tzinfo=IST_TZ)
                            break
                        except ValueError:
                            continue
                sub_indices: dict[str, dict[str, Any]] = {}
                for p in st.get('pollutants', []):
                    pid = str(p.get('indexId') or '').strip()
                    if pid == 'OZONE':
                        pid = 'O3'
                    avg_si = _safe_float(p.get('avg'))
                    hr_si = _safe_float(p.get('Hourly_sub_index'))
                    if avg_si is not None or hr_si is not None:
                        sub_indices[pid] = {
                            'avg_sub_index': avg_si,
                            'hourly_sub_index': hr_si,
                            'min_sub_index': _safe_float(p.get('min')),
                            'max_sub_index': _safe_float(p.get('max')),
                        }
                stations.append(
                    {
                        'station_code': str(st.get('siteId') or '').strip(),
                        'station_name': str(st.get('stationName') or '').strip(),
                        'city': city_name,
                        'state': state_name,
                        'latitude': lat,
                        'longitude': lon,
                        'observed_at': obs_dt.isoformat() if obs_dt else None,
                        'observed_ts': obs_dt.timestamp() if obs_dt else None,
                        'official_aqi': aqi_val,
                        'predominant_parameter': str(st.get('predominantParameter') or '').strip(),
                        'sub_indices': sub_indices,
                    }
                )
    return stations


def fetch_nearest_cpcb_station(
    latitude: float,
    longitude: float,
    *,
    max_distance_km: float = 65.0,
    deadline: float | None = None,
) -> dict[str, Any] | None:
    """
    Find the nearest active CPCB CAAQMS monitoring station within `max_distance_km`.
    Note: CPCB feed exposes official 24-hr station AQI and pollutant sub-indices (not raw ug/m3).
    Uses fail-fast timeouts + negative cooldown caching so an unreachable upstream never
    stalls interactive page loads; returns None gracefully when unavailable or outside India.
    """
    cache_key = make_cache_key('cpcb_feed_v2', 'all_india')

    def _fetch_all() -> list[dict[str, Any]]:
        payload = fetch_json(
            CPCB_CAAQMS_FEED_URL,
            provider='CPCB CAAQMS Feed',
            timeout=(2.0, 3.0),
            max_retries=0,
            deadline=deadline,
        )
        if not isinstance(payload, dict) or 'country' not in payload:
            raise ExternalServiceError('CPCB CAAQMS Feed', 'Unexpected feed schema.')
        return _parse_cpcb_feed(payload)

    try:
        stations, is_stale, cached_at = get_cached_with_stale(
            cache_key,
            _fetch_all,
            fresh_ttl=900,
            stale_ttl=43200,
            swr_ttl=900,
            negative_ttl=300,
        )
    except NegativeCacheError:
        return None
    except Exception as exc:
        logger.warning('CPCB CAAQMS feed unavailable: %s', exc)
        return None

    candidates: list[tuple[float, dict[str, Any]]] = []
    for st in stations:
        dist = haversine_km(latitude, longitude, st['latitude'], st['longitude'])
        if dist <= max_distance_km and st.get('official_aqi') is not None:
            candidates.append((dist, st))

    if not candidates:
        return None

    candidates.sort(key=lambda item: item[0])
    dist_km, best = candidates[0]
    cat = classify_cpcb_aqi(best['official_aqi'])

    is_data_old = False
    if best.get('observed_ts'):
        age_hours = (timezone.now().timestamp() - best['observed_ts']) / 3600.0
        is_data_old = age_hours > 6.0

    return {
        'provider_name': 'CPCB CAAQMS (Official Indian Ground Station)',
        'provider_code': 'cpcb_caaqms',
        'data_kind': 'Ground Monitoring Station Observation (Sub-Indices)',
        'is_station_observation': True,
        'station_code': best['station_code'],
        'station_name': best['station_name'],
        'city': best['city'],
        'state': best['state'],
        'distance_km': round(dist_km, 2),
        'latitude': best['latitude'],
        'longitude': best['longitude'],
        'observed_at': best['observed_at'],
        'official_cpcb_aqi': best['official_aqi'],
        'category': cat['label'],
        'color': cat['color'],
        'badge_class': cat['badge_class'],
        'predominant_parameter': best['predominant_parameter'],
        'sub_indices': best['sub_indices'],
        'is_stale': is_stale or is_data_old,
        'cached_at': cached_at.isoformat() if cached_at else None,
        'nearby_station_count': len(candidates),
    }


def fetch_optional_waqi_station(latitude: float, longitude: float) -> dict[str, Any] | None:
    """Optional WAQI query; executes ONLY when WAQI_API_KEY env var is configured."""
    token = getattr(settings, 'WAQI_API_KEY', '').strip()
    if not token:
        return None
    cache_key = make_cache_key('waqi', round(latitude, 3), round(longitude, 3))
    try:
        def _fetch() -> dict[str, Any]:
            url = WAQI_FEED_URL.format(lat=round(latitude, 4), lon=round(longitude, 4))
            payload = fetch_json(url, provider='WAQI', params={'token': token}, max_retries=1)
            if not isinstance(payload, dict) or payload.get('status') != 'ok':
                raise ExternalServiceError('WAQI', 'Station lookup failed or non-ok status.')
            data = payload.get('data') or {}
            return {
                'provider_name': 'WAQI / AQICN Station Feed',
                'provider_code': 'waqi',
                'aqi': _safe_float(data.get('aqi')),
                'station_name': (data.get('city') or {}).get('name'),
                'observed_at': (data.get('time') or {}).get('iso'),
                'dominant_pollutant': data.get('dominentpol'),
            }

        res, is_stale, _ = get_cached_with_stale(cache_key, _fetch, fresh_ttl=900, stale_ttl=14400)
        res = dict(res)
        res['is_stale'] = is_stale
        return res
    except Exception as exc:
        logger.warning('Optional WAQI lookup failed: %s', exc)
        return None


def fetch_optional_openweather_pollution(latitude: float, longitude: float) -> dict[str, Any] | None:
    """Optional OpenWeather Air Pollution query over HTTPS; executes ONLY if key is configured."""
    api_key = getattr(settings, 'OPENWEATHER_API_KEY', '').strip()
    if not api_key:
        return None
    cache_key = make_cache_key('ow_aq', round(latitude, 3), round(longitude, 3))
    try:
        def _fetch() -> dict[str, Any]:
            payload = fetch_json(
                OPENWEATHER_AQ_URL,
                provider='OpenWeather Air Pollution',
                params={'lat': round(latitude, 4), 'lon': round(longitude, 4), 'appid': api_key},
                max_retries=1,
            )
            items = payload.get('list') if isinstance(payload, dict) else None
            if not items:
                raise ExternalServiceError('OpenWeather Air Pollution', 'Empty list in response.')
            entry = items[0]
            comp = entry.get('components') or {}
            co_ug = _safe_float(comp.get('co'))
            return {
                'provider_name': 'OpenWeather Air Pollution API',
                'provider_code': 'openweather',
                'ow_index_1_to_5': (entry.get('main') or {}).get('aqi'),
                'pollutants': {
                    'PM2.5': _safe_float(comp.get('pm2_5')),
                    'PM10': _safe_float(comp.get('pm10')),
                    'NO2': _safe_float(comp.get('no2')),
                    'SO2': _safe_float(comp.get('so2')),
                    'CO': round(co_ug_m3_to_mg_m3(co_ug), 4) if co_ug is not None else None,
                    'O3': _safe_float(comp.get('o3')),
                    'NH3': _safe_float(comp.get('nh3')),
                },
            }

        res, is_stale, _ = get_cached_with_stale(cache_key, _fetch, fresh_ttl=900, stale_ttl=14400)
        res = dict(res)
        res['is_stale'] = is_stale
        return res
    except Exception as exc:
        logger.warning('Optional OpenWeather lookup failed: %s', exc)
        return None


def get_comprehensive_location_air_quality(
    latitude: float,
    longitude: float,
    *,
    timezone_name: str = 'Asia/Kolkata',
    country_code: str = 'IN',
) -> dict[str, Any]:
    """
    Aggregate Open-Meteo regional air quality + CPCB nearest Indian station (if applicable)
    + optional keyed providers into a structured, transparently attributed payload.
    """
    errors: list[str] = []
    om_data: dict[str, Any] | None = None
    try:
        om_data = fetch_open_meteo_air_quality(latitude, longitude, timezone_name=timezone_name)
    except ExternalServiceError as exc:
        errors.append(str(exc))

    cpcb_station = None
    if (country_code or 'IN').upper() == 'IN':
        cpcb_station = fetch_nearest_cpcb_station(latitude, longitude)

    waqi_opt = fetch_optional_waqi_station(latitude, longitude)
    ow_opt = fetch_optional_openweather_pollution(latitude, longitude)

    # Check staleness if Open-Meteo observation is > 3 hours old
    is_stale = bool(om_data.get('is_stale')) if om_data else False
    if om_data and om_data.get('observed_at'):
        try:
            obs_dt = datetime.fromisoformat(om_data['observed_at'])
            if (timezone.now() - obs_dt) > timedelta(hours=3):
                is_stale = True
        except Exception:
            pass

    return {
        'open_meteo': om_data,
        'cpcb_station': cpcb_station,
        'waqi_optional': waqi_opt,
        'openweather_optional': ow_opt,
        'is_stale': is_stale,
        'errors': errors,
        'has_any_data': bool(om_data or cpcb_station or waqi_opt or ow_opt),
    }
