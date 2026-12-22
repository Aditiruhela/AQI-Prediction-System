import json
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from predictor.models import DataSource, HealthReference
from predictor.services.geocoding_service import FEATURED_INDIAN_CITIES, GeocodedLocation, get_or_create_location_model


class Command(BaseCommand):
    help = 'Seed DataSource metadata, featured Indian locations, and HealthReference knowledge base.'

    def handle(self, *args, **options):
        kb_path = Path(settings.REFERENCE_DATA_DIR) / 'health_knowledge_base.json'
        kb = json.loads(kb_path.read_text(encoding='utf-8'))
        rev_date = date.fromisoformat(kb.get('reviewed_date', '2026-12-22'))

        with transaction.atomic():
            sources = [
                (
                    'open_meteo_aq',
                    'Open-Meteo Air Quality API (CAMS)',
                    'regional_model',
                    'https://air-quality-api.open-meteo.com/v1/air-quality',
                    'Copernicus Atmosphere Monitoring Service (CAMS) via Open-Meteo (CC-BY 4.0).',
                ),
                (
                    'open_meteo_wx',
                    'Open-Meteo Weather API',
                    'external_forecast',
                    'https://api.open-meteo.com/v1/forecast',
                    'Open-Meteo NWP & ERA5 weather services (CC-BY 4.0).',
                ),
                (
                    'cpcb_caaqms',
                    'CPCB CAAQMS Station Network',
                    'station_observation',
                    'https://airquality.cpcb.gov.in/',
                    'Central Pollution Control Board (CPCB) India Continuous Ambient Air Quality Monitoring Stations.',
                ),
                (
                    'local_ml',
                    'BreatheIQ Local ML Forecaster',
                    'local_ml_forecast',
                    '',
                    'Locally trained chronological multi-horizon regression models.',
                ),
            ]
            for code, name, stype, url, attr in sources:
                DataSource.objects.update_or_create(
                    code=code,
                    defaults={
                        'name': name,
                        'source_type': stype,
                        'base_url': url,
                        'attribution': attr,
                    },
                )

            for city in FEATURED_INDIAN_CITIES:
                geo = GeocodedLocation(
                    name=city['name'],
                    state=city['state'],
                    district='',
                    country='India',
                    country_code='IN',
                    latitude=city['lat'],
                    longitude=city['lon'],
                    elevation_m=None,
                    timezone_name='Asia/Kolkata',
                    population=None,
                )
                loc = get_or_create_location_model(geo)
                if not loc.is_featured:
                    loc.is_featured = True
                    loc.save(update_fields=['is_featured'])

            for band in kb.get('aqi_band_guidance', []):
                HealthReference.objects.update_or_create(
                    rule_id=band['rule_id'],
                    defaults={
                        'pollutant': 'OVERALL_AQI',
                        'standard': band['standard'],
                        'category_or_threshold': band['category'],
                        'sensitive_groups': band.get('sensitive_groups', []),
                        'health_effects': ' '.join(band.get('acute_concerns', [])),
                        'precautions': band.get('chronic_notes', []),
                        'source_name': band['source_name'],
                        'source_url': band['source_url'],
                        'reviewed_date': rev_date,
                    },
                )

            for poll, pdata in kb.get('pollutant_rules', {}).items():
                HealthReference.objects.update_or_create(
                    rule_id=pdata['rule_id'],
                    defaults={
                        'pollutant': poll,
                        'standard': 'WHO_CPCB',
                        'category_or_threshold': f'WHO 24h/8h: {pdata.get("who_24h_guideline", pdata.get("who_8h_guideline", "N/A"))}',
                        'sensitive_groups': ['respiratory', 'cardiovascular', 'children', 'older_adults'],
                        'health_effects': pdata['acute_effects'],
                        'precautions': pdata.get('primary_precautions', []),
                        'source_name': pdata['source_name'],
                        'source_url': pdata['source_url'],
                        'reviewed_date': rev_date,
                    },
                )

        self.stdout.write(self.style.SUCCESS('Reference data seeded successfully.'))
