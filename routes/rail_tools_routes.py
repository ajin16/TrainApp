"""
Passenger Rail Tools Blueprint:
Multilingual UI selector, Rail Connect Mobile Portal mode switch,
Master Passenger List, IRCTC e-Wallet & UPI AutoPay, and Ask Disha 2.0 Rail API.
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
from models import db, User, Language, WalletTransaction, AutopayMandate
from routes.user_routes import login_required
from services.wallet_service import (
    get_master_passengers, add_master_passenger, delete_master_passenger,
    get_or_create_wallet, topup_wallet, create_autopay_mandate, toggle_autopay_mandate
)
from services.disha_service import process_disha_query, get_disha_history

tools_bp = Blueprint('tools', __name__)


def _block_admin_passenger_action():
    if session.get('role') == 'admin':
        flash("Administrator accounts manage operations via the Operations Control Center.", "warning")
        return redirect(url_for('admin.dashboard'))
    return None


@tools_bp.route('/set-language/<string:lang_code>')
def set_language(lang_code):
    lang = Language.query.filter_by(code=lang_code, is_active=True).first()
    if lang:
        session['lang'] = lang.code
        if session.get('user_id'):
            user = db.session.get(User, session['user_id'])
            if user:
                user.preferred_language = lang.code
                db.session.commit()
        flash(f"Language switched to {lang.name} ({lang.native_name}).", "info")
    ref = request.referrer
    if ref:
        return redirect(ref)
    return redirect(url_for('user.index'))


@tools_bp.route('/channel-mode/<string:mode>')
def set_channel_mode(mode):
    mode_up = mode.upper()
    if mode_up in ('WEB', 'RAIL_CONNECT_APP'):
        session['channel_mode'] = mode_up
        if mode_up == 'RAIL_CONNECT_APP':
            return redirect(url_for('user.rail_connect_portal'))
    return redirect(url_for('user.index'))


@tools_bp.route('/master-passengers', methods=['GET', 'POST'])
@login_required
def master_passengers():
    redir = _block_admin_passenger_action()
    if redir:
        return redir

    if request.method == 'POST':
        action = request.form.get('action', 'add')
        if action == 'delete':
            mp_id = request.form.get('mp_id', type=int)
            if mp_id and delete_master_passenger(session['user_id'], mp_id):
                flash("Passenger removed from Master Passenger List.", "info")
        else:
            name = request.form.get('name', '').strip()
            age = request.form.get('age', '30')
            gender = request.form.get('gender', 'Male')
            berth = request.form.get('berth_preference', 'No Preference')
            id_type = request.form.get('id_card_type', 'Aadhaar')
            id_num = request.form.get('id_card_number', '').strip()
            if not name or not age.isdigit():
                flash("Please provide a valid Passenger Name and Age.", "warning")
            else:
                add_master_passenger(session['user_id'], name, age, gender, berth, id_type, id_num)
                flash(f"'{name}' saved to Master Passenger List for 1-Tap Tatkal Checkout!", "success")
        return redirect(url_for('tools.master_passengers'))

    passengers = get_master_passengers(session['user_id'])
    return render_template('user/master_passengers.html', passengers=passengers)


@tools_bp.route('/wallet', methods=['GET', 'POST'])
@login_required
def wallet_portal():
    redir = _block_admin_passenger_action()
    if redir:
        return redir

    wallet = get_or_create_wallet(session['user_id'])
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'topup':
            amt = request.form.get('amount', '0')
            try:
                ok, msg, _ = topup_wallet(session['user_id'], float(amt))
                flash(msg, "success" if ok else "danger")
            except ValueError:
                flash("Invalid top-up amount.", "danger")
        elif action == 'add_autopay':
            upi_id = request.form.get('upi_id', '')
            bank_name = request.form.get('bank_name', 'SBI UPI AutoPay')
            max_limit = request.form.get('max_limit', '15000')
            ok, msg, _ = create_autopay_mandate(session['user_id'], upi_id, bank_name, max_limit)
            flash(msg, "success" if ok else "danger")
        elif action == 'toggle_autopay':
            m_id = request.form.get('mandate_id', type=int)
            if m_id and toggle_autopay_mandate(session['user_id'], m_id):
                flash("UPI AutoPay mandate status updated.", "info")
        return redirect(url_for('tools.wallet_portal'))

    transactions = WalletTransaction.query.filter_by(wallet_id=wallet.id).order_by(WalletTransaction.created_at.desc()).limit(25).all()
    mandates = AutopayMandate.query.filter_by(user_id=session['user_id']).order_by(AutopayMandate.created_at.desc()).all()
    return render_template('user/wallet.html', wallet=wallet, transactions=transactions, mandates=mandates)


@tools_bp.route('/api/ask-disha/chat', methods=['POST'])
def ask_disha_chat():
    data = request.get_json(silent=True) or {}
    message = data.get('message', '').strip()
    if not message:
        return jsonify({'error': 'Message is required'}), 400

    sess_tok = session.get('disha_token')
    if not sess_tok:
        import uuid
        sess_tok = uuid.uuid4().hex[:20]
        session['disha_token'] = sess_tok

    res = process_disha_query(message, user_id=session.get('user_id'), session_token=sess_tok)
    return jsonify(res), 200


@tools_bp.route('/api/ask-disha/history', methods=['GET'])
def ask_disha_history():
    history = get_disha_history(user_id=session.get('user_id'), session_token=session.get('disha_token'))
    return jsonify({'history': history}), 200
