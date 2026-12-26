import time
from urllib.parse import urlparse
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy import or_

from models import User, db
from services.wallet_service import get_or_create_wallet

auth_bp = Blueprint("auth", __name__)


def _is_safe_redirect(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.netloc and not parsed.scheme and target.startswith("/")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        if session.get("role") == "admin":
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("user.index"))

    if request.args.get("reason") == "timeout":
        flash(
            "Your session timed out after 5 minutes of inactivity. Please sign in again.",
            "warning",
        )

    if request.method == "POST":
        identifier = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        next_url = request.form.get("next") or request.args.get("next")

        if not identifier or not password:
            flash("Username/email and password are required.", "danger")
            return render_template("auth/login.html", next_url=next_url)

        user = User.query.filter(
            or_(User.username == identifier, User.email.ilike(identifier))
        ).first()

        if not user or not user.check_password(password):
            flash("Invalid credentials. Please check your username and password.", "danger")
            return render_template("auth/login.html", next_url=next_url)

        session.clear()
        session.permanent = True
        session["user_id"] = user.id
        session["username"] = user.username
        session["full_name"] = user.full_name
        session["role"] = user.role
        session["lang"] = user.preferred_language or "en"
        session["last_activity"] = time.time()

        flash(f"Welcome back, {user.full_name}!", "success")
        if user.role == "admin":
            return redirect(url_for("admin.dashboard"))

        if _is_safe_redirect(next_url) and not next_url.startswith("/admin"):
            return redirect(next_url)
        return redirect(url_for("user.index"))

    return render_template("auth/login.html", next_url=request.args.get("next"))


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("user.index"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        full_name = (request.form.get("full_name") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        if not username or not email or not full_name or not password:
            flash("All required fields must be filled.", "danger")
            return render_template("auth/register.html")

        if confirm_password and password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register.html")

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("auth/register.html")

        if username.lower() == "admin":
            flash("That username is reserved.", "danger")
            return render_template("auth/register.html")

        existing = User.query.filter(
            or_(User.username == username, User.email == email)
        ).first()
        if existing:
            flash("Username or email is already registered.", "danger")
            return render_template("auth/register.html")

        user = User(
            username=username,
            email=email,
            full_name=full_name,
            phone=phone or None,
            role="user",
            preferred_language=session.get("lang", "en"),
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        get_or_create_wallet(user.id)

        session.clear()
        session.permanent = True
        session["user_id"] = user.id
        session["username"] = user.username
        session["full_name"] = user.full_name
        session["role"] = "user"
        session["lang"] = user.preferred_language
        session["last_activity"] = time.time()

        flash(
            "Registration successful! Your passenger account and IRCTC e-Wallet are ready.",
            "success",
        )
        return redirect(url_for("user.index"))

    return render_template("auth/register.html")


@auth_bp.route("/logout")
def logout():
    reason = request.args.get("reason")
    session.clear()
    if reason == "timeout":
        return redirect(url_for("auth.login", reason="timeout"))
    flash("You have been safely logged out.", "info")
    return redirect(url_for("auth.login"))
