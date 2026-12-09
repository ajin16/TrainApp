"""
Render Production Gunicorn Configuration for IRCTC Train Booking Engine
Tuned for 512MB+ Render Web Services with compact Aiven MySQL pooling.
"""
import os

# Render dynamically assigns $PORT (defaults to 10000)
bind = f"0.0.0.0:{os.getenv('PORT', '10000')}"

# Compact worker + threaded execution for Render memory & MySQL connection limits
workers = int(os.getenv('WEB_CONCURRENCY', '2'))
threads = int(os.getenv('GUNICORN_THREADS', '4'))
worker_class = 'gthread'

# Periodic worker recycling avoids long-running RSS growth
max_requests = int(os.getenv('GUNICORN_MAX_REQUESTS', '1000'))
max_requests_jitter = 100

# Timeouts & Keep-Alive
timeout = int(os.getenv('GUNICORN_TIMEOUT', '120'))
keepalive = int(os.getenv('GUNICORN_KEEPALIVE', '5'))
graceful_timeout = 30

# Render captures stdout/stderr logs cleanly
accesslog = '-'
errorlog = '-'
loglevel = os.getenv('GUNICORN_LOGLEVEL', 'info')
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s (%(D)s us)'

# Must remain False so each forked worker establishes its own SSL MySQL pool
preload_app = False
capture_output = True
