"""
Chunked historical air quality + weather ingestion from Open-Meteo (CAMS + ERA5)
with strict schema validation, CPCB unit standardization, and rolling target calculation.
"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from django.conf import settings

from predictor.services.aqi_calculator import CPCB_BREAKPOINTS
from predictor.services.geocoding_service import FEATURED_INDIAN_CITIES
from predictor.services.http_client import fetch_json

logger = logging.getLogger(__name__)

OPEN_METEO_AQ_URL = 'https://air-quality-api.open-meteo.com/v1/air-quality'
OPEN_METEO_ARCHIVE_WX_URL = 'https://archive-api.open-meteo.com/v1/archive'
IST_TZ = ZoneInfo('Asia/Kolkata')

DEFAULT_INGEST_CITIES = [
    c for c in FEATURED_INDIAN_CITIES if c['name'] in {'Delhi', 'Mathura', 'Mumbai', 'Lucknow', 'Kanpur', 'Jaipur'}
]


def _compute_series_subindex(series: pd.Series, pollutant: str) -> pd.Series:
    """Vectorized continuous CPCB sub-index calculation for a pandas Series."""
    bps = CPCB_BREAKPOINTS[pollutant]
    vals = series.to_numpy(dtype='float64', copy=False)
    out = np.full(len(vals), np.nan, dtype='float32')
    valid_mask = np.isfinite(vals) & (vals >= 0)
    for b_lo, b_hi, i_lo, i_hi in bps:
        mask = valid_mask & (vals >= b_lo) & (vals <= b_hi)
        out[mask] = (((i_hi - i_lo) / (b_hi - b_lo)) * (vals[mask] - b_lo) + i_lo).astype('float32')
    max_b, max_i = bps[-1][1], bps[-1][3]
    over = valid_mask & (vals > max_b)
    out[over] = np.float32(max_i)
    return pd.Series(out, index=series.index)


def compute_rolling_cpcb_aqi(df_city: pd.DataFrame) -> pd.DataFrame:
    """
    Compute hourly CPCB-scale AQI for a single city sorted chronologically on a regular hourly grid.
    Applies CPCB averaging windows (24h min 16h for PM2.5/PM10/NO2/SO2; 8h min 6h for CO/O3)
    and >=3 pollutants rule including PM2.5 or PM10.
    """
    df = df_city.sort_values('timestamp').copy()
    # Reindex to exact hourly grid so rolling windows represent actual hours
    full_idx = pd.date_range(df['timestamp'].min(), df['timestamp'].max(), freq='1h', tz=df['timestamp'].dt.tz)
    df = df.set_index('timestamp').reindex(full_idx)
    df.index.name = 'timestamp'

    # Carry static metadata
    for col in ('city', 'state', 'latitude', 'longitude'):
        df[col] = df[col].ffill().bfill()

    sub_cols: list[str] = []
    windows = {'pm2_5': ('PM2.5', 24, 16), 'pm10': ('PM10', 24, 16), 'no2': ('NO2', 24, 16),
               'so2': ('SO2', 24, 16), 'co_mg_m3': ('CO', 8, 6), 'o3': ('O3', 8, 6)}

    for col, (cpcb_name, win_h, min_h) in windows.items():
        if col in df.columns:
            roll_mean = df[col].rolling(window=win_h, min_periods=min_h).mean()
            si_col = f'si_{col}'
            df[si_col] = _compute_series_subindex(roll_mean, cpcb_name)
            sub_cols.append(si_col)

    sub_df = df[sub_cols]
    valid_pollutants = sub_df.notna().sum(axis=1)
    has_pm = df['si_pm2_5'].notna() | df['si_pm10'].notna()
    cpcb_valid = (valid_pollutants >= 3) & has_pm

    raw_max = sub_df.max(axis=1, skipna=True)
    df['cpcb_aqi'] = np.where(cpcb_valid, raw_max, np.nan).astype('float32')
    df['cpcb_is_official_window'] = cpcb_valid

    df = df.reset_index()
    return df


def fetch_city_year_chunk(
    city_info: dict[str, Any],
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    """Fetch one city's hourly AQ + ERA5 weather chunk for a bounded date window."""
    lat = city_info['lat']
    lon = city_info['lon']

    aq_json = fetch_json(
        OPEN_METEO_AQ_URL,
        provider='Open-Meteo Air Quality Archive',
        params={
            'latitude': lat,
            'longitude': lon,
            'start_date': start_date,
            'end_date': end_date,
            'hourly': 'pm10,pm2_5,carbon_monoxide,nitrogen_dioxide,sulphur_dioxide,ozone,dust',
            'timezone': 'Asia/Kolkata',
        },
        timeout=25,
        max_retries=2,
    )
    wx_json = fetch_json(
        OPEN_METEO_ARCHIVE_WX_URL,
        provider='Open-Meteo Historical Weather',
        params={
            'latitude': lat,
            'longitude': lon,
            'start_date': start_date,
            'end_date': end_date,
            'hourly': 'temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,surface_pressure,precipitation',
            'timezone': 'Asia/Kolkata',
        },
        timeout=25,
        max_retries=2,
    )

    aq_h = aq_json.get('hourly') or {}
    wx_h = wx_json.get('hourly') or {}

    df_aq = pd.DataFrame({
        'timestamp': pd.to_datetime(aq_h.get('time', [])),
        'pm2_5': pd.to_numeric(aq_h.get('pm2_5', []), errors='coerce'),
        'pm10': pd.to_numeric(aq_h.get('pm10', []), errors='coerce'),
        'co_ug_m3': pd.to_numeric(aq_h.get('carbon_monoxide', []), errors='coerce'),
        'no2': pd.to_numeric(aq_h.get('nitrogen_dioxide', []), errors='coerce'),
        'so2': pd.to_numeric(aq_h.get('sulphur_dioxide', []), errors='coerce'),
        'o3': pd.to_numeric(aq_h.get('ozone', []), errors='coerce'),
        'dust': pd.to_numeric(aq_h.get('dust', []), errors='coerce'),
    })
    df_aq['co_mg_m3'] = df_aq['co_ug_m3'] / 1000.0
    df_aq.drop(columns=['co_ug_m3'], inplace=True)

    df_wx = pd.DataFrame({
        'timestamp': pd.to_datetime(wx_h.get('time', [])),
        'temperature_c': pd.to_numeric(wx_h.get('temperature_2m', []), errors='coerce'),
        'humidity_pct': pd.to_numeric(wx_h.get('relative_humidity_2m', []), errors='coerce'),
        'wind_speed_kmh': pd.to_numeric(wx_h.get('wind_speed_10m', []), errors='coerce'),
        'wind_direction_deg': pd.to_numeric(wx_h.get('wind_direction_10m', []), errors='coerce'),
        'pressure_hpa': pd.to_numeric(wx_h.get('surface_pressure', []), errors='coerce'),
        'precipitation_mm': pd.to_numeric(wx_h.get('precipitation', []), errors='coerce'),
    })

    merged = pd.merge(df_aq, df_wx, on='timestamp', how='inner')
    merged['timestamp'] = merged['timestamp'].dt.tz_localize(
        'Asia/Kolkata', ambiguous='NaT', nonexistent='NaT'
    )
    merged = merged.dropna(subset=['timestamp']).copy()
    merged['city'] = city_info['name']
    merged['state'] = city_info['state']
    merged['latitude'] = np.float32(lat)
    merged['longitude'] = np.float32(lon)

    float_cols = [
        'pm2_5', 'pm10', 'co_mg_m3', 'no2', 'so2', 'o3', 'dust',
        'temperature_c', 'humidity_pct', 'wind_speed_kmh',
        'wind_direction_deg', 'pressure_hpa', 'precipitation_mm',
    ]
    for c in float_cols:
        merged[c] = merged[c].clip(lower=0.0 if c not in ('temperature_c',) else -60.0).astype('float32')

    return merged


def ingest_multi_year_dataset(
    *,
    cities: list[dict[str, Any]] | None = None,
    start_date: str = '2023-01-01',
    end_date: str | None = None,
    output_path: Path | None = None,
    pause_seconds: float = 0.25,
) -> Path:
    """
    Ingest chunked yearly historical data for selected Indian cities,
    compute rolling CPCB AQI targets, deduplicate, and write compact Parquet.
    """
    target_cities = cities or DEFAULT_INGEST_CITIES
    end_dt = date.fromisoformat(end_date) if end_date else (date.today() - timedelta(days=2))
    start_dt = date.fromisoformat(start_date)

    out_file = output_path or (Path(settings.PROCESSED_DATA_DIR) / 'historical_aqi_weather.parquet')
    out_file.parent.mkdir(parents=True, exist_ok=True)

    # Chunk by year to keep payloads & RAM small on 4GB laptops
    year_windows: list[tuple[str, str]] = []
    cur = start_dt
    while cur <= end_dt:
        chunk_end = min(date(cur.year, 12, 31), end_dt)
        year_windows.append((cur.isoformat(), chunk_end.isoformat()))
        cur = chunk_end + timedelta(days=1)

    city_frames: list[pd.DataFrame] = []
    for city_info in target_cities:
        chunks: list[pd.DataFrame] = []
        for s_str, e_str in year_windows:
            logger.info('Ingesting %s (%s -> %s)', city_info['name'], s_str, e_str)
            df_chunk = fetch_city_year_chunk(city_info, s_str, e_str)
            chunks.append(df_chunk)
            time.sleep(pause_seconds)

        city_df = pd.concat(chunks, ignore_index=True)
        city_df = city_df.drop_duplicates(subset=['city', 'timestamp']).sort_values('timestamp')
        city_df = compute_rolling_cpcb_aqi(city_df)
        city_frames.append(city_df)

    full_df = pd.concat(city_frames, ignore_index=True)
    full_df['city'] = full_df['city'].astype('category')
    full_df['state'] = full_df['state'].astype('category')

    # Drop temporary sub-index columns to keep artifact compact
    drop_si = [c for c in full_df.columns if c.startswith('si_')]
    if drop_si:
        full_df.drop(columns=drop_si, inplace=True)

    full_df.to_parquet(out_file, index=False, compression='snappy')
    logger.info('Saved historical dataset: %s (%d rows)', out_file, len(full_df))
    return out_file


def validate_historical_dataset(parquet_path: Path | None = None) -> dict[str, Any]:
    """Run quality, continuity, range, and completeness checks on the ingested dataset."""
    path = parquet_path or (Path(settings.PROCESSED_DATA_DIR) / 'historical_aqi_weather.parquet')
    if not path.exists():
        raise FileNotFoundError(f'Dataset not found: {path}')

    df = pd.read_parquet(path)
    required_cols = ['timestamp', 'city', 'pm2_5', 'pm10', 'no2', 'so2', 'co_mg_m3', 'o3', 'cpcb_aqi']
    missing_cols = [c for c in required_cols if c not in df.columns]
    if missing_cols:
        raise ValueError(f'Missing required columns: {missing_cols}')

    duplicates = int(df.duplicated(subset=['city', 'timestamp']).sum())
    negatives = {
        c: int((df[c] < 0).sum())
        for c in ('pm2_5', 'pm10', 'no2', 'so2', 'co_mg_m3', 'o3', 'cpcb_aqi')
        if c in df.columns
    }

    city_stats: dict[str, Any] = {}
    for city, grp in df.groupby('city', observed=True):
        grp_s = grp.sort_values('timestamp')
        diffs = grp_s['timestamp'].diff().dropna()
        non_hourly_gaps = int((diffs != pd.Timedelta(hours=1)).sum())
        city_stats[str(city)] = {
            'rows': int(len(grp_s)),
            'start': grp_s['timestamp'].min().isoformat(),
            'end': grp_s['timestamp'].max().isoformat(),
            'non_hourly_gaps': non_hourly_gaps,
            'cpcb_aqi_valid': int(grp_s['cpcb_aqi'].notna().sum()),
            'cpcb_aqi_mean': round(float(grp_s['cpcb_aqi'].mean()), 2),
            'cpcb_aqi_p95': round(float(grp_s['cpcb_aqi'].quantile(0.95)), 2),
        }

    return {
        'path': str(path),
        'file_size_mb': round(path.stat().st_size / (1024 * 1024), 2),
        'total_rows': int(len(df)),
        'columns': list(df.columns),
        'duplicate_city_timestamps': duplicates,
        'negative_counts': negatives,
        'null_rates_pct': {c: round(float(df[c].isna().mean() * 100), 2) for c in required_cols},
        'cities': city_stats,
    }
