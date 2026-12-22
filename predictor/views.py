"""
Lightweight Django views for BreatheIQ.

All environmental API integration, AQI computation, ML forecasting,
health risk logic, and industrial exposure analysis are delegated to predictor/services/.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.db import connection
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from predictor.forms import CitySearchForm, ContactForm, HealthAssessmentForm, IndustrialAnalysisForm
from predictor.models import ContactInquiry
from predictor.services.cache_service import make_cache_key, rate_limit
from predictor.services.forecast_service import get_location_environmental_bundle
from predictor.services.geocoding_service import (
    FEATURED_INDIAN_CITIES,
    GeocodedLocation,
    is_valid_coordinates,
    match_featured_city,
    resolve_location,
    search_locations,
)
from predictor.services.health_risk_service import assess_personalized_health_risk
from predictor.services.industrial_analysis_service import (
    analyze_industrial_exposure,
    get_industry_choices,
)

logger = logging.getLogger(__name__)


def _resolve_city_from_request(
    request: HttpRequest,
    default_city: str = 'Delhi',
) -> tuple[GeocodedLocation | None, list[GeocodedLocation], str]:
    """Extract city query / disambiguated coordinates from GET or POST without redundant geocoding."""
    params = request.POST if request.method == 'POST' else request.GET
    city_query = (params.get('city') or default_city).strip()
    lat_raw = params.get('lat')
    lon_raw = params.get('lon')
    state = (params.get('state') or '').strip()

    lat = lon = None
    if lat_raw and lon_raw:
        try:
            cand_lat = float(lat_raw)
            cand_lon = float(lon_raw)
            if is_valid_coordinates(cand_lat, cand_lon):
                lat, lon = cand_lat, cand_lon
        except ValueError:
            lat = lon = None

    # Skip remote geocoding when valid disambiguated coordinates were already supplied
    if lat is not None and lon is not None and city_query:
        resolved = resolve_location(city_query, latitude=lat, longitude=lon, state=state)
        if resolved is not None:
            return resolved, [], ''

    candidates: list[GeocodedLocation] = []
    error_msg = ''
    try:
        candidates, _ = search_locations(city_query, count=6, prefer_india=True)
    except Exception as exc:
        logger.warning('Location search failed for %s: %s', city_query, exc)
        error_msg = 'Location search service is temporarily unreachable.'

    resolved: GeocodedLocation | None = None
    if candidates:
        if state:
            for c in candidates:
                if c.state.lower() == state.lower():
                    resolved = c
                    break
        if resolved is None:
            resolved = candidates[0]
    else:
        resolved = match_featured_city(city_query, state=state)

    if resolved is None and not error_msg:
        error_msg = f'No matching location found for "{city_query}". Try another city or district name.'

    return resolved, candidates, error_msg


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    """Lightweight readiness/health check endpoint (no external network calls)."""
    from predictor.ml.inference.predictor import get_forecaster

    db_ok = True
    try:
        connection.ensure_connection()
    except Exception:
        db_ok = False

    forecaster = get_forecaster()
    status_code = 200 if db_ok else 503
    return JsonResponse(
        {
            'status': 'ok' if db_ok else 'degraded',
            'database': 'ok' if db_ok else 'error',
            'ml_model_loaded': forecaster.is_ready,
            'ml_version': (forecaster.get_metadata() or {}).get('version_tag'),
            'timestamp_ist': timezone.localtime(timezone.now()).isoformat(),
        },
        status=status_code,
    )


@require_GET
@rate_limit('geocode', limit=90, window_seconds=60)
def api_geocode(request: HttpRequest) -> JsonResponse:
    """JSON autocomplete endpoint for dynamic city and district search."""
    q = (request.GET.get('q') or '').strip()
    if len(q) < 2:
        return JsonResponse({'results': []})
    if len(q) > 100:
        return JsonResponse({'error': 'Query too long.', 'results': []}, status=400)
    try:
        matches, is_stale = search_locations(q, count=8, prefer_india=True)
        return JsonResponse({
            'results': [m.to_dict() for m in matches],
            'is_stale': is_stale,
        })
    except Exception as exc:
        logger.warning('Geocode API failed: %s', exc)
        return JsonResponse(
            {'error': 'Unable to reach geocoding provider right now.', 'results': []},
            status=503,
        )


@require_GET
@rate_limit('home', limit=90, window_seconds=60)
def home(request: HttpRequest) -> HttpResponse:
    """Render static landing search experience without triggering external API or ML calls."""
    return render(
        request,
        'predictor/home.html',
        {
            'featured_cities': FEATURED_INDIAN_CITIES,
        },
    )


@require_http_methods(['GET', 'POST'])
@rate_limit('predict', limit=60, window_seconds=60)
def predict(request: HttpRequest) -> HttpResponse:
    """Live AQI & Weather Dashboard for any geocoded city."""
    form = CitySearchForm(request.POST or request.GET or None)
    city_query = (
        (request.POST.get('city') or request.GET.get('city') or 'Delhi').strip()
    )
    geo, candidates, error_msg = _resolve_city_from_request(request, default_city=city_query)

    bundle = None
    if geo:
        bundle = get_location_environmental_bundle(
            geo,
            include_weather=True,
            include_cpcb=True,
            include_optional_providers=True,
            include_external_forecast=True,
            include_local_ml=True,
        )
        if not bundle.get('has_data') and bundle.get('errors'):
            error_msg = ' '.join(bundle['errors'])

    return render(
        request,
        'predictor/predict.html',
        {
            'form': form,
            'city_query': city_query,
            'geo': geo,
            'candidates': candidates[1:5] if len(candidates) > 1 else [],
            'bundle': bundle,
            'error_msg': error_msg,
            'featured_cities': FEATURED_INDIAN_CITIES,
        },
    )


@require_http_methods(['GET', 'POST'])
@rate_limit('forecast', limit=60, window_seconds=60)
def forecast(request: HttpRequest) -> HttpResponse:
    """Hourly 24h External CAMS Forecast + Local ML Multi-Horizon Forecast Dashboard."""
    city_query = (request.POST.get('city') or request.GET.get('city') or 'Delhi').strip()
    geo, candidates, error_msg = _resolve_city_from_request(request, default_city=city_query)

    bundle = None
    if geo:
        # Forecast page shows Local ML + CAMS forecast + weather columns (no CPCB/optional feed wait)
        bundle = get_location_environmental_bundle(
            geo,
            include_weather=True,
            include_cpcb=False,
            include_optional_providers=False,
            include_external_forecast=True,
            include_local_ml=True,
        )
        if not bundle.get('has_data') and bundle.get('errors'):
            error_msg = ' '.join(bundle['errors'])

    return render(
        request,
        'predictor/forecast.html',
        {
            'city_query': city_query,
            'geo': geo,
            'candidates': candidates[1:5] if len(candidates) > 1 else [],
            'bundle': bundle,
            'error_msg': error_msg,
            'featured_cities': FEATURED_INDIAN_CITIES,
        },
    )


@require_http_methods(['GET', 'POST'])
@rate_limit('health', limit=60, window_seconds=60)
def disease(request: HttpRequest) -> HttpResponse:
    """
    Personalized Health Risk Assessment (/disease/ and /health/).
    Processes optional health inputs transiently in memory (never stored or sent externally).
    """
    initial_city = (request.GET.get('city') or 'Delhi').strip()
    if request.method == 'POST':
        form = HealthAssessmentForm(request.POST)
    else:
        form = HealthAssessmentForm(initial={
            'city': initial_city,
            'lat': request.GET.get('lat'),
            'lon': request.GET.get('lon'),
            'state': request.GET.get('state'),
        })

    city_query = (
        (request.POST.get('city') if request.method == 'POST' else request.GET.get('city'))
        or 'Delhi'
    ).strip()
    geo, _, error_msg = _resolve_city_from_request(request, default_city=city_query)

    bundle = None
    current_aqi = None
    forecast_peak = None
    dominant = None
    pollutants: dict[str, float | None] = {}

    if geo:
        # Health assessment requires current AQI + 24h peak only; skip weather, CPCB station, and ML
        bundle = get_location_environmental_bundle(
            geo,
            include_weather=False,
            include_cpcb=False,
            include_optional_providers=False,
            include_external_forecast=True,
            include_local_ml=False,
        )
        om = (bundle.get('air_quality') or {}).get('open_meteo') or {}
        cpcb_res = om.get('cpcb_aqi_result') or {}
        current_aqi = cpcb_res.get('aqi')
        dominant = cpcb_res.get('dominant_pollutant')
        pollutants = om.get('pollutants') or {}
        peak_pt = (bundle.get('external_forecast') or {}).get('peak_period')
        if peak_pt:
            forecast_peak = peak_pt.get('cpcb_aqi')

    assessment = None
    if request.method == 'POST':
        if form.is_valid():
            cd = form.cleaned_data
            if cd.get('manual_aqi') is not None:
                current_aqi = float(cd['manual_aqi'])
                forecast_peak = None
            profile = {
                'age_group': cd['age_group'],
                'has_asthma': cd['has_asthma'],
                'has_respiratory_condition': cd['has_respiratory_condition'],
                'has_cardiovascular_condition': cd['has_cardiovascular_condition'],
                'smoking_status': cd['smoking_status'],
                'daily_outdoor_hours': cd['daily_outdoor_hours'],
                'industrial_working_hours': cd['industrial_working_hours'],
                'occupational_exposure': cd['occupational_exposure'],
                'activity_level': cd['activity_level'],
                'symptoms': cd['symptoms'],
            }
            assessment = assess_personalized_health_risk(
                current_aqi=current_aqi,
                forecast_peak_aqi=forecast_peak,
                dominant_pollutant=dominant,
                pollutants=pollutants,
                profile=profile,
            )
    elif current_aqi is not None:
        # Provide baseline general-population exposure overview on GET
        assessment = assess_personalized_health_risk(
            current_aqi=current_aqi,
            forecast_peak_aqi=forecast_peak,
            dominant_pollutant=dominant,
            pollutants=pollutants,
            profile=None,
        )

    return render(
        request,
        'predictor/disease.html',
        {
            'form': form,
            'geo': geo,
            'bundle': bundle,
            'assessment': assessment,
            'error_msg': error_msg,
            'featured_cities': FEATURED_INDIAN_CITIES,
        },
    )


@require_http_methods(['GET', 'POST'])
@rate_limit('industrial', limit=60, window_seconds=60)
def industrial(request: HttpRequest) -> HttpResponse:
    """Industrial Pollution Analysis (ambient vs workplace + optional manual concentration entry)."""
    if request.method == 'POST':
        form = IndustrialAnalysisForm(request.POST)
    else:
        form = IndustrialAnalysisForm(initial={'city': request.GET.get('city') or 'Delhi'})

    city_query = (
        (request.POST.get('city') if request.method == 'POST' else request.GET.get('city'))
        or 'Delhi'
    ).strip()
    geo, _, error_msg = _resolve_city_from_request(request, default_city=city_query)

    bundle = None
    if geo:
        # Industrial analysis needs ambient AQ + 24h trend and optional CPCB station only
        bundle = get_location_environmental_bundle(
            geo,
            include_weather=False,
            include_cpcb=True,
            include_optional_providers=False,
            include_external_forecast=False,
            include_local_ml=False,
        )

    industry_type = 'Cement'
    exposure_hours = 8.0
    manual_pollutants: dict[str, float | None] | None = None

    if request.method == 'POST' and form.is_valid():
        cd = form.cleaned_data
        industry_type = cd['industry_type']
        exposure_hours = cd['exposure_hours']
        manual_pollutants = {
            'PM2.5': cd.get('pm25'),
            'PM10': cd.get('pm10'),
            'NO2': cd.get('no2'),
            'SO2': cd.get('so2'),
            'CO': cd.get('co'),
            'O3': cd.get('o3'),
        }

    analysis = analyze_industrial_exposure(
        industry_type=industry_type,
        exposure_hours=exposure_hours,
        ambient_context=bundle.get('air_quality') if bundle else None,
        manual_pollutants=manual_pollutants,
    )

    return render(
        request,
        'predictor/industrial.html',
        {
            'form': form,
            'geo': geo,
            'bundle': bundle,
            'analysis': analysis,
            'industry_choices': get_industry_choices(),
            'error_msg': error_msg,
            'featured_cities': FEATURED_INDIAN_CITIES,
        },
    )


@require_http_methods(['GET', 'POST'])
@rate_limit('compare', limit=40, window_seconds=60)
def result(request: HttpRequest) -> HttpResponse:
    """
    City Comparison Dashboard (/result/ and /compare/).
    Compares equivalent CPCB NAQI standards across multiple cities.
    Never fabricates AQI (like 999); unavailable cities are excluded from rankings.
    """
    default_list = ['Delhi', 'Mathura', 'Mumbai', 'Lucknow', 'Kanpur', 'Jaipur']
    raw_cities = (
        request.POST.get('cities') if request.method == 'POST' else request.GET.get('cities')
    )
    if raw_cities:
        city_names = [
            ' '.join(c.strip().split())
            for c in raw_cities.split(',')
            if len(c.strip()) >= 2
        ][:8]
        if not city_names:
            city_names = default_list
    else:
        city_names = default_list

    def _inspect_city(name: str) -> dict[str, Any]:
        cmp_key = make_cache_key('cmp_city_v2', name.lower())
        cached_row = cache.get(cmp_key)
        if isinstance(cached_row, dict):
            return cached_row

        geo = match_featured_city(name)
        if not geo:
            matches = []
            try:
                matches, _ = search_locations(name, count=1, prefer_india=True)
            except Exception:
                matches = []
            geo = matches[0] if matches else None

        if not geo:
            return {
                'name': name,
                'state': '',
                'available': False,
                'cpcb_aqi': None,
                'category': 'Data Unavailable',
                'color': '#64748b',
                'dominant': None,
                'pollutants': {},
                'observed_at': None,
                'source': 'Geocoding failed',
                'cpcb_station': None,
            }

        try:
            bundle = get_location_environmental_bundle(
                geo,
                include_weather=False,
                include_cpcb=True,
                include_optional_providers=False,
                include_external_forecast=False,
                include_local_ml=False,
                deadline_seconds=5.5,
            )
            om = (bundle.get('air_quality') or {}).get('open_meteo') or {}
            cpcb_res = om.get('cpcb_aqi_result') or {}
            cpcb_st = (bundle.get('air_quality') or {}).get('cpcb_station')
            aqi_val = cpcb_res.get('aqi')
            row = {
                'name': geo.name,
                'state': geo.state,
                'latitude': geo.latitude,
                'longitude': geo.longitude,
                'available': aqi_val is not None,
                'cpcb_aqi': aqi_val,
                'category': cpcb_res.get('category') or 'Data Unavailable',
                'color': cpcb_res.get('color') or '#64748b',
                'dominant': cpcb_res.get('dominant_pollutant'),
                'pollutants': om.get('pollutants') or {},
                'observed_at': om.get('observed_at'),
                'source': om.get('provider_name') or 'Open-Meteo CAMS',
                'is_stale': bundle.get('is_stale', False),
                'cpcb_station': cpcb_st,
            }
            if row['available']:
                ttl = getattr(settings, 'CACHE_TIMEOUT', 900)
                cache.set(cmp_key, row, timeout=min(ttl, 600))
            return row
        except Exception as exc:
            logger.warning('Comparison error for %s: %s', name, exc)
            return {
                'name': geo.name,
                'state': geo.state,
                'available': False,
                'cpcb_aqi': None,
                'category': 'Data Unavailable',
                'color': '#64748b',
                'dominant': None,
                'pollutants': {},
                'observed_at': None,
                'source': 'Upstream timeout/unavailable',
                'cpcb_station': None,
            }

    city_data: list[dict[str, Any]] = []
    pool = ThreadPoolExecutor(max_workers=min(6, len(city_names)))
    try:
        future_map = [(cname, pool.submit(_inspect_city, cname)) for cname in city_names]
        wait([f for _, f in future_map], timeout=7.0)
        for cname, fut in future_map:
            if fut.done():
                try:
                    city_data.append(fut.result())
                    continue
                except Exception:
                    pass
            city_data.append({
                'name': cname,
                'state': '',
                'available': False,
                'cpcb_aqi': None,
                'category': 'Data Unavailable',
                'color': '#64748b',
                'dominant': None,
                'pollutants': {},
                'observed_at': None,
                'source': 'Upstream timeout/unavailable',
                'cpcb_station': None,
            })
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    valid_cities = [c for c in city_data if c['available'] and c['cpcb_aqi'] is not None]
    best_city = min(valid_cities, key=lambda c: c['cpcb_aqi']) if valid_cities else None
    worst_city = max(valid_cities, key=lambda c: c['cpcb_aqi']) if valid_cities else None

    for c in city_data:
        c['is_best'] = bool(best_city and c['available'] and c['name'] == best_city['name'] and c['cpcb_aqi'] == best_city['cpcb_aqi'])

    return render(
        request,
        'predictor/result.html',
        {
            'city_data': city_data,
            'cities_csv': ', '.join(city_names),
            'green_city': best_city['name'] if best_city else None,
            'best_city': best_city,
            'worst_city': worst_city,
            'valid_count': len(valid_cities),
        },
    )


@require_GET
def model_insights(request: HttpRequest) -> HttpResponse:
    """Display real trained ML model metrics, baseline comparison, coverage, and limitations."""
    from predictor.ml.inference.predictor import get_forecaster

    forecaster = get_forecaster()
    metadata = forecaster.get_metadata()
    horizon_rows: list[dict[str, Any]] = []
    if metadata and isinstance(metadata.get('horizons'), dict):
        for h_str, info in sorted(metadata['horizons'].items(), key=lambda kv: int(kv[0])):
            overall = info.get('test_metrics', {}).get('overall', {})
            loco = info.get('loco_evaluation', {})
            unsmoothed = (metadata.get('unsmoothed_pm25_benchmark') or {}).get(h_str, {})
            horizon_rows.append({
                'horizon': int(h_str),
                'selected_model': info.get('selected_model'),
                'beats_baselines': info.get('beats_baselines'),
                'mae': overall.get('mae'),
                'median_ae': overall.get('median_ae'),
                'p90_ae': overall.get('p90_abs_error'),
                'rmse': overall.get('rmse'),
                'r2': overall.get('r2'),
                'cat_agree': overall.get('category_agreement_pct'),
                'high_mae': overall.get('high_pollution_mae'),
                'persistence_mae': overall.get('persistence_mae'),
                'seasonal_naive_mae': overall.get('seasonal_naive_mae'),
                'moving_avg_mae': overall.get('moving_avg_24h_mae'),
                'skill_pct': overall.get('skill_vs_persistence_pct'),
                'coverage_80': overall.get('interval_80_coverage_pct'),
                'latency_ms': info.get('inference_latency_ms'),
                'by_city': info.get('test_metrics', {}).get('by_city', {}),
                'by_season': info.get('test_metrics', {}).get('by_season', {}),
                'loco_all_beat': loco.get('all_cities_beat_persistence'),
                'loco_by_city': loco.get('by_city', {}),
                'unsmoothed_pm25_mae': unsmoothed.get('mae_ug_m3'),
                'unsmoothed_pm25_r2': unsmoothed.get('r2'),
            })

    return render(
        request,
        'predictor/model_insights.html',
        {
            'is_trained': forecaster.is_ready,
            'metadata': metadata,
            'horizon_rows': horizon_rows,
            'load_error': forecaster.load_error,
        },
    )


@require_GET
def about(request: HttpRequest) -> HttpResponse:
    return render(request, 'predictor/about.html')


@require_http_methods(['GET', 'POST'])
@rate_limit('contact', limit=20, window_seconds=60)
def contact(request: HttpRequest) -> HttpResponse:
    if request.method == 'POST':
        form = ContactForm(request.POST)
        if form.is_valid():
            ContactInquiry.objects.create(
                name=form.cleaned_data['name'],
                email=form.cleaned_data['email'],
                subject=form.cleaned_data['subject'],
                message=form.cleaned_data['message'],
            )
            messages.success(request, 'Thank you. Your inquiry has been recorded by the BreatheIQ team.')
            return redirect('contact')
    else:
        form = ContactForm()

    return render(request, 'predictor/contact.html', {'form': form})
