"""HTTP client utilities with timeouts, bounded exponential backoff, and safe error wrapping."""

from __future__ import annotations

import logging
import time
from typing import Any

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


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
    timeout: float | None = None,
    max_retries: int = 2,
    backoff_base: float = 0.4,
) -> dict[str, Any] | list[Any]:
    """
    Perform an HTTPS GET request and return decoded JSON.

    Enforces configurable timeouts, bounded retries on transient 429/5xx/network errors,
    and avoids logging query secrets.
    """
    if not url.startswith('https://'):
        raise ExternalServiceError(provider, 'Only HTTPS endpoints are permitted.')

    req_timeout = timeout if timeout is not None else getattr(settings, 'API_TIMEOUT_SECONDS', 10)
    req_headers = {'Accept': 'application/json', 'User-Agent': 'BreatheIQ/2.0'}
    if headers:
        req_headers.update(headers)

    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = requests.get(
                url,
                params=params,
                headers=req_headers,
                timeout=req_timeout,
            )
            if response.status_code == 429:
                last_exc = ExternalServiceError(
                    provider, 'Rate limit exceeded by upstream provider.', status_code=429
                )
                if attempt < max_retries:
                    time.sleep(backoff_base * (2 ** attempt))
                    continue
                raise last_exc

            if 500 <= response.status_code < 600:
                last_exc = ExternalServiceError(
                    provider,
                    f'Upstream server error (HTTP {response.status_code}).',
                    status_code=response.status_code,
                )
                if attempt < max_retries:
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
            if attempt < max_retries:
                time.sleep(backoff_base * (2 ** attempt))
                continue
            raise last_exc from exc
        except requests.RequestException as exc:
            last_exc = ExternalServiceError(provider, 'Network connection failed.')
            if attempt < max_retries:
                time.sleep(backoff_base * (2 ** attempt))
                continue
            raise last_exc from exc

    raise last_exc or ExternalServiceError(provider, 'Unknown external API failure.')
