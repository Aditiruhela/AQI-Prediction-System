from django.core.management.base import BaseCommand

from predictor.ml.preprocessing.data_ingestion import DEFAULT_INGEST_CITIES, ingest_multi_year_dataset


class Command(BaseCommand):
    help = 'Ingest multi-year hourly air quality & weather data from Open-Meteo (CAMS + ERA5) into Parquet.'

    def add_arguments(self, parser):
        parser.add_argument('--start-date', default='2023-01-01', help='ISO start date (YYYY-MM-DD)')
        parser.add_argument('--end-date', default=None, help='ISO end date (YYYY-MM-DD, optional)')
        parser.add_argument('--cities', default='', help='Comma-separated city names from featured list')

    def handle(self, *args, **options):
        cities = DEFAULT_INGEST_CITIES
        if options['cities'].strip():
            wanted = {c.strip().lower() for c in options['cities'].split(',') if c.strip()}
            cities = [c for c in DEFAULT_INGEST_CITIES if c['name'].lower() in wanted]
        self.stdout.write(f'Ingesting {len(cities)} cities from {options["start_date"]}...')
        path = ingest_multi_year_dataset(
            cities=cities,
            start_date=options['start_date'],
            end_date=options['end_date'],
        )
        self.stdout.write(self.style.SUCCESS(f'Historical dataset saved to {path}'))
