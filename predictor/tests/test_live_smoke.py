"""
Opt-in live API smoke test (skipped during offline unit runs unless LIVE_API_SMOKE=1).
Verifies real connectivity to Open-Meteo & CPCB for Mathura, Delhi, Mumbai, Lucknow, Kanpur, Jaipur.
"""

import os
import unittest

from django.test import SimpleTestCase

from predictor.services.forecast_service import get_location_environmental_bundle
from predictor.services.geocoding_service import resolve_location


@unittest.skipUnless(
    os.getenv('LIVE_API_SMOKE') == '1',
    'Set LIVE_API_SMOKE=1 to run live external API smoke tests.',
)
class LiveAPISmokeTests(SimpleTestCase):
    TARGET_CITIES = ('Mathura', 'Delhi', 'Mumbai', 'Lucknow', 'Kanpur', 'Jaipur')

    def test_live_cities_connectivity(self):
        for city in self.TARGET_CITIES:
            geo = resolve_location(city)
            self.assertIsNotNone(geo, f'Failed to geocode {city}')
            bundle = get_location_environmental_bundle(geo)
            self.assertTrue(bundle['has_data'], f'No environmental data for {city}')
            om = bundle['air_quality']['open_meteo']
            self.assertIsNotNone(om, f'Open-Meteo missing for {city}')
            self.assertIsNotNone(om['cpcb_aqi_result']['aqi'], f'CPCB AQI missing for {city}')
