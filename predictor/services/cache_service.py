"""Bounded single-flight caching, stale-while-revalidate fallback, negative cooldown, and rate limiting."""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from datetime import datetime
from functools import wraps
from typing import Any, Callable

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone

logger = logging.getLogger(__name__)

_MASTER_LOCK = threading.Lock()
_INFLIGHT: dict[str, list[Any]] = {}
_SWR_REFRESHING: set[str] = set()


class NegativeCacheError(Exception):
    """Raised immediately when an optional provider is in negative cooldown after failure."""


def make_cache_key(prefix: str, *parts: Any) -> str:
    raw = '|'.join(str(p).strip().lower() for p in parts)
    digest = hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]
    return f'biq:{prefix}:{digest}'


def _acquire_key_lock(key: str) -> threading.Lock:
    with _MASTER_LOCK:
        entry = _INFLIGHT.get(key)
        if entry is None:
            entry = [threading.Lock(), 0]
            _INFLIGHT[key] = entry
        entry[1] += 1
        return entry[0]


def _release_key_lock(key: str) -> None:
    with _MASTER_LOCK:
        entry = _INFLIGHT.get(key)
        if entry is not None:
            entry[1] -= 1
            if entry[1] <= 0:
                _INFLIGHT.pop(key, None)


def _trigger_swr_refresh(
    key: str,
    fetcher: Callable[[], Any],
    *,
    fresh_ttl: int,
    swr_ttl: int,
    stale_ttl: int,
    negative_ttl: int,
) -> None:
    """Spawn at most one daemon thread to refresh an aging SWR cache entry."""
    with _MASTER_LOCK:
        if key in _SWR_REFRESHING:
            return
        _SWR_REFRESHING.add(key)

    def _run() -> None:
        try:
            data = fetcher()
            now = timezone.now()
            envelope = {'data': data, 'cached_at': now}
            cache.set(key, envelope, timeout=fresh_ttl)
            if swr_ttl > 0:
                cache.set(f'{key}:swr', envelope, timeout=fresh_ttl + swr_ttl)
            cache.set(f'{key}:stale', envelope, timeout=max(fresh_ttl + swr_ttl, stale_ttl))
            cache.delete(f'{key}:neg')
        except Exception as exc:
            logger.debug('Background SWR refresh failed for %s: %s', key, exc)
            if negative_ttl > 0:
                cache.set(f'{key}:neg', {'error': str(exc)}, timeout=negative_ttl)
        finally:
            with _MASTER_LOCK:
                _SWR_REFRESHING.discard(key)

    t = threading.Thread(target=_run, daemon=True, name=f'swr-{key[:18]}')
    t.start()


def get_cached_with_stale(
    key: str,
    fetcher: Callable[[], Any],
    *,
    fresh_ttl: int | None = None,
    stale_ttl: int = 86400,
    swr_ttl: int = 0,
    negative_ttl: int = 0,
) -> tuple[Any, bool, datetime | None]:
    """
    Fetch from cache or execute `fetcher()` using single-flight locking.

    Supports:
    - Single-flight request coalescing per key to prevent upstream thundering herds.
    - Bounded stale-while-revalidate (`swr_ttl`) returning stale-labeled data immediately
      while refreshing asynchronously in the background.
    - Short failure cooldown (`negative_ttl`) for slow optional providers.
    - Secondary stale fallback (`stale_ttl`) on upstream failure.
    Returns: (value, is_stale, cached_at)
    """
    ttl = fresh_ttl if fresh_ttl is not None else getattr(settings, 'CACHE_TIMEOUT', 900)
    fresh_entry = cache.get(key)
    if isinstance(fresh_entry, dict) and 'data' in fresh_entry:
        return fresh_entry['data'], False, fresh_entry.get('cached_at')

    swr_key = f'{key}:swr'
    if swr_ttl > 0:
        swr_entry = cache.get(swr_key)
        if isinstance(swr_entry, dict) and 'data' in swr_entry:
            _trigger_swr_refresh(
                key,
                fetcher,
                fresh_ttl=ttl,
                swr_ttl=swr_ttl,
                stale_ttl=stale_ttl,
                negative_ttl=negative_ttl,
            )
            return swr_entry['data'], True, swr_entry.get('cached_at')

    stale_key = f'{key}:stale'
    neg_key = f'{key}:neg'

    if negative_ttl > 0:
        neg_entry = cache.get(neg_key)
        if neg_entry is not None:
            stale_entry = cache.get(stale_key)
            if isinstance(stale_entry, dict) and 'data' in stale_entry:
                return stale_entry['data'], True, stale_entry.get('cached_at')
            raise NegativeCacheError(neg_entry.get('error', 'Provider in cooldown.'))

    lock = _acquire_key_lock(key)
    try:
        with lock:
            # Re-check fresh/SWR/negative caches in case an earlier waiter completed while locked
            fresh_entry = cache.get(key)
            if isinstance(fresh_entry, dict) and 'data' in fresh_entry:
                return fresh_entry['data'], False, fresh_entry.get('cached_at')

            if negative_ttl > 0:
                neg_entry = cache.get(neg_key)
                if neg_entry is not None:
                    stale_entry = cache.get(stale_key)
                    if isinstance(stale_entry, dict) and 'data' in stale_entry:
                        return stale_entry['data'], True, stale_entry.get('cached_at')
                    raise NegativeCacheError(neg_entry.get('error', 'Provider in cooldown.'))

            try:
                data = fetcher()
                now = timezone.now()
                envelope = {'data': data, 'cached_at': now}
                cache.set(key, envelope, timeout=ttl)
                if swr_ttl > 0:
                    cache.set(swr_key, envelope, timeout=ttl + swr_ttl)
                cache.set(stale_key, envelope, timeout=max(ttl + swr_ttl, stale_ttl))
                cache.delete(neg_key)
                return data, False, now
            except Exception as exc:
                stale_entry = cache.get(stale_key)
                if isinstance(stale_entry, dict) and 'data' in stale_entry:
                    if negative_ttl > 0:
                        cache.set(neg_key, {'error': str(exc)}, timeout=negative_ttl)
                    return stale_entry['data'], True, stale_entry.get('cached_at')
                if negative_ttl > 0:
                    cache.set(neg_key, {'error': str(exc)}, timeout=negative_ttl)
                raise
    finally:
        _release_key_lock(key)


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
