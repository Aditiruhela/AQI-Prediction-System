import json
from django.core.management.base import BaseCommand

from predictor.ml.inference.predictor import get_forecaster
from predictor.services.air_quality_service import fetch_open_meteo_air_quality
from predictor.services.geocoding_service import resolve_location
from predictor.services.weather_service import fetch_weather_data


class Command(BaseCommand):
    help = 'Generate live multi-horizon local ML AQI forecasts for a city.'

    def add_arguments(self, parser):
        parser.add_argument('city', nargs='?', default='Delhi')

    def handle(self, *args, **options):
        loc = resolve_location(options['city'])
        if not loc:
            self.stderr.write(f'Could not geocode city: {options["city"]}')
            return
        aq = fetch_open_meteo_air_quality(loc.latitude, loc.longitude, past_days=4, forecast_days=3)
        wx = fetch_weather_data(loc.latitude, loc.longitude, past_days=4, forecast_days=3)
        forecaster = get_forecaster()
        res = forecaster.predict_from_hourly_history(
            city_name=loc.name,
            state=loc.state,
            latitude=loc.latitude,
            longitude=loc.longitude,
            aq_hourly=aq['hourly'],
            wx_hourly=wx['hourly'],
        )
        self.stdout.write(json.dumps(res, indent=2))
