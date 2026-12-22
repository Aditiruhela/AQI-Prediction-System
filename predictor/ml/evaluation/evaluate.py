"""
Comprehensive regression evaluation: MAE, RMSE, R2, Median AE, P90 AE,
CPCB AQI Category Agreement %, High-Pollution (>200) error, Moving-Average /
Persistence / Seasonal-Naive skill scores, by city, by season, by category,
residual quantile intervals, and inference latency.
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

from predictor.services.aqi_calculator import classify_cpcb_aqi


def _season_name(month: int) -> str:
    if month in (12, 1, 2):
        return 'Winter (DJF)'
    if month in (3, 4, 5):
        return 'Pre-Monsoon (MAM)'
    if month in (6, 7, 8, 9):
        return 'Monsoon (JJAS)'
    return 'Post-Monsoon (ON)'


def compute_regression_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    *,
    y_persistence: np.ndarray | None = None,
    y_seasonal: np.ndarray | None = None,
    y_moving_avg: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute core regression metrics, category agreement, and baseline skill scores."""
    abs_err = np.abs(y_true - y_pred)
    mae = float(np.mean(abs_err))
    median_ae = float(np.median(abs_err))
    p90_ae = float(np.quantile(abs_err, 0.90))
    rmse = float(root_mean_squared_error(y_true, y_pred))
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) > 1 else 0.0

    true_cats = [classify_cpcb_aqi(float(v))['label'] for v in y_true]
    pred_cats = [classify_cpcb_aqi(float(v))['label'] for v in y_pred]
    cat_agree_pct = float(np.mean([a == b for a, b in zip(true_cats, pred_cats)]) * 100.0)

    high_mask = y_true > 200.0
    high_mae = float(np.mean(abs_err[high_mask])) if np.any(high_mask) else None

    pers_mae = float(mean_absolute_error(y_true, y_persistence)) if y_persistence is not None else None
    seas_mae = float(mean_absolute_error(y_true, y_seasonal)) if y_seasonal is not None else None
    ma_mae = float(mean_absolute_error(y_true, y_moving_avg)) if y_moving_avg is not None else None

    skill_pct = None
    if pers_mae and pers_mae > 0:
        skill_pct = round(((pers_mae - mae) / pers_mae) * 100.0, 2)

    return {
        'mae': round(mae, 3),
        'median_ae': round(median_ae, 3),
        'p90_abs_error': round(p90_ae, 3),
        'rmse': round(rmse, 3),
        'r2': round(r2, 4),
        'category_agreement_pct': round(cat_agree_pct, 2),
        'high_pollution_mae': round(high_mae, 3) if high_mae is not None else None,
        'high_pollution_count': int(np.sum(high_mask)),
        'persistence_mae': round(pers_mae, 3) if pers_mae is not None else None,
        'seasonal_naive_mae': round(seas_mae, 3) if seas_mae is not None else None,
        'moving_avg_24h_mae': round(ma_mae, 3) if ma_mae is not None else None,
        'skill_vs_persistence_pct': skill_pct,
        'sample_count': int(len(y_true)),
    }


def evaluate_predictions_detailed(
    df_eval: pd.DataFrame,
    y_pred: np.ndarray,
    *,
    residual_q10: float | None = None,
    residual_q90: float | None = None,
) -> dict[str, Any]:
    """Break down evaluation metrics overall, by city, by season, and by true CPCB category."""
    y_true = df_eval['y_target'].to_numpy(dtype='float64')
    y_pers = df_eval['baseline_persistence'].to_numpy(dtype='float64')
    y_seas = df_eval['baseline_seasonal_naive'].to_numpy(dtype='float64')
    y_ma = (
        df_eval['baseline_moving_avg_24h'].to_numpy(dtype='float64')
        if 'baseline_moving_avg_24h' in df_eval.columns
        else None
    )

    overall = compute_regression_metrics(
        y_true, y_pred, y_persistence=y_pers, y_seasonal=y_seas, y_moving_avg=y_ma
    )

    if residual_q10 is not None and residual_q90 is not None:
        lo = np.clip(y_pred + residual_q10, 0.0, 500.0)
        hi = np.clip(y_pred + residual_q90, 0.0, 500.0)
        coverage = float(np.mean((y_true >= lo) & (y_true <= hi)) * 100.0)
        overall['interval_80_coverage_pct'] = round(coverage, 2)
        overall['residual_q10'] = round(float(residual_q10), 3)
        overall['residual_q90'] = round(float(residual_q90), 3)

    work = df_eval[['city', 'target_timestamp', 'y_target', 'baseline_persistence', 'baseline_seasonal_naive']].copy()
    if y_ma is not None:
        work['baseline_moving_avg_24h'] = y_ma
    work['y_pred'] = y_pred

    by_city: dict[str, dict[str, Any]] = {}
    for city, grp in work.groupby('city', observed=True):
        by_city[str(city)] = compute_regression_metrics(
            grp['y_target'].to_numpy(dtype='float64'),
            grp['y_pred'].to_numpy(dtype='float64'),
            y_persistence=grp['baseline_persistence'].to_numpy(dtype='float64'),
            y_seasonal=grp['baseline_seasonal_naive'].to_numpy(dtype='float64'),
            y_moving_avg=grp['baseline_moving_avg_24h'].to_numpy(dtype='float64') if y_ma is not None else None,
        )

    work['season'] = [_season_name(int(m)) for m in work['target_timestamp'].dt.month]
    by_season: dict[str, dict[str, Any]] = {}
    for season, grp in work.groupby('season', observed=True):
        by_season[str(season)] = compute_regression_metrics(
            grp['y_target'].to_numpy(dtype='float64'),
            grp['y_pred'].to_numpy(dtype='float64'),
            y_persistence=grp['baseline_persistence'].to_numpy(dtype='float64'),
            y_seasonal=grp['baseline_seasonal_naive'].to_numpy(dtype='float64'),
            y_moving_avg=grp['baseline_moving_avg_24h'].to_numpy(dtype='float64') if y_ma is not None else None,
        )

    work['category'] = [classify_cpcb_aqi(float(v))['label'] for v in y_true]
    by_category: dict[str, dict[str, Any]] = {}
    for cat, grp in work.groupby('category', observed=True):
        by_category[str(cat)] = compute_regression_metrics(
            grp['y_target'].to_numpy(dtype='float64'),
            grp['y_pred'].to_numpy(dtype='float64'),
            y_persistence=grp['baseline_persistence'].to_numpy(dtype='float64'),
            y_seasonal=grp['baseline_seasonal_naive'].to_numpy(dtype='float64'),
            y_moving_avg=grp['baseline_moving_avg_24h'].to_numpy(dtype='float64') if y_ma is not None else None,
        )

    return {
        'overall': overall,
        'by_city': by_city,
        'by_season': by_season,
        'by_category': by_category,
    }


def benchmark_single_row_latency_ms(estimator: Any, x_sample: pd.DataFrame, repeats: int = 30) -> float:
    """Measure average single-row CPU inference latency in milliseconds."""
    row = x_sample.iloc[[0]]
    _ = estimator.predict(row)
    start = time.perf_counter()
    for _ in range(repeats):
        _ = estimator.predict(row)
    elapsed_ms = (time.perf_counter() - start) * 1000.0 / repeats
    return round(elapsed_ms, 3)
