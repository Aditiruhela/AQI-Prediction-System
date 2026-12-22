from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from predictor.services.air_quality_service import (
    fetch_nearest_cpcb_station,
    fetch_open_meteo_air_quality,
    fetch_optional_openweather_pollution,
    fetch_optional_waqi_station,
)
from predictor.services.cache_service import get_cached_with_stale
from predictor.services.geocoding_service import search_locations
from predictor.services.http_client import ExternalServiceError, fetch_json

IST = ZoneInfo('Asia/Kolkata')


class ExternalServiceTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_city_search_and_ambiguity_handling(self):
        mock_payload = {
            'results': [
                {'name': 'Mathura', 'admin1': 'Uttar Pradesh', 'country': 'India', 'country_code': 'IN',
                 'latitude': 27.5035, 'longitude': 77.67215, 'population': 330511, 'timezone': 'Asia/Kolkata'},
                {'name': 'Mathura', 'admin1': 'Assam', 'country': 'India', 'country_code': 'IN',
                 'latitude': 26.6, 'longitude': 92.8, 'population': 5000, 'timezone': 'Asia/Kolkata'},
            ]
        }
        with patch('predictor.services.geocoding_service.fetch_json', return_value=mock_payload):
            matches, stale = search_locations('Mathura')
        self.assertFalse(stale)
        self.assertEqual(len(matches), 2)
        self.assertEqual(matches[0].state, 'Uttar Pradesh')

    def test_exact_name_match_beats_higher_population_fuzzy_match(self):
        mock_payload = {
            'results': [
                {'name': 'Madurai', 'admin1': 'Tamil Nadu', 'country': 'India', 'country_code': 'IN',
                 'latitude': 9.919, 'longitude': 78.119, 'population': 905649, 'timezone': 'Asia/Kolkata'},
                {'name': 'Mathura', 'admin1': 'Uttar Pradesh', 'country': 'India', 'country_code': 'IN',
                 'latitude': 27.5035, 'longitude': 77.67215, 'population': 330511, 'timezone': 'Asia/Kolkata'},
            ]
        }
        with patch('predictor.services.geocoding_service.fetch_json', return_value=mock_payload):
            matches, _ = search_locations('Mathura')
        self.assertEqual(matches[0].name, 'Mathura')
        self.assertEqual(matches[0].state, 'Uttar Pradesh')

    def test_invalid_city_query_returns_empty(self):
        with patch('predictor.services.geocoding_service.fetch_json', return_value={}):
            matches, _ = search_locations('XyzNonExistentCity123')
        self.assertEqual(matches, [])
        matches_short, _ = search_locations('a')
        self.assertEqual(matches_short, [])

    @override_settings(WAQI_API_KEY='', OPENWEATHER_API_KEY='')
    def test_missing_paid_api_keys_skip_gracefully(self):
        self.assertIsNone(fetch_optional_waqi_station(28.65, 77.23))
        self.assertIsNone(fetch_optional_openweather_pollution(28.65, 77.23))

    def test_http_timeout_and_rate_limit_retries(self):
        with patch('predictor.services.http_client.requests.get', side_effect=requests.Timeout('timeout')):
            with self.assertRaises(ExternalServiceError) as ctx:
                fetch_json('https://example.com/api', provider='TestAPI', max_retries=1, backoff_base=0.01)
            self.assertIn('timed out', str(ctx.exception))

        rate_resp = MagicMock(status_code=429, ok=False)
        with patch('predictor.services.http_client.requests.get', return_value=rate_resp):
            with self.assertRaises(ExternalServiceError) as ctx429:
                fetch_json('https://example.com/api', provider='TestAPI', max_retries=1, backoff_base=0.01)
            self.assertEqual(ctx429.exception.status_code, 429)

    def test_malformed_json_response_rejected(self):
        bad_resp = MagicMock(status_code=200, ok=True)
        bad_resp.json.side_effect = ValueError('bad json')
        with patch('predictor.services.http_client.requests.get', return_value=bad_resp):
            with self.assertRaises(ExternalServiceError):
                fetch_json('https://example.com/api', provider='TestAPI', max_retries=0)

    def test_cache_expiry_and_stale_fallback(self):
        calls = {'n': 0}

        def _fetcher():
            calls['n'] += 1
            if calls['n'] == 1:
                return {'val': 42}
            raise ExternalServiceError('Test', 'upstream down')

        val1, stale1, _ = get_cached_with_stale('k1', _fetcher, fresh_ttl=1, stale_ttl=60)
        self.assertEqual(val1, {'val': 42})
        self.assertFalse(stale1)

        # Simulate fresh key expiration while stale key survives
        cache.delete('k1')
        val2, stale2, _ = get_cached_with_stale('k1', _fetcher, fresh_ttl=1, stale_ttl=60)
        self.assertEqual(val2, {'val': 42})
        self.assertTrue(stale2)

    def test_open_meteo_missing_pollutants_and_co_conversion(self):
        now = datetime.now(IST).replace(minute=0, second=0, microsecond=0)
        times = [(now - timedelta(hours=23 - i)).strftime('%Y-%m-%dT%H:00') for i in range(24)]
        payload = {
            'timezone': 'Asia/Kolkata',
            'current': {
                'time': times[-1],
                'pm2_5': 55.0,
                'pm10': None,  # missing pollutant
                'carbon_monoxide': 1000.0,  # 1.0 mg/m3
                'nitrogen_dioxide': 35.0,
                'sulphur_dioxide': 15.0,
                'ozone': 45.0,
                'us_aqi': 149,
                'european_aqi': 65,
            },
            'hourly': {
                'time': times,
                'pm2_5': [55.0] * 24,
                'pm10': [None] * 24,
                'carbon_monoxide': [1000.0] * 24,
                'nitrogen_dioxide': [35.0] * 24,
                'sulphur_dioxide': [15.0] * 24,
                'ozone': [45.0] * 24,
                'us_aqi': [149] * 24,
                'european_aqi': [65] * 24,
            },
        }
        with patch('predictor.services.air_quality_service.fetch_json', return_value=payload):
            res = fetch_open_meteo_air_quality(28.65, 77.23)
        self.assertAlmostEqual(res['pollutants']['CO'], 1.0, places=3)
        self.assertIsNone(res['pollutants']['PM10'])
        self.assertTrue(res['cpcb_aqi_result']['is_official_compliant'])

    def test_cpcb_feed_parsing_and_stale_detection(self):
        old_ts = (datetime.now(IST) - timedelta(hours=10)).strftime('%d-%m-%Y %H:%M:%S')
        feed = {
            'country': [{
                'stateId': 'Uttar Pradesh',
                'citiesInState': [{
                    'cityId': 'Mathura',
                    'stationsInCity': [{
                        'siteId': 'site_test',
                        'stationName': 'Test Station - UPPCB',
                        'latitude': 27.50,
                        'longitude': 77.67,
                        'lastUpdate': old_ts,
                        'airQualityIndexValue': '180',
                        'predominantParameter': 'PM2.5',
                        'pollutants': [{'indexId': 'PM2.5', 'avg': '180', 'Hourly_sub_index': '160'}],
                    }],
                }],
            }]
        }
        with patch('predictor.services.air_quality_service.fetch_json', return_value=feed):
            st = fetch_nearest_cpcb_station(27.5035, 77.6721)
        self.assertIsNotNone(st)
        self.assertEqual(st['official_cpcb_aqi'], 180.0)
        self.assertTrue(st['is_stale'])
