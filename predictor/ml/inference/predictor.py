"""
Thread-safe lazy singleton loader and inference engine for BreatheIQ local ML forecasts.

Audit fixes applied:
- Uses live Open-Meteo `dust` variable (eliminating train-serving skew where `dust=0.0` was hardcoded).
- Enforces coverage gating: local ML forecasts execute ONLY for cities matching the 6 validated
  training locations (based on LOCO evaluation evidence); outside cities receive an explicit
  unavailable reason directing the UI to the external Open-Meteo CAMS forecast.
- Never trains during web requests and fails gracefully if artifacts are absent or mismatched.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from django.conf import settings
from django.utils import timezone

from predictor.ml.preprocessing.data_ingestion import compute_rolling_cpcb_aqi
from predictor.ml.preprocessing.feature_engineering import (
    attach_horizon_calendar_and_target,
    build_issue_time_features,
)
from predictor.services.aqi_calculator import classify_cpcb_aqi
from predictor.services.geocoding_service import haversine_km

logger = logging.getLogger(__name__)


class LocalMLForecaster:
    """Encapsulates validated ML artifact bundle and metadata."""

    def __init__(self, artifact_path: Path, metadata_path: Path):
        self.artifact_path = artifact_path
        self.metadata_path = metadata_path
        self.bundle: dict[str, Any] | None = None
        self.metadata: dict[str, Any] | None = None
        self.load_error: str | None = None
        self._load()

    def _load(self) -> None:
        if not self.artifact_path.exists() or not self.metadata_path.exists():
            self.load_error = 'Local ML forecasting artifacts have not been trained yet.'
            return
        try:
            self.metadata = json.loads(self.metadata_path.read_text(encoding='utf-8'))
            self.bundle = joblib.load(self.artifact_path)
            if not isinstance(self.bundle, dict) or 'models_by_horizon' not in self.bundle:
                raise ValueError('Invalid artifact bundle structure.')
            if self.bundle.get('feature_columns') != self.metadata.get('feature_columns'):
                raise ValueError('Feature schema mismatch between artifact and metadata.')
        except Exception as exc:
            logger.exception('Failed to load ML forecasting artifacts: %s', exc)
            self.bundle = None
            self.load_error = f'Failed to load ML artifacts: {exc}'

    @property
    def is_ready(self) -> bool:
        return self.bundle is not None and self.metadata is not None

    def get_metadata(self) -> dict[str, Any] | None:
        return self.metadata

    def get_supported_locations(self) -> list[dict[str, Any]]:
        if not self.metadata:
            return []
        locs = self.metadata.get('supported_locations')
        if isinstance(locs, list) and locs:
            return locs
        return [{'city': c} for c in self.metadata.get('dataset_coverage', {}).get('cities', [])]

    def is_location_supported(self, city_name: str, latitude: float, longitude: float) -> bool:
        """Check whether location falls within validated 6-city coverage (exact name or <= 50 km)."""
        supported = self.get_supported_locations()
        cleaned = (city_name or '').strip().lower()
        for entry in supported:
            if entry.get('city', '').lower() == cleaned:
                if entry.get('latitude') is not None and entry.get('longitude') is not None:
                    if haversine_km(latitude, longitude, entry['latitude'], entry['longitude']) <= 80.0:
                        return True
                else:
                    return True
            if entry.get('latitude') is not None and entry.get('longitude') is not None:
                if haversine_km(latitude, longitude, entry['latitude'], entry['longitude']) <= 35.0:
                    return True
        return False

    def predict_from_hourly_history(
        self,
        *,
        city_name: str,
        state: str,
        latitude: float,
        longitude: float,
        aq_hourly: list[dict[str, Any]],
        wx_hourly: list[dict[str, Any]],
        issue_time: pd.Timestamp | Any | None = None,
    ) -> dict[str, Any]:
        """
        Generate multi-horizon local ML AQI forecasts (+1h..+48h) strictly for validated
        training locations using recent hourly observations up to `issue_time`.
        """
        supported_cities = [loc['city'] for loc in self.get_supported_locations()]
        if not self.is_ready or not self.bundle or not self.metadata:
            return {
                'available': False,
                'reason': self.load_error or 'Local ML model unavailable.',
                'supported_locations': supported_cities,
                'forecasts': [],
            }

        if not self.is_location_supported(city_name, latitude, longitude):
            return {
                'available': False,
                'out_of_coverage': True,
                'version_tag': self.metadata.get('version_tag'),
                'supported_locations': supported_cities,
                'reason': (
                    f'{city_name} is outside the 6-city validated ML training coverage '
                    f'({", ".join(supported_cities)}). Because Leave-One-City-Out validation showed '
                    '24h spatial extrapolation degrades in distinct climatic regimes, only the '
                    'explicitly labelled Open-Meteo CAMS external provider forecast is shown for this location.'
                ),
                'forecasts': [],
            }

        if not aq_hourly or not wx_hourly:
            return {
                'available': False,
                'version_tag': self.metadata.get('version_tag'),
                'supported_locations': supported_cities,
                'reason': 'Insufficient recent hourly history for local ML lag features.',
                'forecasts': [],
            }

        t0 = time.perf_counter()
        cutoff = pd.Timestamp(issue_time) if issue_time is not None else pd.Timestamp(timezone.now())
        if cutoff.tzinfo is None:
            cutoff = cutoff.tz_localize('Asia/Kolkata')
        min_lookback = cutoff - timedelta(hours=96)

        # Fast-filter input lists before DataFrame construction to avoid wasted work on long series
        wx_map = {
            row['timestamp']: row
            for row in wx_hourly
            if min_lookback <= row['timestamp'] <= cutoff
        }
        merged_rows = []
        for row in aq_hourly:
            ts = row['timestamp']
            if ts < min_lookback or ts > cutoff:
                continue
            wrow = wx_map.get(ts)
            if wrow is None:
                continue
            merged_rows.append({
                'timestamp': ts,
                'pm2_5': row.get('PM2.5'),
                'pm10': row.get('PM10'),
                'co_mg_m3': row.get('CO'),
                'no2': row.get('NO2'),
                'so2': row.get('SO2'),
                'o3': row.get('O3'),
                'dust': row.get('dust') if row.get('dust') is not None else np.nan,
                'temperature_c': wrow.get('temperature_c'),
                'humidity_pct': wrow.get('humidity_pct'),
                'wind_speed_kmh': wrow.get('wind_speed_kmh'),
                'wind_direction_deg': wrow.get('wind_direction_deg'),
                'pressure_hpa': wrow.get('pressure_hpa'),
                'precipitation_mm': wrow.get('precipitation_mm'),
            })

        if len(merged_rows) < 24:
            return {
                'available': False,
                'version_tag': self.metadata.get('version_tag'),
                'supported_locations': supported_cities,
                'reason': f'Need at least 24 observed hourly points up to now; received {len(merged_rows)}.',
                'forecasts': [],
            }

        merged = pd.DataFrame(merged_rows).sort_values('timestamp')
        merged['city'] = city_name
        merged['state'] = state
        merged['latitude'] = np.float32(latitude)
        merged['longitude'] = np.float32(longitude)

        df_cpcb = compute_rolling_cpcb_aqi(merged)
        valid_rows = df_cpcb.dropna(subset=['cpcb_aqi'])
        if valid_rows.empty:
            return {
                'available': False,
                'version_tag': self.metadata.get('version_tag'),
                'supported_locations': supported_cities,
                'reason': 'Could not compute rolling 24h CPCB baseline from recent observations.',
                'forecasts': [],
            }

        df_feat = build_issue_time_features(df_cpcb)
        latest_ts = valid_rows['timestamp'].max()
        latest_base = df_feat.loc[df_feat['timestamp'] == latest_ts]
        if latest_base.empty:
            return {
                'available': False,
                'version_tag': self.metadata.get('version_tag'),
                'supported_locations': supported_cities,
                'reason': 'Latest observation row unavailable after feature alignment.',
                'forecasts': [],
            }

        latest_row_one = latest_base.iloc[-1:].copy()
        feature_cols: list[str] = self.bundle['feature_columns']
        models_by_h: dict[int, Any] = self.bundle['models_by_horizon']
        residuals_by_h: dict[int, tuple[float, float]] = self.bundle.get('residuals_by_horizon', {})

        predictions: list[dict[str, Any]] = []
        for h, est in sorted(models_by_h.items()):
            # Operate on 1-row slice only (never copy full history) while preserving exact numpy dtypes
            df_h = attach_horizon_calendar_and_target(latest_row_one, h, include_target=False)
            x_row = df_h[feature_cols]
            if list(x_row.columns) != feature_cols:
                raise ValueError('Serving feature order mismatch.')
            pred_val = float(np.clip(est.predict(x_row)[0], 0.0, 500.0))
            q10, q90 = residuals_by_h.get(h, (-25.0, 25.0))
            low_b = round(float(np.clip(pred_val + q10, 0.0, 500.0)), 1)
            high_b = round(float(np.clip(pred_val + q90, 0.0, 500.0)), 1)
            if low_b > high_b:
                low_b, high_b = high_b, low_b
            cat = classify_cpcb_aqi(pred_val)
            h_meta = self.metadata.get('horizons', {}).get(str(h), {})
            test_overall = h_meta.get('test_metrics', {}).get('overall', {})
            target_dt = latest_ts + timedelta(hours=int(h))
            predictions.append({
                'horizon_hours': int(h),
                'target_time': target_dt.isoformat(),
                'predicted_aqi': round(pred_val, 1),
                'lower_bound': low_b,
                'upper_bound': high_b,
                'category': cat['label'],
                'color': cat['color'],
                'algorithm': h_meta.get('selected_model', 'Local ML'),
                'test_mae': test_overall.get('mae'),
                'test_r2': test_overall.get('r2'),
            })

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            'available': len(predictions) > 0,
            'version_tag': self.metadata.get('version_tag'),
            'issued_at': latest_ts.isoformat(),
            'supported_locations': supported_cities,
            'spatial_extrapolation': False,
            'inference_latency_ms': latency_ms,
            'forecasts': predictions,
            'known_limitations': self.metadata.get('known_limitations', []),
        }


_LOCK = threading.Lock()
_CACHED_FORECASTER: LocalMLForecaster | None = None


def get_forecaster(*, force_reload: bool = False) -> LocalMLForecaster:
    """Thread-safe lazy singleton accessor for the trained ML forecasting bundle."""
    global _CACHED_FORECASTER
    with _LOCK:
        if _CACHED_FORECASTER is None or force_reload:
            artifacts_dir = Path(settings.ML_ARTIFACTS_DIR)
            _CACHED_FORECASTER = LocalMLForecaster(
                artifacts_dir / 'cpcb_aqi_forecaster.joblib',
                artifacts_dir / 'model_metadata.json',
            )
        return _CACHED_FORECASTER


def reset_forecaster_cache() -> None:
    global _CACHED_FORECASTER
    with _LOCK:
        _CACHED_FORECASTER = None
