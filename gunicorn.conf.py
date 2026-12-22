"""Gunicorn configuration tuned for low-memory environments (512 MB - 4 GB RAM)."""

import os

bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"
workers = int(os.getenv('WEB_CONCURRENCY', '1'))
threads = int(os.getenv('GUNICORN_THREADS', '4'))
worker_class = 'gthread'
timeout = 60
graceful_timeout = 30
keepalive = 5
max_requests = 800
max_requests_jitter = 100
accesslog = '-'
errorlog = '-'
loglevel = 'info'
