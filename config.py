import os
from pathlib import Path
from datetime import timedelta
from dotenv import load_dotenv

# Load environment variables from .env file (if present)
basedir = Path(__file__).resolve().parent
load_dotenv(basedir / '.env')

class Config:
    # Flask Secret Key
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')

    # Session security configuration
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=5)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', 'False').lower() in ('true', '1')

    # MySQL connection parameters (loaded from environment variables with common platform aliases)
    MYSQL_HOST = os.getenv('MYSQL_HOST') or os.getenv('MYSQLHOST') or os.getenv('DB_HOST')
    MYSQL_USER = os.getenv('MYSQL_USER') or os.getenv('MYSQLUSER') or os.getenv('DB_USER')
    MYSQL_PORT = os.getenv('MYSQL_PORT') or os.getenv('MYSQLPORT') or os.getenv('DB_PORT') or '3306'
    MYSQL_PASSWORD = os.getenv('MYSQL_PASSWORD') or os.getenv('MYSQLPASSWORD') or os.getenv('DB_PASSWORD')
    MYSQL_DATABASE = (
        os.getenv('MYSQL_DATABASE') or os.getenv('MYSQLDATABASE') or
        os.getenv('DB_NAME') or os.getenv('MYSQL_DB')
    )
    MYSQL_SSL_DISABLED = os.getenv('MYSQL_SSL_DISABLED', 'False').lower() in ('true', '1')

    # Resolve database URL
    _db_url = (
        os.getenv('DATABASE_URL') or
        os.getenv('DATABASE_URI') or
        os.getenv('MYSQL_URL') or
        os.getenv('SQLALCHEMY_DATABASE_URI')
    )

    if not _db_url:
        if MYSQL_HOST and MYSQL_USER and MYSQL_PASSWORD and MYSQL_DATABASE:
            ssl_param = 'True' if MYSQL_SSL_DISABLED else 'False'
            _db_url = (
                f"mysql+mysqlconnector://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}"
                f"?ssl_disabled={ssl_param}"
            )
        else:
            missing = [
                k for k, v in [
                    ('MYSQL_HOST', MYSQL_HOST),
                    ('MYSQL_USER', MYSQL_USER),
                    ('MYSQL_PASSWORD', MYSQL_PASSWORD),
                    ('MYSQL_DATABASE', MYSQL_DATABASE),
                ] if not v
            ]
            raise RuntimeError(
                f"Database connection configuration missing ({', '.join(missing)})! "
                "Add DATABASE_URL or MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, and MYSQL_DATABASE "
                "to your Render / cloud Environment Variables."
            )

    # Normalize driver prefixes for SQLAlchemy compatibility
    if _db_url.startswith('postgres://'):
        _db_url = _db_url.replace('postgres://', 'postgresql://', 1)
    elif _db_url.startswith('mysql://'):
        _db_url = _db_url.replace('mysql://', 'mysql+mysqlconnector://', 1)
    elif _db_url.startswith('sqlite'):
        raise RuntimeError("SQLite is disabled. Configure a MySQL or PostgreSQL database connection.")

    SQLALCHEMY_DATABASE_URI = _db_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Production-ready resilient connection pooling
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_recycle': int(os.getenv('DB_POOL_RECYCLE', '280')),
        'pool_pre_ping': True,
        'pool_size': int(os.getenv('DB_POOL_SIZE', '10')),
        'max_overflow': int(os.getenv('DB_MAX_OVERFLOW', '20')),
        'pool_timeout': int(os.getenv('DB_POOL_TIMEOUT', '30')),
    }

    # Render / web server port configuration
    PORT = int(os.getenv('PORT', 5000))
