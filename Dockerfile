# Aiven Apps / Aiven Runtime Production Containerfile (Dockerfile)
FROM python:3.12-slim

# Prevent Python bytecode files, bufferless logs for Aiven log streams, and align with Aiven HTTP proxy port
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    FLASK_DEBUG=0 \
    MYSQL_SSL_DISABLED=False \
    WEB_CONCURRENCY=2 \
    GUNICORN_THREADS=2 \
    DB_POOL_SIZE=5 \
    DB_MAX_OVERFLOW=5

WORKDIR /app

# Create non-root runtime user
RUN groupadd --system appgroup && useradd --system --gid appgroup --create-home appuser

# Install Python dependencies first for layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY --chown=appuser:appgroup . .

USER appuser

# Aiven Runtime automatically extracts the HTTP listening port from EXPOSE
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8080\")}/health')"

CMD ["gunicorn", "--config", "gunicorn.conf.py", "app:app"]
