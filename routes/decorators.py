from functools import wraps
from flask import abort, flash, redirect, request, session, url_for


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return f(*args, **kwargs)

    return decorated


def passenger_only(f):
    """Ensure strict workspace separation: Admin accounts cannot access passenger booking/wallet tools."""

    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in with a passenger account to continue.", "warning")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        if session.get("role") == "admin":
            flash(
                "Administrator accounts operate exclusively in Railway Operations Control and cannot book passenger tickets or use e-Wallets.",
                "warning",
            )
            return redirect(url_for("admin.dashboard"))
        return f(*args, **kwargs)

    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            flash("Administrator authentication required.", "warning")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        if session.get("role") != "admin":
            abort(403)
        return f(*args, **kwargs)

    return decorated
