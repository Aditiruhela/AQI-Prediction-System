import json
from django.core.management.base import BaseCommand

from predictor.ml.preprocessing.data_ingestion import validate_historical_dataset


class Command(BaseCommand):
    help = 'Validate ingested historical dataset schema, gaps, ranges, and CPCB target completeness.'

    def handle(self, *args, **options):
        report = validate_historical_dataset()
        self.stdout.write(json.dumps(report, indent=2))
