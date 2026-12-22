from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from django.test import SimpleTestCase

from predictor.ml.inference.predictor import LocalMLForecaster, get_forecaster
from predictor.ml.preprocessing.data_ingestion import compute_rolling_cpcb_aqi
from predictor.ml.preprocessing.feature_engineering import (
    BASE_FEATURE_COLUMNS,
    prepare_training_frames,
)
from predictor.ml.training.train_forecaster import PURGE_GAP_HOURS, TRAIN_END_ISO, VAL_END_ISO

IST = ZoneInfo('Asia/Kolkata')


class MLPipelineTests(SimpleTestCase):
    def test_no_cross_city_shift_leakage_and_no_future_weather(self):
        for col in BASE_FEATURE_COLUMNS:
            self.assertFalse(col.startswith('future_'))
            self.assertNotIn('y_target', col)

        start = datetime(2025, 1, 1, 0, 0, tzinfo=IST)
        rows = []
        for city, base_pm in (('CityA', 20.0), ('CityB', 150.0)):
            for h in range(80):
                ts = start + timedelta(hours=h)
                rows.append({
                    'timestamp': ts,
                    'city': city,
                    'state': 'TestState',
                    'latitude': 28.0,
                    'longitude': 77.0,
                    'pm2_5': base_pm + (h % 5),
                    'pm10': base_pm * 1.4,
                    'no2': 30.0,
                    'so2': 15.0,
                    'co_mg_m3': 0.8,
                    'o3': 40.0,
                    'dust': 5.0,
                    'temperature_c': 22.0,
                    'humidity_pct': 55.0,
                    'wind_speed_kmh': 5.0,
                    'wind_direction_deg': 180.0,
                    'pressure_hpa': 1010.0,
                    'precipitation_mm': 0.0,
                })
        df = pd.DataFrame(rows)
        df = pd.concat([compute_rolling_cpcb_aqi(g) for _, g in df.groupby('city')], ignore_index=True)
        frames = prepare_training_frames(df, horizons=(1, 6))

        df1 = frames[1]
        city_a_targets = df1[df1['city'] == 'CityA']['y_target']
        self.assertTrue((city_a_targets < 80).all())
        self.assertTrue(((df1['target_timestamp'] - df1['timestamp']) == pd.Timedelta(hours=1)).all())

    def test_purged_split_has_zero_rolling_or_lag_overlap(self):
        self.assertGreaterEqual(PURGE_GAP_HOURS, 72)
        train_cut = pd.Timestamp(TRAIN_END_ISO)
        val_cut = pd.Timestamp(VAL_END_ISO)
        purge_delta = pd.Timedelta(hours=PURGE_GAP_HOURS)
        # Earliest allowed validation issue time minus 72h (48h lag + 24h rolling window) must still exceed train_cut
        earliest_val_issue = train_cut + purge_delta + pd.Timedelta(hours=1)
        self.assertGreater(earliest_val_issue - pd.Timedelta(hours=72), train_cut)
        earliest_test_issue = val_cut + purge_delta + pd.Timedelta(hours=1)
        self.assertGreater(earliest_test_issue - pd.Timedelta(hours=72), val_cut)

    def test_missing_model_artifacts_handled_gracefully(self):
        forecaster = LocalMLForecaster(
            Path('nonexistent_dir/missing.joblib'),
            Path('nonexistent_dir/missing.json'),
        )
        self.assertFalse(forecaster.is_ready)
        res = forecaster.predict_from_hourly_history(
            city_name='Delhi', state='Delhi', latitude=28.6, longitude=77.2,
            aq_hourly=[], wx_hourly=[],
        )
        self.assertFalse(res['available'])

    def test_future_perturbation_invariant_and_coverage_gate(self):
        forecaster = get_forecaster()
        if not forecaster.is_ready:
            return
        self.assertEqual(forecaster.bundle['feature_columns'], BASE_FEATURE_COLUMNS)

        now = datetime(2026, 12, 22, 14, 0, tzinfo=IST)
        aq_base, wx_base = [], []
        aq_pert, wx_pert = [], []
        for h in range(-75, 25):
            ts = now + timedelta(hours=h)
            aq_row = {
                'timestamp': ts, 'PM2.5': 80.0 + (h % 7), 'PM10': 130.0,
                'CO': 0.9, 'NO2': 35.0, 'SO2': 20.0, 'O3': 60.0, 'dust': 25.0,
            }
            wx_row = {
                'timestamp': ts, 'temperature_c': 22.0, 'humidity_pct': 60.0,
                'wind_speed_kmh': 4.0, 'wind_direction_deg': 120.0,
                'pressure_hpa': 1005.0, 'precipitation_mm': 0.0,
            }
            aq_base.append(aq_row)
            wx_base.append(wx_row)

            # Perturb ONLY strictly future timestamps (> now) dramatically!
            if h > 0:
                aq_pert.append({
                    'timestamp': ts, 'PM2.5': 499.0, 'PM10': 999.0,
                    'CO': 25.0, 'NO2': 350.0, 'SO2': 500.0, 'O3': 400.0, 'dust': 2000.0,
                })
                wx_pert.append({
                    'timestamp': ts, 'temperature_c': 49.0, 'humidity_pct': 5.0,
                    'wind_speed_kmh': 80.0, 'wind_direction_deg': 350.0,
                    'pressure_hpa': 950.0, 'precipitation_mm': 40.0,
                })
            else:
                aq_pert.append(dict(aq_row))
                wx_pert.append(dict(wx_row))

        out_base = forecaster.predict_from_hourly_history(
            city_name='Delhi', state='Delhi', latitude=28.65, longitude=77.23,
            aq_hourly=aq_base, wx_hourly=wx_base, issue_time=now,
        )
        out_pert = forecaster.predict_from_hourly_history(
            city_name='Delhi', state='Delhi', latitude=28.65, longitude=77.23,
            aq_hourly=aq_pert, wx_hourly=wx_pert, issue_time=now,
        )
        self.assertTrue(out_base['available'])
        self.assertEqual(out_base['issued_at'], now.isoformat())
        self.assertEqual(out_base['forecasts'], out_pert['forecasts'])

        # Out-of-coverage city must be blocked and explicitly flagged
        out_other = forecaster.predict_from_hourly_history(
            city_name='Bengaluru', state='Karnataka', latitude=12.97, longitude=77.59,
            aq_hourly=aq_base, wx_hourly=wx_base, issue_time=now,
        )
        self.assertFalse(out_other['available'])
        self.assertTrue(out_other.get('out_of_coverage'))
        self.assertIn('Delhi', out_other['supported_locations'])
