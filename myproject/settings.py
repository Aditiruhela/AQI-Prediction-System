"""
Django settings for BreatheIQ (myproject).

Configured for environment-variable secrets, Asia/Kolkata local time,
bounded in-memory caching, WhiteNoise static asset serving, and
safe production defaults.
"""

import logging
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env if present (never overrides already-set process environment variables)
load_dotenv(BASE_DIR / '.env')


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {'1', 'true', 'yes', 'on'}


def _env_int(name: str, default: int) -> int:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    try:
        return int(val.strip())
    except ValueError:
        return default


def _env_list(name: str, default: list[str]) -> list[str]:
    val = os.getenv(name, '')
    if not val.strip():
        return default
    return [item.strip() for item in val.split(',') if item.strip()]


# ==============================================================================
# SECURITY & CORE SETTINGS
# ==============================================================================
DEBUG = _env_bool('DEBUG', default=True if os.getenv('RENDER') is None else False)

_raw_secret = os.getenv('DJANGO_SECRET_KEY', '').strip()
if not _raw_secret:
    if DEBUG:
        # Ephemeral local-dev fallback only; never accepted when DEBUG=False
        _raw_secret = 'django-insecure-breatheiq-local-dev-only-change-in-production'
    else:
        raise ImproperlyConfigured(
            'DJANGO_SECRET_KEY environment variable must be set when DEBUG=False.'
        )

if not DEBUG and (_raw_secret.startswith('django-insecure-') or len(_raw_secret) < 32):
    raise ImproperlyConfigured(
        'DJANGO_SECRET_KEY must be a secure random key (>=32 chars) in production.'
    )

SECRET_KEY = _raw_secret

ALLOWED_HOSTS = _env_list(
    'ALLOWED_HOSTS',
    ['localhost', '127.0.0.1', '[::1]', 'testserver'],
)
RENDER_EXTERNAL_HOSTNAME = os.getenv('RENDER_EXTERNAL_HOSTNAME', '').strip()
if RENDER_EXTERNAL_HOSTNAME and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)

CSRF_TRUSTED_ORIGINS = _env_list(
    'CSRF_TRUSTED_ORIGINS',
    ['http://localhost:8000', 'http://127.0.0.1:8000'],
)
if RENDER_EXTERNAL_HOSTNAME:
    origin = f'https://{RENDER_EXTERNAL_HOSTNAME}'
    if origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(origin)


# ==============================================================================
# APPLICATION DEFINITION
# ==============================================================================
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'predictor',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'myproject.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'myproject.wsgi.application'


# ==============================================================================
# DATABASE (SQLite default; optional DATABASE_URL support)
# ==============================================================================
DATABASE_URL = os.getenv('DATABASE_URL', '').strip()
if DATABASE_URL and DATABASE_URL.startswith(('postgres://', 'postgresql://')):
    parsed_db = urlparse(DATABASE_URL)
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': parsed_db.path.lstrip('/'),
            'USER': parsed_db.username or '',
            'PASSWORD': parsed_db.password or '',
            'HOST': parsed_db.hostname or 'localhost',
            'PORT': str(parsed_db.port or 5432),
            'CONN_MAX_AGE': 60,
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
            'OPTIONS': {
                'timeout': 20,
            },
        }
    }


# ==============================================================================
# BOUNDED IN-MEMORY CACHE (4 GB RAM Friendly)
# ==============================================================================
CACHE_TIMEOUT = max(60, _env_int('CACHE_TIMEOUT', 900))

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'breatheiq-cache',
        'TIMEOUT': CACHE_TIMEOUT,
        'OPTIONS': {
            'MAX_ENTRIES': 1000,
            'CULL_FREQUENCY': 3,
        },
    }
}


# ==============================================================================
# PASSWORD VALIDATION & INTERNATIONALIZATION
# ==============================================================================
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True


# ==============================================================================
# STATIC FILES
# ==============================================================================
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}
WHITENOISE_MAX_AGE = 3600 if not DEBUG else 0


# ==============================================================================
# EXTERNAL API & APP CONFIGURATION (NO HARDCODED CREDENTIALS)
# ==============================================================================
WAQI_API_KEY = os.getenv('WAQI_API_KEY', '').strip()
OPENWEATHER_API_KEY = os.getenv('OPENWEATHER_API_KEY', '').strip()
API_TIMEOUT_SECONDS = max(2, min(30, _env_int('API_TIMEOUT_SECONDS', 10)))
RATE_LIMIT_PER_MINUTE = max(10, _env_int('RATE_LIMIT_PER_MINUTE', 60))

# Authoritative paths
ML_ARTIFACTS_DIR = BASE_DIR / 'predictor' / 'ml' / 'artifacts'
REFERENCE_DATA_DIR = BASE_DIR / 'data' / 'reference'
PROCESSED_DATA_DIR = BASE_DIR / 'data' / 'processed'


# ==============================================================================
# PRODUCTION SECURITY HEADERS
# ==============================================================================
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
SECURE_REFERRER_POLICY = 'same-origin'

if not DEBUG:
    SECURE_SSL_REDIRECT = _env_bool('SECURE_SSL_REDIRECT', default=True)
    SECURE_REDIRECT_EXEMPT = [r'^healthz/$']
    SESSION_COOKIE_SECURE = _env_bool('SESSION_COOKIE_SECURE', default=True)
    CSRF_COOKIE_SECURE = _env_bool('CSRF_COOKIE_SECURE', default=True)
    SESSION_COOKIE_HTTPONLY = True
    CSRF_COOKIE_HTTPONLY = True
    SECURE_HSTS_SECONDS = _env_int('SECURE_HSTS_SECONDS', 31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', default=True)
    SECURE_HSTS_PRELOAD = _env_bool('SECURE_HSTS_PRELOAD', default=False)
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')


# ==============================================================================
# LOGGING WITH CREDENTIAL REDACTION
# ==============================================================================
class SensitiveDataFilter(logging.Filter):
    """Redact API tokens/keys from log messages if they ever appear in URLs or tracebacks."""

    _PATTERN = re.compile(r'((?:token|appid|api_key|key|secret)=)[^&\s\'"]+', re.IGNORECASE)

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._PATTERN.sub(r'\1[REDACTED]', record.msg)
        if record.args:
            redacted = []
            for arg in record.args if isinstance(record.args, tuple) else (record.args,):
                if isinstance(arg, str):
                    redacted.append(self._PATTERN.sub(r'\1[REDACTED]', arg))
                else:
                    redacted.append(arg)
            record.args = tuple(redacted) if isinstance(record.args, tuple) else redacted[0]
        return True


LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'redact_secrets': {
            '()': 'myproject.settings.SensitiveDataFilter',
        },
    },
    'formatters': {
        'standard': {
            'format': '[{asctime}] {levelname} {name}: {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'standard',
            'filters': ['redact_secrets'],
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO' if not DEBUG else 'INFO',
    },
    'loggers': {
        'django.request': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'predictor': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
