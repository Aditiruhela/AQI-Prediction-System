"""HTTP client utilities with thread-local connection pooling, split timeouts, and deadline-aware retries."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter

logger = logging.getLogger(__name__)

_ORIG_REQUESTS_GET = requests.get
_THREAD_LOCAL = threading.local()


def _get_session() -> requests.Session:
    """Return a thread-local requests Session for safe TCP/TLS connection reuse."""
    session = getattr(_THREAD_LOCAL, 'session', None)
    if session is None:
        session = requests.Session()
        adapter = HTTPAdapter(pool_connections=16, pool_maxsize=16, max_retries=0)
        session.mount('https://', adapter)
        _THREAD_LOCAL.session = session
    return session


def _normalize_timeout(
    timeout: float | tuple[float, float] | None,
    deadline: float | None = None,
) -> tuple[float, float]:
    """Return bounded (connect_timeout, read_timeout) respecting any overall deadline."""
    cfg_read = float(getattr(settings, 'API_TIMEOUT_SECONDS', 10))
    if isinstance(timeout, tuple) and len(timeout) == 2:
        c_to, r_to = float(timeout[0]), float(timeout[1])
    elif timeout is not None:
        t_val = float(timeout)
        c_to = min(3.5, t_val)
        r_to = t_val
    else:
        c_to = min(3.0, cfg_read)
        r_to = min(6.0, cfg_read)

    if deadline is not None:
        remaining = max(0.3, deadline - time.monotonic())
        c_to = min(c_to, remaining)
        r_to = min(r_to, remaining)

    return (max(0.25, c_to), max(0.3, r_to))


class ExternalServiceError(Exception):
    """Raised when an external environmental API fails or returns invalid data."""

    def __init__(self, provider: str, message: str, status_code: int | None = None):
        super().__init__(f'{provider}: {message}')
        self.provider = provider
        self.message = message
        self.status_code = status_code


def fetch_json(
    url: str,
    *,
    provider: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | tuple[float, float] | None = None,
    max_retries: int = 1,
    backoff_base: float = 0.2,
    deadline: float | None = None,
) -> dict[str, Any] | list[Any]:
    """
    Perform an HTTPS GET request and return decoded JSON.

    Enforces split (connect, read) timeouts, connection pooling, bounded deadline-aware
    retries on transient 429/5xx/network errors, and avoids logging query secrets.
    """
    if not url.startswith('https://'):
        raise ExternalServiceError(provider, 'Only HTTPS endpoints are permitted.')

    req_headers = {'Accept': 'application/json', 'User-Agent': 'BreatheIQ/2.1'}
    if headers:
        req_headers.update(headers)

    # Respect unittest monkeypatching on `predictor.services.http_client.requests.get`
    getter = _get_session().get if requests.get is _ORIG_REQUESTS_GET else requests.get

    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        req_timeout = _normalize_timeout(timeout, deadline=deadline)
        try:
            response = getter(
                url,
                params=params,
                headers=req_headers,
                timeout=req_timeout,
            )
            if response.status_code == 429:
                last_exc = ExternalServiceError(
                    provider, 'Rate limit exceeded by upstream provider.', status_code=429
                )
                if attempt < max_retries and (deadline is None or time.monotonic() < deadline - 0.5):
                    time.sleep(backoff_base * (2 ** attempt))
                    continue
                raise last_exc

            if 500 <= response.status_code < 600:
                last_exc = ExternalServiceError(
                    provider,
                    f'Upstream server error (HTTP {response.status_code}).',
                    status_code=response.status_code,
                )
                if attempt < max_retries and (deadline is None or time.monotonic() < deadline - 0.5):
                    time.sleep(backoff_base * (2 ** attempt))
                    continue
                raise last_exc

            if not response.ok:
                raise ExternalServiceError(
                    provider,
                    f'Request rejected (HTTP {response.status_code}).',
                    status_code=response.status_code,
                )

            try:
                payload = response.json()
            except ValueError as exc:
                raise ExternalServiceError(provider, 'Malformed JSON payload received.') from exc

            if not isinstance(payload, (dict, list)):
                raise ExternalServiceError(provider, 'Unexpected JSON root structure.')

            return payload

        except requests.Timeout as exc:
            last_exc = ExternalServiceError(provider, 'Request timed out.')
            if attempt < max_retries and (deadline is None or time.monotonic() < deadline - 0.5):
                time.sleep(backoff_base * (2 ** attempt))
                continue
            raise last_exc from exc
        except requests.RequestException as exc:
            last_exc = ExternalServiceError(provider, 'Network connection failed.')
            if attempt < max_retries and (deadline is None or time.monotonic() < deadline - 0.5):
                time.sleep(backoff_base * (2 ** attempt))
                continue
            raise last_exc from exc

    raise last_exc or ExternalServiceError(provider, 'Unknown external API failure.')
