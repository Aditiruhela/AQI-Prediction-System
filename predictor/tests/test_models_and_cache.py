from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import IntegrityError
from django.test import TestCase
from django.utils.text import slugify

from predictor.models import AirQualityReading, DataSource, Location

IST = ZoneInfo('Asia/Kolkata')


class ModelPersistenceTests(TestCase):
    def test_location_and_duplicate_reading_constraint(self):
        src = DataSource.objects.create(
            code='open_meteo_aq',
            name='Open-Meteo AQ',
            source_type='regional_model',
        )
        loc = Location.objects.create(
            name='Mathura',
            slug=slugify('mathura-uttar-pradesh'),
            state='Uttar Pradesh',
            country='India',
            country_code='IN',
            latitude=27.5035,
            longitude=77.67215,
        )
        ts = datetime(2026, 12, 22, 14, 0, tzinfo=IST)
        AirQualityReading.objects.create(
            location=loc, source=src, observed_at=ts, pm25=54.8, cpcb_aqi=91.3
        )
        with self.assertRaises(IntegrityError):
            AirQualityReading.objects.create(
                location=loc, source=src, observed_at=ts, pm25=54.8, cpcb_aqi=91.3
            )
