"""
Leak-free chronological feature engineering for multi-horizon AQI regression forecasting.

All lag, difference, and rolling features are computed strictly per city sorted by timestamp
on a regular 1-hour grid using values at or before forecast issue time `t`.
Target-time features (`t + h`) use ONLY deterministic calendar cycles and static coordinates
(never future observed weather or pollutants).
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd

DEFAULT_HORIZONS: tuple[int, ...] = (1, 3, 6, 12, 24, 48)

BASE_FEATURE_COLUMNS: list[str] = [
    # Current conditions at issue time t
    'cpcb_aqi',
    'pm2_5',
    'pm10',
    'no2',
    'so2',
    'co_mg_m3',
    'o3',
    'dust',
    'temperature_c',
    'humidity_pct',
    'wind_speed_kmh',
    'wind_dir_sin',
    'wind_dir_cos',
    'pressure_hpa',
    'precipitation_mm',
    # Strictly past lags (<= t)
    'aqi_lag_1h',
    'aqi_lag_3h',
    'aqi_lag_6h',
    'aqi_lag_12h',
    'aqi_lag_24h',
    'aqi_lag_48h',
    'pm25_lag_1h',
    'pm25_lag_3h',
    'pm25_lag_6h',
    'pm25_lag_24h',
    # First-order changes & rolling stats ending at t
    'aqi_diff_1h',
    'aqi_diff_3h',
    'aqi_diff_24h',
    'aqi_roll_mean_6h',
    'aqi_roll_std_6h',
    'aqi_roll_mean_24h',
    'aqi_roll_std_24h',
    'pm25_roll_mean_6h',
    'pm25_roll_mean_24h',
    'wind_roll_mean_6h',
    'temp_diff_6h',
    # Static spatial coordinates
    'latitude',
    'longitude',
    # Target-time (t + h) deterministic calendar features
    'target_hour_sin',
    'target_hour_cos',
    'target_dow_sin',
    'target_dow_cos',
    'target_month_sin',
    'target_month_cos',
    'target_is_weekend',
    'target_season_code',
]


def _indian_season_code(months: pd.Series) -> np.ndarray:
    """Map calendar month (1..12) to Indian meteorological seasons (0=Winter,1=PreMonsoon,2=Monsoon,3=PostMonsoon)."""
    m = months.to_numpy(dtype='int16')
    out = np.zeros(len(m), dtype='float32')
    out[np.isin(m, [3, 4, 5])] = 1.0
    out[np.isin(m, [6, 7, 8, 9])] = 2.0
    out[np.isin(m, [10, 11])] = 3.0
    return out


def build_issue_time_features(df_city: pd.DataFrame) -> pd.DataFrame:
    """
    Build issue-time (<= t) base features for a single city's chronological hourly DataFrame.
    Assumes rows are already on a regular 1h grid or contiguous hourly timestamps.
    """
    df = df_city.sort_values('timestamp').copy()

    # Ensure float32 for memory efficiency (4 GB RAM target)
    wdir_rad = np.deg2rad(df['wind_direction_deg'].astype('float32').fillna(0.0))
    df['wind_dir_sin'] = np.sin(wdir_rad).astype('float32')
    df['wind_dir_cos'] = np.cos(wdir_rad).astype('float32')

    for lag in (1, 3, 6, 12, 24, 48):
        df[f'aqi_lag_{lag}h'] = df['cpcb_aqi'].shift(lag).astype('float32')

    for lag in (1, 3, 6, 24):
        df[f'pm25_lag_{lag}h'] = df['pm2_5'].shift(lag).astype('float32')

    df['aqi_diff_1h'] = (df['cpcb_aqi'] - df['aqi_lag_1h']).astype('float32')
    df['aqi_diff_3h'] = (df['cpcb_aqi'] - df['aqi_lag_3h']).astype('float32')
    df['aqi_diff_24h'] = (df['cpcb_aqi'] - df['aqi_lag_24h']).astype('float32')

    df['aqi_roll_mean_6h'] = df['cpcb_aqi'].rolling(6, min_periods=3).mean().astype('float32')
    df['aqi_roll_std_6h'] = df['cpcb_aqi'].rolling(6, min_periods=3).std().fillna(0.0).astype('float32')
    df['aqi_roll_mean_24h'] = df['cpcb_aqi'].rolling(24, min_periods=12).mean().astype('float32')
    df['aqi_roll_std_24h'] = df['cpcb_aqi'].rolling(24, min_periods=12).std().fillna(0.0).astype('float32')

    df['pm25_roll_mean_6h'] = df['pm2_5'].rolling(6, min_periods=3).mean().astype('float32')
    df['pm25_roll_mean_24h'] = df['pm2_5'].rolling(24, min_periods=12).mean().astype('float32')
    df['wind_roll_mean_6h'] = df['wind_speed_kmh'].rolling(6, min_periods=3).mean().astype('float32')
    df['temp_diff_6h'] = (df['temperature_c'] - df['temperature_c'].shift(6)).astype('float32')

    return df


def attach_horizon_calendar_and_target(
    df_city_features: pd.DataFrame,
    horizon_hours: int,
    *,
    include_target: bool = True,
) -> pd.DataFrame:
    """
    Attach deterministic calendar features for `t + horizon_hours`,
    seasonal-naive baseline value known at <= t, and future target `y_target`.
    """
    df = df_city_features.copy()
    target_ts = df['timestamp'] + pd.Timedelta(hours=horizon_hours)

    hour = target_ts.dt.hour.to_numpy(dtype='float32')
    dow = target_ts.dt.dayofweek.to_numpy(dtype='float32')
    month = target_ts.dt.month.to_numpy(dtype='float32')

    df['target_hour_sin'] = np.sin(2.0 * np.pi * hour / 24.0).astype('float32')
    df['target_hour_cos'] = np.cos(2.0 * np.pi * hour / 24.0).astype('float32')
    df['target_dow_sin'] = np.sin(2.0 * np.pi * dow / 7.0).astype('float32')
    df['target_dow_cos'] = np.cos(2.0 * np.pi * dow / 7.0).astype('float32')
    df['target_month_sin'] = np.sin(2.0 * np.pi * (month - 1.0) / 12.0).astype('float32')
    df['target_month_cos'] = np.cos(2.0 * np.pi * (month - 1.0) / 12.0).astype('float32')
    df['target_is_weekend'] = (target_ts.dt.dayofweek >= 5).astype('float32')
    df['target_season_code'] = _indian_season_code(target_ts.dt.month)

    # Seasonal naive reference known at <= t for target hour-of-day:
    # For h in (1..23): yesterday's reading at the same clock hour is t - (24 - h).
    # For h in (24, 48): t itself is the same clock hour!
    same_hour_back = (24 - (horizon_hours % 24)) % 24
    df['baseline_persistence'] = df['cpcb_aqi'].astype('float32')
    df['baseline_seasonal_naive'] = (
        df['cpcb_aqi'].shift(same_hour_back).astype('float32')
        if same_hour_back > 0
        else df['cpcb_aqi'].astype('float32')
    )
    df['baseline_moving_avg_24h'] = df['aqi_roll_mean_24h'].astype('float32')

    if include_target:
        df['target_timestamp'] = target_ts
        df['y_target'] = df['cpcb_aqi'].shift(-horizon_hours).astype('float32')

    return df


def prepare_training_frames(
    df_all: pd.DataFrame,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
) -> dict[int, pd.DataFrame]:
    """
    Build per-horizon supervised modeling DataFrames grouped strictly by city
    so shifts never cross city boundaries.
    """
    city_base_frames: list[pd.DataFrame] = []
    for _, grp in df_all.groupby('city', observed=True):
        city_base_frames.append(build_issue_time_features(grp))

    horizon_frames: dict[int, pd.DataFrame] = {}
    for h in horizons:
        parts = [attach_horizon_calendar_and_target(cf, h, include_target=True) for cf in city_base_frames]
        combined = pd.concat(parts, ignore_index=True)
        # Drop rows without valid target or core issue-time AQI
        combined = combined.dropna(
            subset=['cpcb_aqi', 'y_target', 'aqi_lag_24h', 'baseline_seasonal_naive']
        ).copy()
        combined = combined.sort_values(['target_timestamp', 'city']).reset_index(drop=True)
        horizon_frames[h] = combined

    return horizon_frames
