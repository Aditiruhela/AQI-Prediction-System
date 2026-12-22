"""Django admin registrations for BreatheIQ operational tables."""

from django.contrib import admin

from predictor.models import (
    AQIForecast,
    AirQualityReading,
    ContactInquiry,
    DataSource,
    HealthReference,
    Location,
    ModelEvaluation,
    ModelVersion,
    MonitoringStation,
    WeatherReading,
)


@admin.register(DataSource)
class DataSourceAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'source_type', 'updated_at')
    search_fields = ('code', 'name')


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ('name', 'state', 'country_code', 'latitude', 'longitude', 'is_featured')
    list_filter = ('country_code', 'is_featured')
    search_fields = ('name', 'state', 'district')


@admin.register(MonitoringStation)
class MonitoringStationAdmin(admin.ModelAdmin):
    list_display = ('station_code', 'name', 'city', 'state', 'provider', 'is_active', 'last_seen_at')
    list_filter = ('state', 'is_active', 'provider')
    search_fields = ('station_code', 'name', 'city')


@admin.register(AirQualityReading)
class AirQualityReadingAdmin(admin.ModelAdmin):
    list_display = ('location', 'source', 'reading_type', 'observed_at', 'cpcb_aqi', 'cpcb_category', 'cpcb_is_official')
    list_filter = ('reading_type', 'cpcb_is_official', 'source')
    search_fields = ('location__name',)


@admin.register(WeatherReading)
class WeatherReadingAdmin(admin.ModelAdmin):
    list_display = ('location', 'source', 'observed_at', 'temperature_c', 'humidity_pct', 'wind_speed_kmh')
    list_filter = ('source',)


@admin.register(ModelVersion)
class ModelVersionAdmin(admin.ModelAdmin):
    list_display = ('version_tag', 'algorithm', 'target_name', 'is_active', 'trained_at')
    list_filter = ('is_active', 'algorithm')


@admin.register(ModelEvaluation)
class ModelEvaluationAdmin(admin.ModelAdmin):
    list_display = ('model_version', 'horizon_hours', 'split_name', 'city_scope', 'mae', 'rmse', 'r2')
    list_filter = ('split_name', 'horizon_hours', 'city_scope')


@admin.register(AQIForecast)
class AQIForecastAdmin(admin.ModelAdmin):
    list_display = ('location', 'source', 'issued_at', 'target_time', 'horizon_hours', 'predicted_aqi', 'category')
    list_filter = ('source', 'horizon_hours', 'aqi_standard')


@admin.register(HealthReference)
class HealthReferenceAdmin(admin.ModelAdmin):
    list_display = ('rule_id', 'pollutant', 'standard', 'category_or_threshold', 'source_name', 'reviewed_date')
    list_filter = ('pollutant', 'standard')


@admin.register(ContactInquiry)
class ContactInquiryAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'subject', 'created_at')
    readonly_fields = ('created_at',)
