"""Bounded caching, stale-data fallback, and lightweight per-IP rate limiting."""

from __future__ import annotations

import hashlib
import time
from datetime import datetime
from functools import wraps
from typing import Any, Callable

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone


def make_cache_key(prefix: str, *parts: Any) -> str:
    raw = '|'.join(str(p).strip().lower() for p in parts)
    digest = hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]
    return f'biq:{prefix}:{digest}'


def get_cached_with_stale(
    key: str,
    fetcher: Callable[[], Any],
    *,
    fresh_ttl: int | None = None,
    stale_ttl: int = 86400,
) -> tuple[Any, bool, datetime | None]:
    """
    Fetch from cache or call `fetcher()`.

    Maintains a secondary stale entry up to `stale_ttl` seconds so that temporary
    upstream outages can display explicitly labeled last-known readings.
    Returns: (value, is_stale, cached_at)
    """
    ttl = fresh_ttl if fresh_ttl is not None else getattr(settings, 'CACHE_TIMEOUT', 900)
    fresh_entry = cache.get(key)
    if isinstance(fresh_entry, dict) and 'data' in fresh_entry:
        return fresh_entry['data'], False, fresh_entry.get('cached_at')

    stale_key = f'{key}:stale'
    try:
        data = fetcher()
        now = timezone.now()
        envelope = {'data': data, 'cached_at': now}
        cache.set(key, envelope, timeout=ttl)
        cache.set(stale_key, envelope, timeout=max(ttl, stale_ttl))
        return data, False, now
    except Exception:
        stale_entry = cache.get(stale_key)
        if isinstance(stale_entry, dict) and 'data' in stale_entry:
            return stale_entry['data'], True, stale_entry.get('cached_at')
        raise


def get_client_ip(request: HttpRequest) -> str:
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '127.0.0.1')


def is_rate_limited(bucket: str, identifier: str, limit: int | None = None, window_seconds: int = 60) -> bool:
    max_req = limit if limit is not None else getattr(settings, 'RATE_LIMIT_PER_MINUTE', 60)
    window_slot = int(time.time() // window_seconds)
    key = make_cache_key('rl', bucket, identifier, window_slot)
    current = cache.get(key, 0)
    if current >= max_req:
        return True
    cache.set(key, current + 1, timeout=window_seconds + 5)
    return False


def rate_limit(bucket: str, limit: int | None = None, window_seconds: int = 60):
    """Decorator enforcing per-IP bounded-cache rate limiting on views/APIs."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request: HttpRequest, *args, **kwargs) -> HttpResponse:
            ip = get_client_ip(request)
            if is_rate_limited(bucket, ip, limit=limit, window_seconds=window_seconds):
                if request.path.startswith('/api/') or 'application/json' in request.headers.get('Accept', ''):
                    return JsonResponse(
                        {'error': 'Too many requests. Please wait a moment and try again.'},
                        status=429,
                    )
                return HttpResponse(
                    'Rate limit exceeded. Please wait a minute before making another request.',
                    status=429,
                )
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
