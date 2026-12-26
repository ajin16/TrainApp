import os
from datetime import timedelta
from urllib.parse import parse_qsl, quote_plus, urlencode, urlparse, urlunparse
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def load_environment() -> None:
    """Load local .env files and Render secret files with proper precedence."""
    preserved_port = os.environ.get("PORT")

    local_env = os.path.join(BASE_DIR, ".env")
    render_env = os.path.join(BASE_DIR, ".env.render")
    if os.path.exists(local_env):
        load_dotenv(local_env, override=False)
    elif os.path.exists(render_env):
        load_dotenv(render_env, override=False)

    # Render Secret Files override local defaults while preserving injected $PORT.
    secret_candidates = ["/etc/secrets/.env", "/etc/secrets/.env.render"]
    if os.environ.get("RENDER") or any(os.path.exists(p) for p in secret_candidates):
        for secret_path in secret_candidates:
            if os.path.exists(secret_path):
                load_dotenv(secret_path, override=True)

    if preserved_port:
        os.environ["PORT"] = preserved_port


def _extract_pg_env(env: dict | os._Environ | None = None) -> dict:
    """Extract discrete PostgreSQL environment configuration."""
    source = env if env is not None else os.environ
    host = (source.get("DB_HOST") or source.get("PGHOST") or "").strip()
    user = (source.get("DB_USER") or source.get("PGUSER") or "").strip()
    password = source.get("DB_PASSWORD") or source.get("PGPASSWORD") or ""
    port = (source.get("DB_PORT") or source.get("PGPORT") or "5432").strip()
    name = (source.get("DB_NAME") or source.get("PGDATABASE") or "defaultdb").strip()
    sslmode = (source.get("DB_SSLMODE") or source.get("PGSSLMODE") or "require").strip()
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "name": name,
        "sslmode": sslmode,
    }


def normalize_postgres_uri(raw_uri: str, default_sslmode: str = "require") -> str:
    """Normalize PostgreSQL URLs to postgresql:// and enforce sslmode=require."""
    if not raw_uri or not str(raw_uri).strip():
        raise RuntimeError("Database URI cannot be empty.")

    uri = str(raw_uri).strip()
    lower_uri = uri.lower()
    if lower_uri.startswith("sqlite") or lower_uri.startswith("mysql"):
        raise RuntimeError(
            f"Unsupported database dialect '{uri.split(':', 1)[0]}'. "
            "IRCTC RailCloud requires Cloud PostgreSQL."
        )

    if uri.startswith("postgres://"):
        uri = "postgresql://" + uri[len("postgres://"):]

    if not uri.startswith("postgresql://") and not uri.startswith("postgresql+"):
        raise RuntimeError(
            f"Unsupported database URI scheme in '{uri}'. Expected PostgreSQL URI."
        )

    parsed = urlparse(uri)
    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if "sslmode" not in query_params or not query_params["sslmode"]:
        query_params["sslmode"] = default_sslmode or "require"

    new_query = urlencode(query_params)
    return urlunparse(parsed._replace(query=new_query))


def resolve_database_uri(env: dict | None = None) -> str:
    """
    Resolve Cloud PostgreSQL SQLAlchemy URI in strict priority order:
    1. Explicit DB_HOST + DB_USER + DB_PASSWORD
    2. URL variables (DATABASE_URL, POSTGRES_URL, POSTGRESQL_URL, DATABASE_URI, SQLALCHEMY_DATABASE_URI)
    3. Individual PGHOST / PGUSER / PGPASSWORD fallback
    Rejects sqlite:// and mysql:// URLs with RuntimeError.
    """
    source = env if env is not None else os.environ

    # Check if any URL env var explicitly supplies an invalid dialect (reject fast)
    url_keys = (
        "DATABASE_URL",
        "POSTGRES_URL",
        "POSTGRESQL_URL",
        "DATABASE_URI",
        "SQLALCHEMY_DATABASE_URI",
    )
    for key in url_keys:
        val = (source.get(key) or "").strip()
        if val and (val.lower().startswith("sqlite") or val.lower().startswith("mysql")):
            raise RuntimeError(
                f"Unsupported database URL in {key}: local SQLite/MySQL is prohibited."
            )

    # 1. Explicit DB_* variables
    db_host = (source.get("DB_HOST") or "").strip()
    db_user = (source.get("DB_USER") or "").strip()
    db_password = source.get("DB_PASSWORD") or ""
    if db_host and db_user and db_password:
        db_port = (source.get("DB_PORT") or "5432").strip()
        db_name = (source.get("DB_NAME") or "defaultdb").strip()
        db_sslmode = (source.get("DB_SSLMODE") or "require").strip()
        user_enc = quote_plus(db_user)
        pass_enc = quote_plus(db_password)
        raw_uri = (
            f"postgresql://{user_enc}:{pass_enc}@{db_host}:{db_port}/{db_name}"
            f"?sslmode={db_sslmode}"
        )
        return normalize_postgres_uri(raw_uri, default_sslmode=db_sslmode)

    # 2. URL variables
    explicit_sslmode = (source.get("DB_SSLMODE") or source.get("PGSSLMODE") or "").strip()
    for key in url_keys:
        val = (source.get(key) or "").strip()
        if val:
            return normalize_postgres_uri(
                val, default_sslmode=explicit_sslmode or "require"
            )

    # 3. PGHOST / PGUSER / PGPASSWORD fallback
    pg = _extract_pg_env(source)
    if pg["host"] and pg["user"] and pg["password"]:
        user_enc = quote_plus(pg["user"])
        pass_enc = quote_plus(pg["password"])
        raw_uri = (
            f"postgresql://{user_enc}:{pass_enc}@{pg['host']}:{pg['port']}/{pg['name']}"
            f"?sslmode={pg['sslmode']}"
        )
        return normalize_postgres_uri(raw_uri, default_sslmode=pg["sslmode"])

    raise RuntimeError(
        "PostgreSQL configuration missing. Set DB_HOST/DB_USER/DB_PASSWORD or DATABASE_URL."
    )


def ensure_database_exists(uri: str | None = None) -> bool:
    """Create the target PostgreSQL database if it does not yet exist."""
    import psycopg2
    from psycopg2 import sql

    target_uri = normalize_postgres_uri(uri) if uri else resolve_database_uri()
    parsed = urlparse(target_uri)
    target_db = parsed.path.lstrip("/") or "defaultdb"

    # Try connecting directly to target DB first
    try:
        conn = psycopg2.connect(target_uri, connect_timeout=10)
        conn.close()
        return True
    except psycopg2.OperationalError:
        pass

    # Fall back to maintenance DB ('defaultdb' or 'postgres') to create target_db
    for maint_db in ("defaultdb", "postgres"):
        if maint_db == target_db:
            continue
        maint_uri = urlunparse(parsed._replace(path=f"/{maint_db}"))
        try:
            conn = psycopg2.connect(maint_uri, connect_timeout=10)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db,))
                if not cur.fetchone():
                    cur.execute(
                        sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target_db))
                    )
            conn.close()
            return True
        except Exception:
            continue

    # Last attempt: re-raise direct connection error for caller visibility
    conn = psycopg2.connect(target_uri, connect_timeout=10)
    conn.close()
    return True


def _resolve_sslmode(source: dict | os._Environ) -> str:
    """Resolve PostgreSQL sslmode from explicit DB_SSLMODE/PGSSLMODE or URL query string."""
    explicit = (source.get("DB_SSLMODE") or source.get("PGSSLMODE") or "").strip()
    if explicit:
        return explicit

    if not ((source.get("DB_HOST") or "").strip() and (source.get("DB_USER") or "").strip() and source.get("DB_PASSWORD")):
        for key in (
            "DATABASE_URL",
            "POSTGRES_URL",
            "POSTGRESQL_URL",
            "DATABASE_URI",
            "SQLALCHEMY_DATABASE_URI",
        ):
            val = (source.get(key) or "").strip()
            if val:
                params = dict(parse_qsl(urlparse(val).query, keep_blank_values=True))
                if params.get("sslmode"):
                    return params["sslmode"].strip()
    return "require"


def build_engine_options(env: dict | None = None) -> dict:
    """Build SQLAlchemy pool & connection options tuned for external Cloud PostgreSQL."""
    source = env if env is not None else os.environ
    sslmode = _resolve_sslmode(source)
    return {
        "pool_size": int(source.get("DB_POOL_SIZE", 4)),
        "max_overflow": int(source.get("DB_MAX_OVERFLOW", 4)),
        "pool_timeout": int(source.get("DB_POOL_TIMEOUT", 30)),
        "pool_recycle": int(source.get("DB_POOL_RECYCLE", 280)),
        "pool_pre_ping": True,
        "pool_use_lifo": True,
        "connect_args": {
            "connect_timeout": int(source.get("DB_CONNECT_TIMEOUT", 10)),
            "sslmode": sslmode,
        },
    }


load_environment()


class Config:
    APP_VERSION = os.environ.get("APP_VERSION", "2.12.2")
    SECRET_KEY = os.environ.get("SECRET_KEY", "irctc-railcloud-secret-key-2026")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=5)
    SEND_FILE_MAX_AGE_DEFAULT = 86400
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = str(os.environ.get("RENDER", "")).lower() in (
        "1",
        "true",
        "yes",
    )

    @staticmethod
    def get_database_uri() -> str:
        return resolve_database_uri()

    @staticmethod
    def get_engine_options() -> dict:
        return build_engine_options()
