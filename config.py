import os
from pathlib import Path
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from dotenv import load_dotenv

# Load environment variables from local .env when running locally (Render injects env vars natively)
basedir = Path(__file__).resolve().parent
load_dotenv(basedir / '.env')


def resolve_database_uri(env=None):
    """
    Build and normalize the SQLAlchemy URI from Render DATABASE_URL or
    cloud MySQL credentials (MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DATABASE).
    """
    e = env if env is not None else os.environ

    mysql_host = e.get('MYSQL_HOST') or e.get('MYSQLHOST') or e.get('DB_HOST')
    mysql_user = e.get('MYSQL_USER') or e.get('MYSQLUSER') or e.get('DB_USER')
    mysql_port = e.get('MYSQL_PORT') or e.get('MYSQLPORT') or e.get('DB_PORT') or '3306'
    mysql_password = e.get('MYSQL_PASSWORD') or e.get('MYSQLPASSWORD') or e.get('DB_PASSWORD')
    mysql_database = (
        e.get('MYSQL_DATABASE') or e.get('MYSQLDATABASE') or
        e.get('DB_NAME') or e.get('MYSQL_DB')
    )
    ssl_disabled_env = str(e.get('MYSQL_SSL_DISABLED', 'False')).lower() in ('true', '1')

    raw_url = (
        e.get('DATABASE_URL') or
        e.get('MYSQL_URL') or
        e.get('MYSQL_URI') or
        e.get('DATABASE_URI') or
        e.get('SQLALCHEMY_DATABASE_URI')
    )

    if raw_url:
        if raw_url.startswith('postgres://'):
            raw_url = raw_url.replace('postgres://', 'postgresql://', 1)
        elif raw_url.startswith('mysql://'):
            raw_url = raw_url.replace('mysql://', 'mysql+mysqlconnector://', 1)
        elif raw_url.startswith('sqlite'):
            raise RuntimeError("SQLite is disabled. Configure a MySQL or PostgreSQL database connection.")

        if raw_url.startswith('mysql+mysqlconnector://'):
            parts = urlsplit(raw_url)
            path = parts.path
            if mysql_database and path in ('', '/', '/defaultdb'):
                path = f"/{mysql_database}"

            query_items = []
            has_ssl_disabled = False
            inferred_ssl_disabled = ssl_disabled_env
            for k, v in parse_qsl(parts.query, keep_blank_values=True):
                kl = k.lower()
                if kl == 'ssl-mode':
                    inferred_ssl_disabled = (v.upper() == 'DISABLED')
                    continue
                if kl == 'ssl_disabled':
                    has_ssl_disabled = True
                query_items.append((k, v))

            if not has_ssl_disabled:
                query_items.append(('ssl_disabled', 'True' if inferred_ssl_disabled else 'False'))

            raw_url = urlunsplit((parts.scheme, parts.netloc, path, urlencode(query_items), parts.fragment))

        return raw_url

    if mysql_host and mysql_user and mysql_password and mysql_database:
        ssl_param = 'True' if ssl_disabled_env else 'False'
        return (
            f"mysql+mysqlconnector://{mysql_user}:{mysql_password}@{mysql_host}:{mysql_port}/{mysql_database}"
            f"?ssl_disabled={ssl_param}"
        )

    missing = [
        k for k, v in [
            ('MYSQL_HOST', mysql_host),
            ('MYSQL_USER', mysql_user),
            ('MYSQL_PASSWORD', mysql_password),
            ('MYSQL_DATABASE', mysql_database),
        ] if not v
    ]
    raise RuntimeError(
        f"Database connection configuration missing ({', '.join(missing)})! "
        "Set DATABASE_URL or MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, and MYSQL_DATABASE "
        "in your Render Service Environment Variables."
    )


class Config:
    IS_RENDER = bool(os.getenv('RENDER'))
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')

    # Session security (HTTPS cookie default enabled automatically on Render)
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=5)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    _cookie_secure_default = 'True' if IS_RENDER else 'False'
    SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', _cookie_secure_default).lower() in ('true', '1')

    # Browser caching for CSS / JS static assets
    SEND_FILE_MAX_AGE_DEFAULT = int(os.getenv('SEND_FILE_MAX_AGE_DEFAULT', '86400'))

    # Cloud MySQL parameters
    MYSQL_HOST = os.getenv('MYSQL_HOST') or os.getenv('MYSQLHOST') or os.getenv('DB_HOST')
    MYSQL_USER = os.getenv('MYSQL_USER') or os.getenv('MYSQLUSER') or os.getenv('DB_USER')
    MYSQL_PORT = os.getenv('MYSQL_PORT') or os.getenv('MYSQLPORT') or os.getenv('DB_PORT') or '3306'
    MYSQL_PASSWORD = os.getenv('MYSQL_PASSWORD') or os.getenv('MYSQLPASSWORD') or os.getenv('DB_PASSWORD')
    MYSQL_DATABASE = (
        os.getenv('MYSQL_DATABASE') or os.getenv('MYSQLDATABASE') or
        os.getenv('DB_NAME') or os.getenv('MYSQL_DB')
    )
    MYSQL_SSL_DISABLED = os.getenv('MYSQL_SSL_DISABLED', 'False').lower() in ('true', '1')

    SQLALCHEMY_DATABASE_URI = resolve_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Compact, cloud-resilient pool tuned for Render workers + Aiven MySQL
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_recycle': int(os.getenv('DB_POOL_RECYCLE', '280')),
        'pool_pre_ping': True,
        'pool_use_lifo': True,
        'pool_size': int(os.getenv('DB_POOL_SIZE', '4')),
        'max_overflow': int(os.getenv('DB_MAX_OVERFLOW', '4')),
        'pool_timeout': int(os.getenv('DB_POOL_TIMEOUT', '30')),
    }

    # Render web server port (Render injects $PORT=10000 by default)
    PORT = int(os.getenv('PORT', 10000))
