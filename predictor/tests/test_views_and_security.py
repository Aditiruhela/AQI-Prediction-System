import logging
import re
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from myproject.settings import SensitiveDataFilter
from predictor.models import ContactInquiry

IST = ZoneInfo('Asia/Kolkata')


def _fake_bundle(city_name='Delhi', aqi=165.0):
    now = datetime(2026, 12, 22, 14, 0, tzinfo=IST)
    return {
        'location': {
            'name': city_name,
            'state': 'Delhi',
            'district': '',
            'country': 'India',
            'country_code': 'IN',
            'latitude': 28.65,
            'longitude': 77.23,
            'elevation_m': 216.0,
            'timezone_name': 'Asia/Kolkata',
            'population': 1000000,
            'display_name': f'{city_name}, Delhi, India',
        },
        'air_quality': {
            'open_meteo': {
                'provider_name': 'Open-Meteo Air Quality (Mocked)',
                'provider_code': 'open_meteo_aq',
                'data_kind': 'Regional Atmospheric Model Estimate',
                'is_station_observation': False,
                'observed_at': now.isoformat(),
                'pollutants': {'PM2.5': 78.0, 'PM10': 140.0, 'NO2': 45.0, 'SO2': 18.0, 'CO': 0.9, 'O3': 65.0, 'NH3': None},
                'cpcb_aqi_result': {
                    'aqi': aqi,
                    'category': 'Moderately Polluted',
                    'color': '#f59e0b',
                    'badge_class': 'aqi-moderate',
                    'health_impact': 'May cause breathing discomfort to sensitive groups.',
                    'dominant_pollutant': 'PM2.5',
                    'is_official_compliant': True,
                    'calculation_mode': 'official_cpcb',
                    'warnings': [],
                },
                'us_aqi_result': {'aqi': 162, 'category': 'Unhealthy', 'color': '#ef4444'},
                'hourly': [],
            },
            'cpcb_station': None,
            'waqi_optional': None,
            'openweather_optional': None,
        },
        'weather': {
            'current': {
                'temperature_c': 22.0, 'humidity_pct': 60, 'wind_speed_kmh': 4.5,
                'wind_direction_deg': 120, 'pressure_hpa': 1005.0, 'precipitation_mm': 0.0, 'visibility_m': 4000,
            },
        },
        'recent_history': [
            {'label': '13:00', 'short_hour': '13:00', 'pm25': 76.0, 'pm10': 135.0, 'no2': 42.0, 'o3': 60.0},
            {'label': '14:00', 'short_hour': '14:00', 'pm25': 78.0, 'pm10': 140.0, 'no2': 45.0, 'o3': 65.0},
        ],
        'external_forecast': {
            'provider_name': 'Open-Meteo CAMS',
            'points': [
                {
                    'time_iso': (now + timedelta(hours=1)).isoformat(),
                    'label': '22 Dec 15:00', 'short_hour': '15:00',
                    'cpcb_aqi': 170.0, 'category': 'Moderately Polluted', 'color': '#f59e0b',
                    'us_aqi': 165, 'pm25': 80.0, 'pm10': 142.0, 'temperature_c': 23.0, 'wind_speed_kmh': 5.0,
                }
            ],
            'peak_period': {
                'label': '22 Dec 15:00', 'cpcb_aqi': 170.0, 'category': 'Moderately Polluted',
                'color': '#f59e0b', 'pm25': 80.0, 'wind_speed_kmh': 5.0,
            },
            'lower_exposure_period': {
                'label': '22 Dec 15:00', 'cpcb_aqi': 170.0, 'category': 'Moderately Polluted',
                'color': '#f59e0b', 'pm25': 80.0, 'wind_speed_kmh': 5.0,
            },
        },
        'local_ml_forecast': {
            'available': True,
            'version_tag': 'v2.0.0-test',
            'issued_at': now.isoformat(),
            'spatial_extrapolation': False,
            'inference_latency_ms': 4.2,
            'forecasts': [
                {
                    'horizon_hours': 1, 'target_time': (now + timedelta(hours=1)).isoformat(),
                    'predicted_aqi': 168.0, 'lower_bound': 155.0, 'upper_bound': 181.0,
                    'category': 'Moderately Polluted', 'color': '#f59e0b',
                    'algorithm': 'HistGradientBoosting', 'test_mae': 4.5,
                }
            ],
        },
        'is_stale': False,
        'errors': [],
        'has_data': True,
        'retrieved_at': now.isoformat(),
    }


class ViewsAndSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()

    def test_healthz_endpoint(self):
        resp = self.client.get(reverse('healthz'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['database'], 'ok')

    def test_all_routes_render_cleanly_and_no_broken_internal_links(self):
        from predictor.services.geocoding_service import GeocodedLocation
        geo = GeocodedLocation('Delhi', 'Delhi', '', 'India', 'IN', 28.65, 77.23, None, 'Asia/Kolkata', 1000)

        with patch('predictor.views.search_locations', return_value=([geo], False)), \
             patch('predictor.views.get_location_environmental_bundle', return_value=_fake_bundle()):
            for name in ('home', 'predict', 'forecast', 'disease', 'industrial', 'result', 'model_insights', 'about', 'contact'):
                resp = self.client.get(reverse(name))
                self.assertEqual(resp.status_code, 200, f'Route {name} failed')
                html = resp.content.decode('utf-8')
                self.assertIn('viewport', html)
                self.assertNotIn('>999<', html)
                # Verify internal nav links resolve cleanly
                for href in re.findall(r'href="(/[^"?#]*)"', html):
                    if href.startswith('/static/'):
                        continue
                    sub = self.client.get(href)
                    self.assertIn(sub.status_code, (200, 302), f'Broken link {href} on {name}')

    def test_privacy_health_form_not_persisted_in_db(self):
        from predictor.services.geocoding_service import GeocodedLocation
        geo = GeocodedLocation('Delhi', 'Delhi', '', 'India', 'IN', 28.65, 77.23, None, 'Asia/Kolkata', 1000)
        with patch('predictor.views.search_locations', return_value=([geo], False)), \
             patch('predictor.views.get_location_environmental_bundle', return_value=_fake_bundle()):
            resp = self.client.post(reverse('disease'), {
                'city': 'Delhi',
                'age_group': 'older_adult',
                'has_asthma': 'on',
                'smoking_status': 'never',
                'daily_outdoor_hours': '3',
                'industrial_working_hours': '0',
                'occupational_exposure': 'mixed',
                'activity_level': 'moderate',
                'symptoms': ['chest_pain'],
            })
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'Urgent Medical Attention Notice', resp.content)
        # Ensure ContactInquiry and all DB tables remain untouched by health form
        self.assertEqual(ContactInquiry.objects.count(), 0)

    def test_health_form_handles_missing_optional_inputs_and_privacy(self):
        from predictor.services.geocoding_service import GeocodedLocation
        geo = GeocodedLocation('Delhi', 'Delhi', '', 'India', 'IN', 28.65, 77.23, None, 'Asia/Kolkata', 1000)
        with patch('predictor.views.search_locations', return_value=([geo], False)), \
             patch('predictor.views.get_location_environmental_bundle', return_value=_fake_bundle()):
            resp = self.client.post(reverse('disease'), {'city': 'Delhi'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'Exposure Concern', resp.content)
        self.assertEqual(ContactInquiry.objects.count(), 0)

    def test_contact_post_and_csrf_enforcement(self):
        csrf_client = Client(enforce_csrf_checks=True)
        resp_no_csrf = csrf_client.post(reverse('contact'), {
            'name': 'Tester', 'email': 'test@example.com', 'message': 'Hello world'
        })
        self.assertEqual(resp_no_csrf.status_code, 403)

        resp_ok = self.client.post(reverse('contact'), {
            'name': 'Tester', 'email': 'test@example.com', 'subject': 'Feedback', 'message': 'Great dashboard!'
        })
        self.assertEqual(resp_ok.status_code, 302)
        self.assertEqual(ContactInquiry.objects.count(), 1)

    def test_sensitive_data_log_filter_redacts_tokens(self):
        flt = SensitiveDataFilter()
        rec = logging.LogRecord('predictor', logging.INFO, '', 0, 'GET https://api.waqi.info/?token=SECRET123&appid=KEY456', (), None)
        flt.filter(rec)
        self.assertNotIn('SECRET123', rec.msg)
        self.assertNotIn('KEY456', rec.msg)
        self.assertIn('[REDACTED]', rec.msg)

    def test_api_geocode_endpoint(self):
        from predictor.services.geocoding_service import GeocodedLocation
        geo = GeocodedLocation('Mathura', 'Uttar Pradesh', '', 'India', 'IN', 27.50, 77.67, None, 'Asia/Kolkata', 330511)
        with patch('predictor.views.search_locations', return_value=([geo], False)):
            resp = self.client.get(reverse('api_geocode'), {'q': 'Mathura'})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['results'][0]['name'], 'Mathura')

    def test_industrial_rejects_negative_manual_concentration(self):
        from predictor.services.geocoding_service import GeocodedLocation
        geo = GeocodedLocation('Delhi', 'Delhi', '', 'India', 'IN', 28.65, 77.23, None, 'Asia/Kolkata', 1000)
        with patch('predictor.views.search_locations', return_value=([geo], False)), \
             patch('predictor.views.get_location_environmental_bundle', return_value=_fake_bundle()):
            resp = self.client.post(reverse('industrial'), {
                'city': 'Delhi',
                'industry_type': 'Cement',
                'exposure_hours': '8',
                'pm25': '-15',
            })
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'cannot be negative', resp.content)

    def test_ambiguous_city_shows_disambiguation_and_invalid_city_graceful(self):
        from predictor.services.geocoding_service import GeocodedLocation
        g1 = GeocodedLocation('Mathura', 'Uttar Pradesh', '', 'India', 'IN', 27.50, 77.67, None, 'Asia/Kolkata', 330511)
        g2 = GeocodedLocation('Mathura', 'Assam', '', 'India', 'IN', 26.60, 92.80, None, 'Asia/Kolkata', 5000)
        with patch('predictor.views.search_locations', return_value=([g1, g2], False)), \
             patch('predictor.views.get_location_environmental_bundle', return_value=_fake_bundle('Mathura')):
            resp = self.client.get(reverse('predict'), {'city': 'Mathura'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'Assam', resp.content)

        with patch('predictor.views.search_locations', return_value=([], False)):
            resp_bad = self.client.get(reverse('predict'), {'city': 'InvalidCityXYZ999'})
        self.assertEqual(resp_bad.status_code, 200)
        self.assertIn(b'No matching location found', resp_bad.content)

    def test_api_geocode_rate_limit(self):
        from predictor.services.geocoding_service import GeocodedLocation
        geo = GeocodedLocation('Delhi', 'Delhi', '', 'India', 'IN', 28.65, 77.23, None, 'Asia/Kolkata', 1000)
        with patch('predictor.views.search_locations', return_value=([geo], False)), \
             self.settings(RATE_LIMIT_PER_MINUTE=10):
            for _ in range(90):
                resp = self.client.get(reverse('api_geocode'), {'q': 'Delhi'})
            resp_limited = self.client.get(reverse('api_geocode'), {'q': 'Delhi'})
        self.assertEqual(resp_limited.status_code, 429)

    def test_production_secret_key_validation(self):
        import subprocess
        import sys
        import os
        env = dict(os.environ)
        env['DEBUG'] = 'False'
        env['DJANGO_SECRET_KEY'] = 'django-insecure-short'
        proc = subprocess.run(
            [sys.executable, 'manage.py', 'check'],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('DJANGO_SECRET_KEY', proc.stderr + proc.stdout)
