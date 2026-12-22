"""Regression tests for BreatheIQ production performance optimizations."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from predictor.ml.inference.predictor import get_forecaster
from predictor.ml.preprocessing.data_ingestion import compute_rolling_cpcb_aqi
from predictor.ml.preprocessing.feature_engineering import (
    BASE_FEATURE_COLUMNS,
    attach_horizon_calendar_and_target,
    build_issue_time_features,
)
from predictor.services.aqi_calculator import calculate_cpcb_aqi_from_hourly_series
from predictor.services.forecast_service import (
    _build_external_forecast_series,
    get_location_environmental_bundle,
)
from predictor.services.geocoding_service import GeocodedLocation

IST = ZoneInfo('Asia/Kolkata')


def _sample_hourly_data(now: datetime):
    aq_hourly = []
    wx_hourly = []
    times = []
    for h in range(-95, 49):
        ts = now + timedelta(hours=h)
        times.append(ts.strftime('%Y-%m-%dT%H:00'))
        aq_hourly.append({
            'timestamp': ts,
            'time_iso': ts.isoformat(),
            'PM2.5': 75.0 + (h % 12),
            'PM10': 135.0 + (h % 15),
            'CO': 0.9,
            'NO2': 38.0,
            'SO2': 18.0,
            'O3': 55.0,
            'NH3': 10.0,
            'dust': 15.0,
            'provider_us_aqi': 160.0,
            'provider_eu_aqi': 68.0,
        })
        wx_hourly.append({
            'timestamp': ts,
            'time_iso': ts.isoformat(),
            'temperature_c': 21.0 + (h % 6),
            'humidity_pct': 60.0,
            'wind_speed_kmh': 5.0,
            'wind_direction_deg': 125.0,
            'pressure_hpa': 1006.0,
            'precipitation_mm': 0.0,
            'visibility_m': 4000.0,
        })
    return times, aq_hourly, wx_hourly


class PerformanceOptimizationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()

    def test_homepage_triggers_zero_external_api_and_zero_ml_calls(self):
        with patch('predictor.services.http_client.requests.get', side_effect=AssertionError('Network must not be called on /')), \
             patch('predictor.views.search_locations', side_effect=AssertionError('Geocoding must not be called on /')), \
             patch('predictor.views.get_location_environmental_bundle', side_effect=AssertionError('Bundle must not be called on /')), \
             patch('predictor.ml.inference.predictor.LocalMLForecaster.predict_from_hourly_history', side_effect=AssertionError('ML must not run on /')):
            resp = self.client.get(reverse('home'))

        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertIn('BreatheIQ', html)
        self.assertIn('id="home-city-input"', html)
        self.assertIn('Analyze AQI', html)
        # Non-chart page must not load Chart.js bundle
        self.assertNotIn('chart.umd.min.js', html)

    def test_chart_js_loaded_only_on_chart_pages(self):
        from predictor.tests.test_views_and_security import _fake_bundle

        geo = GeocodedLocation('Mathura', 'Uttar Pradesh', '', 'India', 'IN', 27.5035, 77.67215, None, 'Asia/Kolkata', 330511)
        with patch('predictor.views.search_locations', return_value=([geo], False)), \
             patch('predictor.views.get_location_environmental_bundle', return_value=_fake_bundle('Mathura')):
            for route_name in ('home', 'disease', 'model_insights', 'about', 'contact'):
                resp = self.client.get(reverse(route_name))
                self.assertNotIn('chart.umd.min.js', resp.content.decode('utf-8'), route_name)

            for route_name in ('predict', 'forecast', 'industrial', 'result'):
                resp = self.client.get(reverse(route_name))
                self.assertIn('chart.umd.min.js', resp.content.decode('utf-8'), route_name)

    def test_coordinate_fast_path_skips_redundant_geocoding(self):
        from predictor.tests.test_views_and_security import _fake_bundle

        with patch('predictor.views.search_locations', side_effect=AssertionError('Should skip geocoding when lat/lon valid')), \
             patch('predictor.views.get_location_environmental_bundle', return_value=_fake_bundle('Mathura')):
            resp = self.client.get(
                reverse('predict'),
                {'city': 'Mathura', 'lat': '27.5035', 'lon': '77.67215', 'state': 'Uttar Pradesh'},
            )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Mathura', resp.content.decode('utf-8'))

    def test_page_specific_bundle_flags(self):
        from predictor.tests.test_views_and_security import _fake_bundle

        seen_kwargs = {}

        def _capture_bundle(geo, **kwargs):
            seen_kwargs['last'] = kwargs
            return _fake_bundle(geo.name)

        with patch('predictor.views.get_location_environmental_bundle', side_effect=_capture_bundle):
            self.client.get(reverse('forecast'), {'city': 'Mathura', 'lat': '27.5035', 'lon': '77.67215'})
            self.assertFalse(seen_kwargs['last']['include_cpcb'])
            self.assertTrue(seen_kwargs['last']['include_local_ml'])

            self.client.get(reverse('disease'), {'city': 'Mathura', 'lat': '27.5035', 'lon': '77.67215'})
            self.assertFalse(seen_kwargs['last']['include_weather'])
            self.assertFalse(seen_kwargs['last']['include_cpcb'])
            self.assertFalse(seen_kwargs['last']['include_local_ml'])

            self.client.get(reverse('industrial'), {'city': 'Mathura', 'lat': '27.5035', 'lon': '77.67215'})
            self.assertFalse(seen_kwargs['last']['include_weather'])
            self.assertFalse(seen_kwargs['last']['include_external_forecast'])
            self.assertFalse(seen_kwargs['last']['include_local_ml'])

            self.client.get(reverse('result'), {'cities': 'Delhi,Mathura'})
            self.assertFalse(seen_kwargs['last']['include_weather'])
            self.assertFalse(seen_kwargs['last']['include_external_forecast'])
            self.assertFalse(seen_kwargs['last']['include_local_ml'])

    def test_cached_requests_and_single_flight_coalescing_avoid_duplicate_network_calls(self):
        now = datetime.now(IST).replace(minute=0, second=0, microsecond=0)
        times, _, _ = _sample_hourly_data(now)
        aq_payload = {
            'timezone': 'Asia/Kolkata',
            'current': {
                'time': times[95], 'pm2_5': 75.0, 'pm10': 135.0, 'carbon_monoxide': 900.0,
                'nitrogen_dioxide': 38.0, 'sulphur_dioxide': 18.0, 'ozone': 55.0, 'dust': 15.0,
                'us_aqi': 160, 'european_aqi': 68,
            },
            'hourly': {
                'time': times,
                'pm2_5': [75.0] * len(times),
                'pm10': [135.0] * len(times),
                'carbon_monoxide': [900.0] * len(times),
                'nitrogen_dioxide': [38.0] * len(times),
                'sulphur_dioxide': [18.0] * len(times),
                'ozone': [55.0] * len(times),
                'ammonia': [10.0] * len(times),
                'dust': [15.0] * len(times),
                'us_aqi': [160] * len(times),
                'european_aqi': [68] * len(times),
            },
        }
        wx_payload = {
            'timezone': 'Asia/Kolkata',
            'current': {'time': times[95], 'temperature_2m': 21.0, 'relative_humidity_2m': 60, 'wind_speed_10m': 5.0, 'wind_direction_10m': 125, 'surface_pressure': 1006.0, 'precipitation': 0.0},
            'hourly': {
                'time': times,
                'temperature_2m': [21.0] * len(times),
                'relative_humidity_2m': [60.0] * len(times),
                'wind_speed_kmh': [5.0] * len(times),
                'wind_speed_10m': [5.0] * len(times),
                'wind_direction_10m': [125.0] * len(times),
                'surface_pressure': [1006.0] * len(times),
                'precipitation': [0.0] * len(times),
                'visibility': [4000.0] * len(times),
            },
        }
        counts = {'aq': 0, 'wx': 0, 'cpcb': 0}
        lock = threading.Lock()

        def _fake_fetch(url, **kwargs):
            if 'air-quality-api' in url:
                time.sleep(0.05)
                with lock:
                    counts['aq'] += 1
                return aq_payload
            if 'api.open-meteo.com' in url:
                time.sleep(0.05)
                with lock:
                    counts['wx'] += 1
                return wx_payload
            if 'cpcb.gov.in' in url:
                with lock:
                    counts['cpcb'] += 1
                return {'country': []}
            return {}

        geo = GeocodedLocation('Mathura', 'Uttar Pradesh', '', 'India', 'IN', 27.5035, 77.67215, None, 'Asia/Kolkata', 330511)
        with patch('predictor.services.air_quality_service.fetch_json', side_effect=_fake_fetch), \
             patch('predictor.services.weather_service.fetch_json', side_effect=_fake_fetch):
            # Fire 3 concurrent requests on cold cache -> single-flight coalescing ensures 1 fetch per provider
            threads = [threading.Thread(target=get_location_environmental_bundle, args=(geo,)) for _ in range(3)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(counts, {'aq': 1, 'wx': 1, 'cpcb': 1})

            # Warm second wave hits cache with zero network calls
            b2 = get_location_environmental_bundle(geo)
            self.assertTrue(b2['has_data'])
            self.assertEqual(counts, {'aq': 1, 'wx': 1, 'cpcb': 1})

    def test_slow_optional_cpcb_does_not_block_and_enters_negative_cooldown(self):
        now = datetime.now(IST).replace(minute=0, second=0, microsecond=0)
        times, _, _ = _sample_hourly_data(now)
        aq_payload = {
            'timezone': 'Asia/Kolkata',
            'current': {'time': times[95], 'pm2_5': 80.0, 'pm10': 140.0, 'carbon_monoxide': 800.0, 'nitrogen_dioxide': 40.0, 'sulphur_dioxide': 15.0, 'ozone': 50.0, 'dust': 10.0, 'us_aqi': 160},
            'hourly': {
                'time': times,
                'pm2_5': [80.0] * len(times), 'pm10': [140.0] * len(times), 'carbon_monoxide': [800.0] * len(times),
                'nitrogen_dioxide': [40.0] * len(times), 'sulphur_dioxide': [15.0] * len(times), 'ozone': [50.0] * len(times),
                'ammonia': [10.0] * len(times), 'dust': [10.0] * len(times), 'us_aqi': [160] * len(times), 'european_aqi': [68] * len(times),
            },
        }
        cpcb_attempts = {'n': 0}

        def _fake_fetch(url, **kwargs):
            if 'cpcb.gov.in' in url:
                cpcb_attempts['n'] += 1
                time.sleep(2.5)
                raise RuntimeError('CPCB simulated hang')
            return aq_payload

        geo = GeocodedLocation('Mathura', 'Uttar Pradesh', '', 'India', 'IN', 27.5035, 77.67215, None, 'Asia/Kolkata', 330511)
        with patch('predictor.services.air_quality_service.fetch_json', side_effect=_fake_fetch):
            t0 = time.perf_counter()
            b1 = get_location_environmental_bundle(geo, include_weather=False, include_local_ml=False, deadline_seconds=0.8)
            elapsed1 = time.perf_counter() - t0
            self.assertTrue(b1['has_data'])
            self.assertIsNone(b1['air_quality']['cpcb_station'])
            # Must NOT wait 2.5s for hung optional CPCB thread shutdown
            self.assertLess(elapsed1, 1.5)
            self.assertEqual(cpcb_attempts['n'], 1)

            # Wait briefly for background CPCB error to set negative cooldown, then check next query skips network
            time.sleep(2.7)
            geo2 = GeocodedLocation('Delhi', 'Delhi', '', 'India', 'IN', 28.65195, 77.23149, None, 'Asia/Kolkata', 1000000)
            get_location_environmental_bundle(geo2, include_weather=False, include_local_ml=False, deadline_seconds=3.0)
            self.assertEqual(cpcb_attempts['n'], 1)

    def test_ml_optimization_preserves_numerical_predictions_and_forecast_sliding_window(self):
        forecaster = get_forecaster()
        if not forecaster.is_ready:
            self.skipTest('ML artifact missing')

        now = datetime(2026, 12, 22, 14, 0, tzinfo=IST)
        _, aq_hourly, wx_hourly = _sample_hourly_data(now)

        # Compare fast _build_external_forecast_series against full-prefix calculation
        ext_fast = _build_external_forecast_series(aq_hourly, wx_hourly, now, hours_ahead=24)
        self.assertEqual(len(ext_fast['points']), 24)
        for pt in ext_fast['points']:
            ts = datetime.fromisoformat(pt['time_iso'])
            ref_res = calculate_cpcb_aqi_from_hourly_series(
                [r for r in aq_hourly if r['timestamp'] <= ts], reference_time=ts
            )
            self.assertEqual(pt['cpcb_aqi'], ref_res.aqi)

        # Compare fast LocalMLForecaster predictions against un-trimmed reference frame calculation
        out_fast = forecaster.predict_from_hourly_history(
            city_name='Delhi', state='Delhi', latitude=28.65, longitude=77.23,
            aq_hourly=aq_hourly, wx_hourly=wx_hourly, issue_time=now,
        )
        self.assertTrue(out_fast['available'])

        df_m = pd.merge(
            pd.DataFrame([
                {'timestamp': r['timestamp'], 'pm2_5': r['PM2.5'], 'pm10': r['PM10'], 'co_mg_m3': r['CO'], 'no2': r['NO2'], 'so2': r['SO2'], 'o3': r['O3'], 'dust': r['dust']}
                for r in aq_hourly
            ]),
            pd.DataFrame([
                {'timestamp': r['timestamp'], 'temperature_c': r['temperature_c'], 'humidity_pct': r['humidity_pct'], 'wind_speed_kmh': r['wind_speed_kmh'], 'wind_direction_deg': r['wind_direction_deg'], 'pressure_hpa': r['pressure_hpa'], 'precipitation_mm': r['precipitation_mm']}
                for r in wx_hourly
            ]),
            on='timestamp', how='inner',
        ).sort_values('timestamp')
        df_m = df_m[df_m['timestamp'] <= pd.Timestamp(now)].copy()
        df_m['city'], df_m['state'], df_m['latitude'], df_m['longitude'] = 'Delhi', 'Delhi', np.float32(28.65), np.float32(77.23)
        df_cpcb = compute_rolling_cpcb_aqi(df_m)
        latest_ts = df_cpcb.dropna(subset=['cpcb_aqi'])['timestamp'].max()
        df_feat = build_issue_time_features(df_cpcb)

        for pred in out_fast['forecasts']:
            h = pred['horizon_hours']
            est = forecaster.bundle['models_by_horizon'][h]
            df_h = attach_horizon_calendar_and_target(df_feat, h, include_target=False)
            x_ref = df_h[df_h['timestamp'] == latest_ts][BASE_FEATURE_COLUMNS]
            ref_val = round(float(np.clip(est.predict(x_ref)[0], 0.0, 500.0)), 1)
            self.assertAlmostEqual(pred['predicted_aqi'], ref_val, places=1)
