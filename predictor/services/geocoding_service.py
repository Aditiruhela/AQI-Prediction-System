"""Dynamic city & district geocoding via Open-Meteo Geocoding API with DB synchronization."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any

from django.db import IntegrityError
from django.utils.text import slugify

from predictor.models import Location
from predictor.services.cache_service import get_cached_with_stale, make_cache_key
from predictor.services.http_client import ExternalServiceError, fetch_json

logger = logging.getLogger(__name__)

OPEN_METEO_GEOCODE_URL = 'https://geocoding-api.open-meteo.com/v1/search'

FEATURED_INDIAN_CITIES: list[dict[str, Any]] = [
    {'name': 'Delhi', 'state': 'National Capital Territory of Delhi', 'lat': 28.65195, 'lon': 77.23149},
    {'name': 'Mathura', 'state': 'Uttar Pradesh', 'lat': 27.5035, 'lon': 77.67215},
    {'name': 'Mumbai', 'state': 'Maharashtra', 'lat': 19.07283, 'lon': 72.88261},
    {'name': 'Lucknow', 'state': 'Uttar Pradesh', 'lat': 26.83928, 'lon': 80.92313},
    {'name': 'Kanpur', 'state': 'Uttar Pradesh', 'lat': 26.46523, 'lon': 80.34975},
    {'name': 'Jaipur', 'state': 'Rajasthan', 'lat': 26.91962, 'lon': 75.78781},
    {'name': 'Kolkata', 'state': 'West Bengal', 'lat': 22.56263, 'lon': 88.36304},
    {'name': 'Bengaluru', 'state': 'Karnataka', 'lat': 12.97194, 'lon': 77.59369},
]


@dataclass
class GeocodedLocation:
    name: str
    state: str
    district: str
    country: str
    country_code: str
    latitude: float
    longitude: float
    elevation_m: float | None
    timezone_name: str
    population: int | None
    provider_id: int | None = None

    @property
    def display_name(self) -> str:
        parts = [self.name]
        if self.state:
            parts.append(self.state)
        if self.country:
            parts.append(self.country)
        return ', '.join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'state': self.state,
            'district': self.district,
            'country': self.country,
            'country_code': self.country_code,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'elevation_m': self.elevation_m,
            'timezone_name': self.timezone_name,
            'population': self.population,
            'display_name': self.display_name,
        }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def is_valid_coordinates(latitude: float, longitude: float) -> bool:
    """Validate finite geographic coordinates within WGS84 bounds."""
    return (
        math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90.0 <= latitude <= 90.0
        and -180.0 <= longitude <= 180.0
    )


def _infer_timezone_for_coords(latitude: float, longitude: float) -> str:
    if 6.0 <= latitude <= 38.0 and 68.0 <= longitude <= 98.0:
        return 'Asia/Kolkata'
    return 'auto'


def match_featured_city(query: str, state: str = '') -> GeocodedLocation | None:
    """Return a featured Indian city without an external geocoding HTTP call on exact match."""
    cleaned = ' '.join((query or '').strip().split()).lower()
    state_low = (state or '').strip().lower()
    if not cleaned:
        return None
    for fc in FEATURED_INDIAN_CITIES:
        if fc['name'].lower() == cleaned:
            if state_low and state_low not in fc['state'].lower():
                continue
            return GeocodedLocation(
                name=fc['name'],
                state=fc['state'],
                district='',
                country='India',
                country_code='IN',
                latitude=fc['lat'],
                longitude=fc['lon'],
                elevation_m=None,
                timezone_name='Asia/Kolkata',
                population=None,
            )
    return None


def _parse_geocode_item(item: dict[str, Any]) -> GeocodedLocation | None:
    try:
        name = str(item.get('name', '')).strip()
        lat = float(item['latitude'])
        lon = float(item['longitude'])
    except (KeyError, TypeError, ValueError):
        return None
    if not name or math.isnan(lat) or math.isnan(lon):
        return None
    return GeocodedLocation(
        name=name,
        state=str(item.get('admin1') or '').strip(),
        district=str(item.get('admin2') or '').strip(),
        country=str(item.get('country') or '').strip(),
        country_code=str(item.get('country_code') or '').strip().upper(),
        latitude=lat,
        longitude=lon,
        elevation_m=float(item['elevation']) if item.get('elevation') is not None else None,
        timezone_name=str(item.get('timezone') or 'Asia/Kolkata').strip(),
        population=int(item['population']) if item.get('population') is not None else None,
        provider_id=item.get('id'),
    )


def search_locations(
    query: str,
    *,
    count: int = 8,
    prefer_india: bool = True,
) -> tuple[list[GeocodedLocation], bool]:
    """
    Search Open-Meteo Geocoding API dynamically for any city/district.
    Prioritizes Indian locations when `prefer_india=True` while supporting global search.
    Returns (matches, is_stale).
    """
    cleaned = ' '.join((query or '').strip().split())
    if len(cleaned) < 2 or len(cleaned) > 100:
        return [], False

    cache_key = make_cache_key('geocode_v2', cleaned.lower(), count, prefer_india)

    def _fetch() -> list[dict[str, Any]]:
        payload = fetch_json(
            OPEN_METEO_GEOCODE_URL,
            provider='Open-Meteo Geocoding',
            params={'name': cleaned, 'count': min(20, max(count, 10)), 'language': 'en', 'format': 'json'},
            timeout=(2.5, 4.0),
            max_retries=1,
        )
        if not isinstance(payload, dict):
            raise ExternalServiceError('Open-Meteo Geocoding', 'Unexpected response type.')
        raw_results = payload.get('results') or []
        if not isinstance(raw_results, list):
            raise ExternalServiceError('Open-Meteo Geocoding', 'Malformed results list.')
        parsed = []
        for item in raw_results:
            if isinstance(item, dict):
                loc = _parse_geocode_item(item)
                if loc:
                    parsed.append(loc)
        q_low = cleaned.lower()
        parsed.sort(
            key=lambda x: (
                0 if x.name.lower() == q_low else (1 if x.name.lower().startswith(q_low) else 2),
                0 if (prefer_india and x.country_code == 'IN') else (1 if prefer_india else 0),
                -(x.population or 0),
            )
        )
        return [loc.to_dict() for loc in parsed[:count]]

    raw_list, is_stale, _ = get_cached_with_stale(
        cache_key, _fetch, fresh_ttl=86400, stale_ttl=604800, swr_ttl=86400
    )
    results = [
        GeocodedLocation(
            name=d['name'],
            state=d['state'],
            district=d['district'],
            country=d['country'],
            country_code=d['country_code'],
            latitude=d['latitude'],
            longitude=d['longitude'],
            elevation_m=d['elevation_m'],
            timezone_name=d['timezone_name'],
            population=d['population'],
        )
        for d in raw_list
    ]
    return results, is_stale


def resolve_location(
    query: str,
    *,
    latitude: float | None = None,
    longitude: float | None = None,
    state: str = '',
    country: str = '',
) -> GeocodedLocation | None:
    """Resolve a user query or disambiguated coordinates to a GeocodedLocation."""
    if latitude is not None and longitude is not None:
        lat_f = float(latitude)
        lon_f = float(longitude)
        if not is_valid_coordinates(lat_f, lon_f):
            return None
        cleaned = (query or '').strip() or f'{lat_f:.3f}, {lon_f:.3f}'
        tz_name = _infer_timezone_for_coords(lat_f, lon_f)
        in_india = tz_name == 'Asia/Kolkata'
        resolved_country = country or ('India' if in_india else '')
        resolved_code = 'IN' if (not country and in_india) or country.lower() == 'india' else ''
        return GeocodedLocation(
            name=cleaned,
            state=state,
            district='',
            country=resolved_country,
            country_code=resolved_code,
            latitude=lat_f,
            longitude=lon_f,
            elevation_m=None,
            timezone_name=tz_name,
            population=None,
        )

    matches, _ = search_locations(query, count=8, prefer_india=True)
    if not matches:
        return None
    if state:
        for m in matches:
            if m.state.lower() == state.strip().lower():
                return m
    return matches[0]


def get_or_create_location_model(geo: GeocodedLocation) -> Location:
    """Persist or update a Location record idempotently in Django ORM."""
    slug_base = slugify(f'{geo.name}-{geo.state or geo.country_code or "loc"}')[:170] or 'location'
    existing = Location.objects.filter(slug=slug_base).first()
    if existing:
        return existing

    # Fallback check by close coordinates (<1 km)
    for candidate in Location.objects.filter(name__iexact=geo.name):
        if haversine_km(candidate.latitude, candidate.longitude, geo.latitude, geo.longitude) < 1.5:
            return candidate

    try:
        return Location.objects.create(
            name=geo.name[:150],
            slug=slug_base,
            state=geo.state[:120],
            district=geo.district[:120],
            country=(geo.country or 'India')[:100],
            country_code=(geo.country_code or 'IN')[:4],
            latitude=geo.latitude,
            longitude=geo.longitude,
            elevation_m=geo.elevation_m,
            timezone_name=(geo.timezone_name or 'Asia/Kolkata')[:64],
            population=geo.population,
        )
    except IntegrityError:
        unique_slug = f'{slug_base[:155]}-{abs(hash((geo.latitude, geo.longitude))) % 99999}'
        return Location.objects.create(
            name=geo.name[:150],
            slug=unique_slug,
            state=geo.state[:120],
            district=geo.district[:120],
            country=(geo.country or 'India')[:100],
            country_code=(geo.country_code or 'IN')[:4],
            latitude=geo.latitude,
            longitude=geo.longitude,
            elevation_m=geo.elevation_m,
            timezone_name=(geo.timezone_name or 'Asia/Kolkata')[:64],
            population=geo.population,
        )
