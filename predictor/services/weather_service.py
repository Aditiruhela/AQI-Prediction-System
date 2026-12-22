"""Open-Meteo Weather API integration with schema validation and caching."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from predictor.services.cache_service import get_cached_with_stale, make_cache_key
from predictor.services.http_client import ExternalServiceError, fetch_json

OPEN_METEO_WEATHER_URL = 'https://api.open-meteo.com/v1/forecast'
IST_TZ = ZoneInfo('Asia/Kolkata')


def _parse_local_iso(ts_str: str | None, tz_name: str = 'Asia/Kolkata') -> datetime | None:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(ts_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo(tz_name))
        return dt.astimezone(IST_TZ)
    except Exception:
        return None


def fetch_weather_data(
    latitude: float,
    longitude: float,
    *,
    timezone_name: str = 'Asia/Kolkata',
    past_days: int = 4,
    forecast_days: int = 3,
    deadline: float | None = None,
) -> dict[str, Any]:
    """
    Fetch current + hourly weather from Open-Meteo Weather Forecast API.
    Returns standardized dict with current conditions, hourly rows, units, and staleness flags.
    """
    lat_r = round(float(latitude), 4)
    lon_r = round(float(longitude), 4)
    cache_key = make_cache_key('wx_v2', lat_r, lon_r, past_days, forecast_days)

    def _fetch() -> dict[str, Any]:
        payload = fetch_json(
            OPEN_METEO_WEATHER_URL,
            provider='Open-Meteo Weather',
            params={
                'latitude': lat_r,
                'longitude': lon_r,
                'current': (
                    'temperature_2m,relative_humidity_2m,wind_speed_10m,'
                    'wind_direction_10m,surface_pressure,precipitation'
                ),
                'hourly': (
                    'temperature_2m,relative_humidity_2m,wind_speed_10m,'
                    'wind_direction_10m,surface_pressure,precipitation,visibility'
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
            raise ExternalServiceError('Open-Meteo Weather', 'Missing hourly block in response.')

        tz = str(payload.get('timezone') or timezone_name or 'Asia/Kolkata')
        cur = payload.get('current') or {}
        hourly = payload.get('hourly') or {}
        times = hourly.get('time') or []

        hourly_series: list[dict[str, Any]] = []
        temps = hourly.get('temperature_2m') or []
        hums = hourly.get('relative_humidity_2m') or []
        winds = hourly.get('wind_speed_10m') or []
        wdirs = hourly.get('wind_direction_10m') or []
        press = hourly.get('surface_pressure') or []
        precs = hourly.get('precipitation') or []
        vis = hourly.get('visibility') or []

        for i, t_str in enumerate(times):
            dt = _parse_local_iso(t_str, tz)
            if dt is None:
                continue
            hourly_series.append(
                {
                    'timestamp': dt,
                    'time_iso': dt.isoformat(),
                    'temperature_c': temps[i] if i < len(temps) else None,
                    'humidity_pct': hums[i] if i < len(hums) else None,
                    'wind_speed_kmh': winds[i] if i < len(winds) else None,
                    'wind_direction_deg': wdirs[i] if i < len(wdirs) else None,
                    'pressure_hpa': press[i] if i < len(press) else None,
                    'precipitation_mm': precs[i] if i < len(precs) else None,
                    'visibility_m': vis[i] if i < len(vis) else None,
                }
            )

        cur_dt = _parse_local_iso(cur.get('time'), tz)
        # Pick visibility from closest hourly slot if available
        cur_vis = None
        if cur_dt and hourly_series:
            nearest = min(hourly_series, key=lambda r: abs((r['timestamp'] - cur_dt).total_seconds()))
            cur_vis = nearest.get('visibility_m')

        return {
            'source': 'Open-Meteo Weather Forecast API (NWP Model)',
            'source_code': 'open_meteo_wx',
            'observed_at': cur_dt.isoformat() if cur_dt else None,
            'current': {
                'temperature_c': cur.get('temperature_2m'),
                'humidity_pct': cur.get('relative_humidity_2m'),
                'wind_speed_kmh': cur.get('wind_speed_10m'),
                'wind_direction_deg': cur.get('wind_direction_10m'),
                'pressure_hpa': cur.get('surface_pressure'),
                'precipitation_mm': cur.get('precipitation'),
                'visibility_m': cur_vis,
            },
            'units': {
                'temperature_c': '°C',
                'humidity_pct': '%',
                'wind_speed_kmh': 'km/h',
                'wind_direction_deg': '°',
                'pressure_hpa': 'hPa',
                'precipitation_mm': 'mm',
                'visibility_m': 'm',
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
