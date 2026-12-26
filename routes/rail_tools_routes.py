import json
import uuid
from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for

from models import AssistantLog, Language, MasterPassenger, User, db
from routes.decorators import passenger_only
from services.disha_service import process_disha_query
from services.wallet_service import (
    add_master_passenger,
    create_autopay_mandate,
    delete_master_passenger,
    get_or_create_wallet,
    toggle_autopay_mandate,
    topup_wallet,
)

tools_bp = Blueprint("tools", __name__)


@tools_bp.route("/set-language/<lang_code>")
def set_language(lang_code):
    lang = Language.query.filter_by(code=lang_code, is_active=True).first()
    if not lang:
        flash("Selected language is not available.", "warning")
        return redirect(request.referrer or url_for("user.index"))

    session["lang"] = lang.code
    if session.get("user_id"):
        user = db.session.get(User, session["user_id"])
        if user:
            user.preferred_language = lang.code
            db.session.commit()

    flash(f"Display language switched to {lang.name} ({lang.native_name}).", "info")
    return redirect(request.referrer or url_for("user.index"))


@tools_bp.route("/channel-mode/<mode>")
def channel_mode(mode):
    normalized = (mode or "WEB").upper()
    if normalized not in ("WEB", "RAIL_CONNECT_APP"):
        normalized = "WEB"
    session["channel_mode"] = normalized
    if normalized == "RAIL_CONNECT_APP":
        return redirect(url_for("user.rail_connect"))
    return redirect(url_for("user.index"))


@tools_bp.route("/master-passengers", methods=["GET", "POST"])
@passenger_only
def master_passengers():
    user_id = session["user_id"]

    if request.method == "POST":
        action = request.form.get("action", "add")
        if action == "delete":
            mp_id = request.form.get("mp_id", type=int)
            if mp_id and delete_master_passenger(user_id, mp_id):
                flash("Saved passenger removed from Master List.", "info")
            else:
                flash("Passenger entry not found.", "warning")
            return redirect(url_for("tools.master_passengers"))

        try:
            mp = add_master_passenger(
                user_id=user_id,
                name=request.form.get("name", ""),
                age=request.form.get("age", type=int) or 0,
                gender=request.form.get("gender", "Male"),
                berth_preference=request.form.get("berth_preference", "No Preference"),
                food_preference=request.form.get("food_preference", "Veg"),
                id_card_type=request.form.get("id_card_type"),
                id_card_number=request.form.get("id_card_number"),
            )
            tag = " (Senior Citizen Priority)" if mp.is_senior_citizen else ""
            flash(f"Saved {mp.name}{tag} to Master Passenger List.", "success")
        except ValueError as exc:
            flash(str(exc), "danger")
        return redirect(url_for("tools.master_passengers"))

    passengers = (
        MasterPassenger.query.filter_by(user_id=user_id)
        .order_by(MasterPassenger.created_at.desc())
        .all()
    )
    return render_template("user/master_passengers.html", passengers=passengers)


@tools_bp.route("/wallet", methods=["GET", "POST"])
@passenger_only
def wallet():
    user_id = session["user_id"]
    user_wallet = get_or_create_wallet(user_id)

    if request.method == "POST":
        action = request.form.get("action", "")
        try:
            if action == "topup":
                amount = float(request.form.get("amount", 0))
                tx = topup_wallet(user_id, amount)
                flash(
                    f"₹{tx.amount:.2f} added to IRCTC e-Wallet (Ref: {tx.tx_ref}).",
                    "success",
                )
            elif action == "add_mandate":
                mandate = create_autopay_mandate(
                    user_id=user_id,
                    upi_id=request.form.get("upi_id", ""),
                    bank_name=request.form.get("bank_name", ""),
                    max_limit=float(request.form.get("max_limit", 15000)),
                )
                flash(
                    f"UPI AutoPay Mandate {mandate.mandate_ref} ({mandate.upi_id}) authorized!",
                    "success",
                )
            elif action == "toggle_mandate":
                mandate_id = request.form.get("mandate_id", type=int)
                mandate = toggle_autopay_mandate(user_id, mandate_id)
                state_str = "activated" if mandate.is_active else "paused"
                flash(f"Mandate {mandate.mandate_ref} {state_str}.", "info")
        except ValueError as exc:
            flash(str(exc), "danger")
        return redirect(url_for("tools.wallet"))

    user = db.session.get(User, user_id)
    transactions = user_wallet.transactions[:25]
    mandates = sorted(user.autopay_mandates, key=lambda m: m.id, reverse=True)
    return render_template(
        "user/wallet.html",
        wallet=user_wallet,
        transactions=transactions,
        mandates=mandates,
    )


@tools_bp.route("/api/ask-disha/chat", methods=["POST"])
def ask_disha_chat():
    data = request.get_json(silent=True) or {}
    message = data.get("message") if isinstance(data, dict) else None
    if message is None:
        message = request.form.get("message", "")

    token = session.get("disha_token")
    if not token:
        token = uuid.uuid4().hex
        session["disha_token"] = token

    res = process_disha_query(
        user_id=session.get("user_id"),
        session_token=token,
        message=message,
    )
    return jsonify(res), 200


@tools_bp.route("/api/ask-disha/history", methods=["GET"])
def ask_disha_history():
    user_id = session.get("user_id")
    token = session.get("disha_token")
    if not user_id and not token:
        return jsonify({"history": []}), 200

    query = AssistantLog.query
    if user_id:
        query = query.filter_by(user_id=user_id)
    else:
        query = query.filter_by(session_token=token)

    logs = query.order_by(AssistantLog.created_at.desc()).limit(15).all()
    logs.reverse()
    history = [
        {
            "user_message": l.user_message,
            "bot_reply": l.bot_reply,
            "detected_intent": l.detected_intent,
            "action": json.loads(l.action_payload) if l.action_payload else None,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]
    return jsonify({"history": history}), 200
