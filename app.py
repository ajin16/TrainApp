import os
import tempfile
import threading
import time
import click
from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from flask_migrate import Migrate
from sqlalchemy import inspect, text
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config, build_engine_options, ensure_database_exists, resolve_database_uri
from models import Station, db, utcnow_naive
from routes.admin_routes import admin_bp
from routes.auth_routes import auth_bp
from routes.rail_tools_routes import tools_bp
from routes.user_routes import user_bp
from services.booking_service import (
    MAX_ADVANCE_BOOKING_DAYS,
    archive_or_purge_old_transactions,
)
from services.chart_service import AUTO_CHART_HOURS_BEFORE, check_and_auto_prepare_charts
from services.i18n_service import get_active_languages, translate

migrate = Migrate()

_station_cache: dict = {"loaded_at": 0.0, "stations": []}
_daemon_started = False
_daemon_lock = threading.Lock()
_lock_file_handle = None


def _get_cached_stations() -> list[dict]:
    now = time.monotonic()
    if now - _station_cache["loaded_at"] < 120.0 and _station_cache["stations"]:
        return _station_cache["stations"]
    try:
        rows = Station.query.order_by(Station.name.asc()).all()
        items = [
            {
                "id": s.id,
                "code": s.code,
                "name": s.name,
                "city": s.city,
                "state": s.state,
                "label": f"{s.name} ({s.code})",
            }
            for s in rows
        ]
        _station_cache["stations"] = items
        _station_cache["loaded_at"] = now
        return items
    except Exception:
        return _station_cache["stations"]


def _run_safe_schema_sync(app: Flask) -> None:
    """Create missing tables safely (honoring SKIP_CREATE_ALL) and idempotently seed if empty."""
    with app.app_context():
        if str(os.environ.get("SKIP_CREATE_ALL", "")).lower() not in ("1", "true", "yes"):
            inspector = inspect(db.engine)
            existing = set(inspector.get_table_names())
            required_tables = set(db.metadata.tables.keys())
            if not required_tables.issubset(existing):
                db.create_all()

        if not app.config.get("TESTING"):
            from seed_data import seed_if_empty

            seed_if_empty()


def _acquire_daemon_leader_lock() -> bool:
    """Acquire an OS-level non-blocking leader lock so only one worker runs AutoChartDaemon."""
    global _lock_file_handle
    lock_path = os.path.join(tempfile.gettempdir(), "trainapp_autochart.lock")
    try:
        import fcntl

        fh = open(lock_path, "w")
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        _lock_file_handle = fh
        return True
    except ImportError:
        # Windows fallback using msvcrt non-blocking file lock
        try:
            import msvcrt

            fh = open(lock_path, "w")
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            _lock_file_handle = fh
            return True
        except Exception:
            return False
    except Exception:
        return False


def _start_auto_chart_daemon(app: Flask) -> None:
    global _daemon_started
    if app.config.get("TESTING"):
        return
    if str(os.environ.get("DISABLE_AUTO_CHART", "")).lower() in ("1", "true", "yes"):
        return
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return

    with _daemon_lock:
        if _daemon_started:
            return
        if not _acquire_daemon_leader_lock():
            return
        _daemon_started = True

        def _loop():
            time.sleep(8)
            while True:
                try:
                    with app.app_context():
                        check_and_auto_prepare_charts(hours_before=AUTO_CHART_HOURS_BEFORE)
                        archive_or_purge_old_transactions(retention_days=5, purge=False)
                except Exception as exc:
                    app.logger.warning("AutoChartDaemon cycle error: %s", exc)
                time.sleep(60)

        t = threading.Thread(target=_loop, name="AutoChartDaemon", daemon=True)
        t.start()


def register_cli_commands(app: Flask) -> None:
    @app.cli.command("auto-chart")
    @click.option("--hours", default=AUTO_CHART_HOURS_BEFORE, type=int)
    def auto_chart_cmd(hours):
        """Trigger automated T-8h reservation chart preparation."""
        prepared = check_and_auto_prepare_charts(hours_before=hours)
        click.echo(f"Auto-chart completed: {len(prepared)} train run(s) prepared.")

    @app.cli.command("archive-transactions")
    @click.option("--days", default=5, type=int)
    @click.option("--purge", is_flag=True, default=False)
    def archive_transactions_cmd(days, purge):
        """Archive or purge booking records older than N days."""
        res = archive_or_purge_old_transactions(retention_days=days, purge=purge)
        click.echo(
            f"Retention completed (days={days}): archived={res['archived']}, purged={res['purged']}."
        )

    @app.cli.command("delete-old-history")
    @click.option("--days", default=5, type=int)
    def delete_old_history_cmd(days):
        """Permanently purge booking history older than N days."""
        res = archive_or_purge_old_transactions(retention_days=days, purge=True)
        click.echo(f"Purged {res['purged']} booking record(s) older than {days} days.")


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    if "SQLALCHEMY_DATABASE_URI" not in app.config or not app.config["SQLALCHEMY_DATABASE_URI"]:
        app.config["SQLALCHEMY_DATABASE_URI"] = resolve_database_uri()
    if "SQLALCHEMY_ENGINE_OPTIONS" not in app.config:
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = build_engine_options()

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    db.init_app(app)
    migrate.init_app(app, db)

    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(tools_bp)
    app.register_blueprint(admin_bp)

    register_cli_commands(app)

    @app.before_request
    def enforce_inactivity_timeout():
        if request.path.startswith("/static/") or request.path == "/health":
            return None
        if session.get("user_id"):
            now_ts = time.time()
            last_act = session.get("last_activity")
            if last_act is not None and (now_ts - float(last_act)) > 300.0:
                session.clear()
                return redirect(url_for("auth.login", reason="timeout"))
            session["last_activity"] = now_ts
            session.permanent = True
        return None

    @app.after_request
    def add_security_and_cache_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("X-XSS-Protection", "1; mode=block")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "public, max-age=86400"
        return response

    @app.context_processor
    def inject_globals():
        lang = session.get("lang", "en")
        return {
            "all_stations": _get_cached_stations(),
            "active_languages": get_active_languages(),
            "current_lang": lang,
            "t": lambda key, default=None: translate(key, lang, default),
            "arp_max_days": MAX_ADVANCE_BOOKING_DAYS,
            "app_version": app.config.get("APP_VERSION", "2.12.2"),
            "channel_mode": session.get("channel_mode", "WEB"),
        }

    @app.route("/health")
    def health():
        try:
            db.session.execute(text("SELECT 1"))
            return (
                jsonify(
                    {
                        "status": "healthy",
                        "database": "connected",
                        "platform": "IRCTC RailCloud",
                        "version": app.config.get("APP_VERSION", "2.12.2"),
                        "timestamp": utcnow_naive().isoformat(),
                    }
                ),
                200,
            )
        except Exception as exc:
            return (
                jsonify(
                    {
                        "status": "unhealthy",
                        "database": "error",
                        "error": str(exc),
                        "version": app.config.get("APP_VERSION", "2.12.2"),
                        "timestamp": utcnow_naive().isoformat(),
                    }
                ),
                503,
            )

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/404.html", code=403, message="Access Restricted"), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html", code=404, message="Page Not Found"), 404

    @app.errorhandler(500)
    def server_error(_err):
        return render_template("errors/500.html"), 500

    if not app.config.get("TESTING"):
        if str(os.environ.get("SKIP_STARTUP_DB_SYNC", "")).lower() not in (
            "1",
            "true",
            "yes",
        ):
            try:
                _run_safe_schema_sync(app)
            except Exception as exc:
                app.logger.warning("Startup schema sync skipped: %s", exc)
        _start_auto_chart_daemon(app)

    return app


def bootstrap_database() -> None:
    """Explicit CLI/build bootstrapper: ensure DB exists, create schema, run migrations, and seed."""
    from flask_migrate import upgrade as alembic_upgrade

    uri = resolve_database_uri()
    ensure_database_exists(uri)
    prev_disable = os.environ.get("DISABLE_AUTO_CHART")
    prev_skip_sync = os.environ.get("SKIP_STARTUP_DB_SYNC")
    os.environ["DISABLE_AUTO_CHART"] = "1"
    os.environ["SKIP_STARTUP_DB_SYNC"] = "1"
    try:
        application = create_app()
        with application.app_context():
            if str(os.environ.get("SKIP_CREATE_ALL", "")).lower() not in (
                "1",
                "true",
                "yes",
            ):
                db.create_all()
            migrations_dir = os.path.join(os.path.dirname(__file__), "migrations")
            if os.path.isdir(migrations_dir):
                alembic_upgrade(directory=migrations_dir)
            from seed_data import seed_if_empty

            seed_if_empty()
    finally:
        if prev_disable is None:
            os.environ.pop("DISABLE_AUTO_CHART", None)
        else:
            os.environ["DISABLE_AUTO_CHART"] = prev_disable
        if prev_skip_sync is None:
            os.environ.pop("SKIP_STARTUP_DB_SYNC", None)
        else:
            os.environ["SKIP_STARTUP_DB_SYNC"] = prev_skip_sync


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
