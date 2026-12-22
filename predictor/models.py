"""Database models for BreatheIQ environmental monitoring, forecasting, and model governance."""

from django.db import models
from django.utils import timezone


class DataSource(models.Model):
    """Tracks external APIs, monitoring networks, and local ML pipelines."""

    SOURCE_TYPES = [
        ('station_observation', 'Monitoring Station Observation'),
        ('regional_model', 'Regional Atmospheric Model Estimate'),
        ('external_forecast', 'External Provider Forecast'),
        ('local_ml_forecast', 'Locally Trained ML Forecast'),
        ('reference', 'Authoritative Reference'),
    ]

    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=150)
    source_type = models.CharField(max_length=32, choices=SOURCE_TYPES)
    base_url = models.URLField(blank=True)
    attribution = models.TextField(blank=True)
    license_info = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self) -> str:
        return f'{self.name} ({self.code})'


class Location(models.Model):
    """Geocoded city, district, or locality tracked by BreatheIQ."""

    name = models.CharField(max_length=150, db_index=True)
    slug = models.SlugField(max_length=180, unique=True)
    state = models.CharField(max_length=120, blank=True)
    district = models.CharField(max_length=120, blank=True)
    country = models.CharField(max_length=100, default='India')
    country_code = models.CharField(max_length=4, default='IN', db_index=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    elevation_m = models.FloatField(null=True, blank=True)
    timezone_name = models.CharField(max_length=64, default='Asia/Kolkata')
    population = models.IntegerField(null=True, blank=True)
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        indexes = [
            models.Index(fields=['name', 'country_code']),
            models.Index(fields=['latitude', 'longitude']),
        ]

    def __str__(self) -> str:
        parts = [self.name]
        if self.state:
            parts.append(self.state)
        if self.country:
            parts.append(self.country)
        return ', '.join(parts)


class MonitoringStation(models.Model):
    """Ground-level regulatory monitoring station (e.g., CPCB CAAQMS)."""

    location = models.ForeignKey(
        Location, null=True, blank=True, on_delete=models.SET_NULL, related_name='stations'
    )
    station_code = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=255)
    city = models.CharField(max_length=120, db_index=True)
    state = models.CharField(max_length=120, blank=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    provider = models.ForeignKey(DataSource, on_delete=models.PROTECT)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['city', 'name']
        indexes = [
            models.Index(fields=['latitude', 'longitude']),
        ]

    def __str__(self) -> str:
        return f'{self.name} ({self.city})'


class AirQualityReading(models.Model):
    """Time-stamped pollutant and AQI record (observation, reanalysis, or model estimate)."""

    READING_TYPES = [
        ('observation', 'Ground Station Observation'),
        ('reanalysis', 'Historical Model Reanalysis'),
        ('model_estimate', 'Regional Model Estimate'),
    ]

    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name='aq_readings')
    station = models.ForeignKey(
        MonitoringStation, null=True, blank=True, on_delete=models.SET_NULL, related_name='readings'
    )
    station_code_key = models.CharField(max_length=80, default='', blank=True)
    source = models.ForeignKey(DataSource, on_delete=models.PROTECT)
    observed_at = models.DateTimeField(db_index=True)
    reading_type = models.CharField(max_length=24, choices=READING_TYPES, default='model_estimate')

    # Standardized units: ug/m3 for particulates/gases except co_mg_m3 in mg/m3
    pm25 = models.FloatField(null=True, blank=True)
    pm10 = models.FloatField(null=True, blank=True)
    no2 = models.FloatField(null=True, blank=True)
    so2 = models.FloatField(null=True, blank=True)
    co_mg_m3 = models.FloatField(null=True, blank=True)
    o3 = models.FloatField(null=True, blank=True)
    nh3 = models.FloatField(null=True, blank=True)

    cpcb_aqi = models.FloatField(null=True, blank=True)
    cpcb_category = models.CharField(max_length=40, blank=True)
    cpcb_is_official = models.BooleanField(default=False)
    us_aqi = models.FloatField(null=True, blank=True)
    us_category = models.CharField(max_length=50, blank=True)
    dominant_pollutant = models.CharField(max_length=24, blank=True)
    raw_metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-observed_at']
        constraints = [
            models.UniqueConstraint(
                fields=['location', 'source', 'observed_at', 'station_code_key'],
                name='uniq_aq_reading_loc_src_time_station',
            )
        ]
        indexes = [
            models.Index(fields=['location', '-observed_at']),
            models.Index(fields=['reading_type', '-observed_at']),
        ]

    def __str__(self) -> str:
        return f'{self.location.name} @ {self.observed_at.isoformat()} (CPCB={self.cpcb_aqi})'


class WeatherReading(models.Model):
    """Meteorological observations/reanalysis linked to a location and timestamp."""

    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name='weather_readings')
    source = models.ForeignKey(DataSource, on_delete=models.PROTECT)
    observed_at = models.DateTimeField(db_index=True)

    temperature_c = models.FloatField(null=True, blank=True)
    humidity_pct = models.FloatField(null=True, blank=True)
    wind_speed_kmh = models.FloatField(null=True, blank=True)
    wind_direction_deg = models.FloatField(null=True, blank=True)
    pressure_hpa = models.FloatField(null=True, blank=True)
    precipitation_mm = models.FloatField(null=True, blank=True)
    visibility_m = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ['-observed_at']
        constraints = [
            models.UniqueConstraint(
                fields=['location', 'source', 'observed_at'],
                name='uniq_wx_reading_loc_src_time',
            )
        ]
        indexes = [
            models.Index(fields=['location', '-observed_at']),
        ]

    def __str__(self) -> str:
        return f'{self.location.name} weather @ {self.observed_at.isoformat()}'


class ModelVersion(models.Model):
    """Tracks trained local ML forecasting models, schemas, and provenance."""

    version_tag = models.CharField(max_length=80, unique=True)
    algorithm = models.CharField(max_length=80)
    target_name = models.CharField(max_length=50, default='cpcb_aqi')
    horizons_hours = models.JSONField(default=list)
    feature_schema = models.JSONField(default=list)
    dataset_coverage = models.JSONField(default=dict)
    artifact_path = models.CharField(max_length=255)
    library_versions = models.JSONField(default=dict)
    known_limitations = models.TextField(blank=True)
    is_active = models.BooleanField(default=False, db_index=True)
    trained_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-trained_at']

    def __str__(self) -> str:
        return f'{self.version_tag} ({self.algorithm})'


class ModelEvaluation(models.Model):
    """Stores out-of-sample walk-forward / test metrics per horizon and city."""

    model_version = models.ForeignKey(
        ModelVersion, on_delete=models.CASCADE, related_name='evaluations'
    )
    horizon_hours = models.IntegerField()
    split_name = models.CharField(max_length=32, default='test')
    city_scope = models.CharField(max_length=80, default='ALL')
    category_scope = models.CharField(max_length=40, default='ALL')
    mae = models.FloatField()
    rmse = models.FloatField()
    r2 = models.FloatField()
    persistence_mae = models.FloatField(null=True, blank=True)
    seasonal_naive_mae = models.FloatField(null=True, blank=True)
    skill_vs_persistence_pct = models.FloatField(null=True, blank=True)
    residual_q10 = models.FloatField(null=True, blank=True)
    residual_q90 = models.FloatField(null=True, blank=True)
    sample_count = models.IntegerField(default=0)
    inference_latency_ms = models.FloatField(null=True, blank=True)
    evaluated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['horizon_hours', 'city_scope']
        indexes = [
            models.Index(fields=['model_version', 'horizon_hours', 'city_scope']),
        ]

    def __str__(self) -> str:
        return f'{self.model_version.version_tag} +{self.horizon_hours}h [{self.city_scope}] MAE={self.mae:.2f}'


class AQIForecast(models.Model):
    """Persisted multi-horizon forecast points (both external provider & local ML)."""

    location = models.ForeignKey(Location, on_delete=models.CASCADE, related_name='forecasts')
    source = models.ForeignKey(DataSource, on_delete=models.PROTECT)
    model_version = models.ForeignKey(
        ModelVersion, null=True, blank=True, on_delete=models.SET_NULL
    )
    issued_at = models.DateTimeField(db_index=True)
    target_time = models.DateTimeField(db_index=True)
    horizon_hours = models.IntegerField()
    predicted_aqi = models.FloatField()
    aqi_standard = models.CharField(max_length=32, default='CPCB_NAQI')
    category = models.CharField(max_length=40)
    lower_bound = models.FloatField(null=True, blank=True)
    upper_bound = models.FloatField(null=True, blank=True)
    predicted_pm25 = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ['target_time']
        constraints = [
            models.UniqueConstraint(
                fields=['location', 'source', 'issued_at', 'target_time', 'horizon_hours'],
                name='uniq_forecast_loc_src_issued_target_h',
            )
        ]
        indexes = [
            models.Index(fields=['location', 'source', '-issued_at']),
        ]

    def __str__(self) -> str:
        return f'{self.location.name} +{self.horizon_hours}h -> {self.predicted_aqi:.1f} ({self.source.code})'


class HealthReference(models.Model):
    """Versioned reference entry for evidence-based pollutant health guidance."""

    rule_id = models.CharField(max_length=64, unique=True)
    pollutant = models.CharField(max_length=32, db_index=True)
    standard = models.CharField(max_length=32)
    category_or_threshold = models.CharField(max_length=80)
    sensitive_groups = models.JSONField(default=list)
    health_effects = models.TextField()
    precautions = models.JSONField(default=list)
    source_name = models.CharField(max_length=150)
    source_url = models.URLField(max_length=300)
    reviewed_date = models.DateField()

    class Meta:
        ordering = ['pollutant', 'rule_id']

    def __str__(self) -> str:
        return f'{self.rule_id} ({self.pollutant})'


class ContactInquiry(models.Model):
    """Non-medical feedback/support contact messages submitted via /contact/."""

    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=200, blank=True)
    message = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.name} - {self.subject or "Support Inquiry"}'
