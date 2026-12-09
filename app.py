import os
import threading
import time
from datetime import datetime, date, timedelta, time as dtime
import click
from flask import Flask, request, session, redirect, url_for, flash, render_template, jsonify
from flask_migrate import Migrate
from werkzeug.middleware.proxy_fix import ProxyFix
from config import Config
from models import db, Station
from routes.auth_routes import auth_bp
from routes.user_routes import user_bp
from routes.admin_routes import admin_bp
from routes.rail_tools_routes import tools_bp
from services.i18n_service import get_supported_languages, translate

APP_VERSION = '2.12.2'
migrate = Migrate()


def create_app(test_config=None, testing=False):
    app = Flask(__name__)
    # Respect X-Forwarded-Proto/Host from Render's edge HTTPS reverse proxy
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if testing or app.config.get('TESTING'):
        app.config['TESTING'] = True

    db.init_app(app)
    migrate.init_app(app, db)

    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(tools_bp)

    # In-memory station cache with 120-second TTL to reduce MySQL load under Render concurrency
    _station_cache = {'time': 0.0, 'data': []}

    @app.before_request
    def check_inactivity_timeout():
        """Auto log off active sessions after 5 minutes of inactivity."""
        if request.path.startswith('/static') or request.path == '/health':
            return
        if 'user_id' in session:
            now = time.time()
            last_activity = session.get('last_activity')
            if last_activity and (now - last_activity > 300):
                session.clear()
                flash("You have been automatically logged out due to 5 minutes of inactivity.", "warning")
                return redirect(url_for('auth.login', reason='timeout'))
            session['last_activity'] = now

    @app.context_processor
    def inject_globals():
        now = datetime.now()
        is_tatkal_open = now.time() >= dtime(10, 0)
        curr_time = time.time()
        if curr_time - _station_cache['time'] > 120 or not _station_cache['data']:
            try:
                _station_cache['data'] = Station.query.order_by(Station.name).all() if db.engine else []
                _station_cache['time'] = curr_time
            except Exception:
                pass

        current_lang = session.get('lang', 'en')
        supported_langs = []
        try:
            supported_langs = get_supported_languages()
        except Exception:
            pass

        def t(key, default_text=None):
            return translate(key, lang_code=current_lang, fallback=default_text)

        return {
            'all_stations': _station_cache['data'],
            'server_now': now,
            'is_tatkal_open': is_tatkal_open,
            'tatkal_open_time_str': '10:00 AM',
            'arp_max_days': 14,
            'max_journey_date': (date.today() + timedelta(days=14)).strftime('%Y-%m-%d'),
            'tomorrow_date_str': (date.today() + timedelta(days=1)).strftime('%Y-%m-%d'),
            'supported_languages': supported_langs,
            'current_lang': current_lang,
            'channel_mode': session.get('channel_mode', 'WEB'),
            'app_version': APP_VERSION,
            't': t
        }

    @app.after_request
    def apply_security_and_cache_headers(response):
        """Apply OWASP security headers and static asset browser caching for Render."""
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        if request.path.startswith('/static/'):
            response.headers['Cache-Control'] = 'public, max-age=86400'
        return response

    @app.route('/health')
    def health_check():
        """Render Health Check endpoint validating live database connectivity."""
        try:
            db.session.execute(db.text('SELECT 1'))
            return jsonify({
                'status': 'healthy',
                'database': 'connected',
                'platform': 'render' if os.getenv('RENDER') else 'cloud',
                'version': APP_VERSION,
                'timestamp': datetime.now().isoformat()
            }), 200
        except Exception as e:
            return jsonify({
                'status': 'unhealthy',
                'database': 'disconnected',
                'error': str(e)
            }), 503

    @app.errorhandler(404)
    def handle_404(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def handle_500(e):
        db.session.rollback()
        return render_template('errors/500.html'), 500

    @app.template_filter('datetimeformat')
    def datetimeformat(value, format='%d-%b-%Y %H:%M'):
        if value is None:
            return ""
        return value.strftime(format)

    @app.cli.command('archive-transactions')
    @click.option('--days', default=5, help='Number of retention days (default: 5)')
    @click.option('--purge', is_flag=True, default=False, help='Permanently delete instead of marking archived')
    def archive_transactions_command(days, purge):
        from services.booking_service import archive_or_purge_old_transactions
        count = archive_or_purge_old_transactions(retention_days=days, purge=purge)
        action = "Permanently purged" if purge else "Archived"
        click.echo(f"Retention Job: {action} {count} transactions older than {days} days.")

    @app.cli.command('delete-old-history')
    @click.option('--days', default=5, help='Number of retention days (default: 5)')
    def delete_old_history_command(days):
        from services.booking_service import delete_old_booking_history
        count = delete_old_booking_history(days=days)
        click.echo(f"History Purge: Deleted {count} booking history records older than {days} days.")

    @app.cli.command('auto-chart')
    @click.option('--hours', default=8, help='Hours before origin departure (default: 8)')
    def auto_chart_command(hours):
        from services.chart_service import check_and_auto_prepare_charts
        res = check_and_auto_prepare_charts(hours_before=hours)
        click.echo(f"Auto-Charting Completed: Generated {res['count']} reservation chart(s).")

    # Startup initialization (bypassed in Render runtime when build.sh already ran flask db upgrade & seed_data.py)
    with app.app_context():
        if not app.config.get('TESTING') and os.environ.get('SKIP_CREATE_ALL', '0') != '1':
            if os.environ.get('AUTO_MIGRATE', '1') == '1':
                try:
                    from flask_migrate import upgrade as alembic_upgrade
                    alembic_upgrade()
                except Exception:
                    pass
                db.create_all()
        if not app.config.get('TESTING') and os.environ.get('AUTO_SEED', '1') == '1':
            from seed_data import seed_if_empty
            seed_if_empty(app)

    if not app.config.get('TESTING') and os.environ.get('DISABLE_AUTO_CHART', '0') != '1':
        _start_auto_chart_daemon(app)

    return app


def _acquire_daemon_leader_lock():
    """Ensure only one Gunicorn worker on Render Linux runs the 60s background chart daemon."""
    try:
        import fcntl
        lock_file = open('/tmp/trainapp_autochart.lock', 'w')
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock_file
    except ImportError:
        return True
    except Exception:
        return None


def _start_auto_chart_daemon(app):
    """Background daemon thread running T-8h charting and 5-day retention cleanup every 60s."""
    lock_handle = _acquire_daemon_leader_lock()
    if lock_handle is None:
        return

    def daemon_loop():
        app._autochart_lock = lock_handle
        time.sleep(8)
        while True:
            try:
                with app.app_context():
                    from services.chart_service import check_and_auto_prepare_charts
                    from services.booking_service import delete_old_booking_history
                    check_and_auto_prepare_charts(hours_before=8)
                    delete_old_booking_history(days=5)
            except Exception:
                pass
            time.sleep(60)

    daemon_thread = threading.Thread(target=daemon_loop, daemon=True, name="AutoChartDaemon")
    daemon_thread.start()


# Gunicorn entry point (gunicorn --config gunicorn.conf.py app:app)
app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', '0') == '1'
    app.run(debug=debug, host='0.0.0.0', port=port)
