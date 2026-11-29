"""
IRCTC Ecosystem Blueprint:
Handles Multilingual Language Selection, Rail Connect Channel Toggle,
Master Passenger List, e-Wallet & UPI AutoPay, E-Catering / Pantry / Rail Neer,
Station Stays & Executive Lounges, Air & Bus, Hotels, Tour Packages & Luxury Trains,
Co-Branded Credit Cards & Loyalty, Rail Madad Integration, and Ask Disha 2.0 API.
"""
from datetime import datetime, date, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
from models import (
    db, User, Station, Language, Booking, MasterPassenger, Wallet, WalletTransaction,
    AutopayMandate, CateringOutlet, CateringOrder, StationFacility, FacilityBooking,
    TransportService, MultimodalBooking, Hotel, HotelBooking, TourPackage, TourBooking,
    CreditCardProduct, UserLoyaltyAccount, RailMadadComplaint
)
from routes.user_routes import login_required
from services.ecosystem_service import (
    get_master_passengers, add_master_passenger, delete_master_passenger,
    get_or_create_wallet, topup_wallet, create_autopay_mandate, toggle_autopay_mandate,
    verify_pnr_for_catering, get_catering_catalog, place_catering_order,
    get_station_facilities, book_station_facility,
    search_transport_services, book_transport_service,
    search_hotels, book_hotel,
    get_tour_packages, book_tour_package,
    get_or_create_loyalty_account, apply_cobranded_card, redeem_lounge_pass,
    submit_rail_madad_complaint
)
from services.disha_service import process_disha_query, get_disha_history

eco_bp = Blueprint('eco', __name__)


def _block_admin_passenger_action():
    if session.get('role') == 'admin':
        flash("Administrator accounts manage operations via the Operations Control Center.", "warning")
        return redirect(url_for('admin.ecosystem_console'))
    return None


# ==============================================================================
# LANGUAGE & CHANNEL MODE
# ==============================================================================

@eco_bp.route('/set-language/<string:lang_code>')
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


@eco_bp.route('/channel-mode/<string:mode>')
def set_channel_mode(mode):
    mode_up = mode.upper()
    if mode_up in ('WEB', 'RAIL_CONNECT_APP'):
        session['channel_mode'] = mode_up
        if mode_up == 'RAIL_CONNECT_APP':
            return redirect(url_for('user.rail_connect_portal'))
    return redirect(url_for('user.index'))


# ==============================================================================
# 1. MASTER PASSENGER LIST & IRCTC e-WALLET / UPI AUTOPAY
# ==============================================================================

@eco_bp.route('/master-passengers', methods=['GET', 'POST'])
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
            food = request.form.get('food_preference', 'Veg')
            id_type = request.form.get('id_card_type', 'Aadhaar')
            id_num = request.form.get('id_card_number', '').strip()
            if not name or not age.isdigit():
                flash("Please provide a valid Passenger Name and Age.", "warning")
            else:
                add_master_passenger(session['user_id'], name, age, gender, berth, food, id_type, id_num)
                flash(f"'{name}' saved to Master Passenger List for 1-Tap Tatkal Checkout!", "success")
        return redirect(url_for('eco.master_passengers'))

    passengers = get_master_passengers(session['user_id'])
    return render_template('ecosystem/master_passengers.html', passengers=passengers)


@eco_bp.route('/wallet', methods=['GET', 'POST'])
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
        return redirect(url_for('eco.wallet_portal'))

    transactions = WalletTransaction.query.filter_by(wallet_id=wallet.id).order_by(WalletTransaction.created_at.desc()).limit(25).all()
    mandates = AutopayMandate.query.filter_by(user_id=session['user_id']).order_by(AutopayMandate.created_at.desc()).all()
    return render_template('ecosystem/wallet.html', wallet=wallet, transactions=transactions, mandates=mandates)


# ==============================================================================
# 2. CATERING & FOOD SERVICES (E-CATERING, PANTRY, FOOD PLAZA, RAIL NEER)
# ==============================================================================

@eco_bp.route('/catering', methods=['GET', 'POST'])
def catering():
    if request.method == 'POST':
        if 'user_id' not in session:
            flash("Please log in to place a Food on Track / Catering order.", "warning")
            return redirect(url_for('auth.login'))
        redir = _block_admin_passenger_action()
        if redir:
            return redir

        outlet_id = request.form.get('outlet_id')
        pnr = request.form.get('pnr', '').strip()
        delivery_station_id = request.form.get('delivery_station_id')
        coach_seat = request.form.get('coach_seat', '').strip()
        payment_method = request.form.get('payment_method', 'EWALLET')

        quantities = {}
        for k, v in request.form.items():
            if k.startswith('qty_') and v.isdigit() and int(v) > 0:
                item_id = k.replace('qty_', '')
                quantities[item_id] = int(v)

        ok, msg, _ = place_catering_order(
            user_id=session['user_id'],
            outlet_id=outlet_id,
            item_quantities=quantities,
            pnr=pnr,
            delivery_station_id=delivery_station_id,
            coach_seat=coach_seat,
            payment_method=payment_method
        )
        flash(msg, "success" if ok else "danger")
        return redirect(url_for('eco.catering', pnr=pnr))

    pnr_query = request.args.get('pnr', '').strip()
    category_filter = request.args.get('category', '').strip()
    station_filter = request.args.get('station_id', '').strip()

    pnr_booking = None
    pnr_error = None
    if pnr_query:
        pnr_booking, outlets, pnr_error = verify_pnr_for_catering(pnr_query)
    else:
        outlets = get_catering_catalog(
            category=category_filter or None,
            station_id=station_filter or None
        )

    stations = Station.query.order_by(Station.name).all()
    my_orders = []
    wallet = None
    if session.get('user_id') and session.get('role') != 'admin':
        my_orders = CateringOrder.query.filter_by(user_id=session['user_id']).order_by(CateringOrder.created_at.desc()).limit(10).all()
        wallet = get_or_create_wallet(session['user_id'])

    return render_template(
        'ecosystem/catering.html',
        outlets=outlets,
        stations=stations,
        pnr_query=pnr_query,
        pnr_booking=pnr_booking,
        pnr_error=pnr_error,
        category_filter=category_filter,
        station_filter=station_filter,
        my_orders=my_orders,
        wallet=wallet
    )


# ==============================================================================
# 3. STATION STAYS & EXECUTIVE LOUNGES
# ==============================================================================

@eco_bp.route('/stays', methods=['GET', 'POST'])
def station_stays():
    if request.method == 'POST':
        if 'user_id' not in session:
            flash("Please log in to book Retiring Rooms or Executive Lounges.", "warning")
            return redirect(url_for('auth.login'))
        redir = _block_admin_passenger_action()
        if redir:
            return redir

        facility_id = request.form.get('facility_id')
        pnr = request.form.get('pnr', '').strip()
        duration_type = request.form.get('duration_type', 'HOURLY')
        duration_hours = request.form.get('duration_hours', '3')
        guests_count = request.form.get('guests_count', '1')
        check_in_str = request.form.get('check_in_time', '')
        payment_method = request.form.get('payment_method', 'UPI')

        try:
            check_in_dt = datetime.strptime(check_in_str, '%Y-%m-%dT%H:%M') if check_in_str else datetime.now() + timedelta(hours=2)
        except ValueError:
            check_in_dt = datetime.now() + timedelta(hours=2)

        ok, msg, _ = book_station_facility(
            user_id=session['user_id'],
            facility_id=facility_id,
            pnr=pnr,
            duration_type=duration_type,
            duration_hours=duration_hours,
            check_in_dt=check_in_dt,
            guests_count=guests_count,
            payment_method=payment_method
        )
        flash(msg, "success" if ok else "danger")
        return redirect(url_for('eco.station_stays'))

    station_id = request.args.get('station_id', '')
    facility_type = request.args.get('facility_type', '')
    facilities = get_station_facilities(station_id or None, facility_type or None)
    facility_station_ids = sorted({f.station_id for f in StationFacility.query.filter_by(is_active=True).all()})
    hub_stations = Station.query.filter(Station.id.in_(facility_station_ids)).order_by(Station.name).all() if facility_station_ids else []

    my_stays = []
    loyalty = None
    wallet = None
    if session.get('user_id') and session.get('role') != 'admin':
        my_stays = FacilityBooking.query.filter_by(user_id=session['user_id']).order_by(FacilityBooking.created_at.desc()).limit(10).all()
        loyalty = get_or_create_loyalty_account(session['user_id'])
        wallet = get_or_create_wallet(session['user_id'])

    return render_template(
        'ecosystem/stays.html',
        facilities=facilities,
        hub_stations=hub_stations,
        station_id=station_id,
        facility_type=facility_type,
        my_stays=my_stays,
        loyalty=loyalty,
        wallet=wallet,
        default_checkin=(datetime.now() + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M')
    )


# ==============================================================================
# 4. TOURISM & MULTI-MODAL TRAVEL (AIR & BUS, HOTELS, PACKAGES & LUXURY TRAINS)
# ==============================================================================

@eco_bp.route('/air-bus', methods=['GET', 'POST'])
def air_bus():
    if request.method == 'POST':
        if 'user_id' not in session:
            flash("Please log in to book Flights or Intercity Buses.", "warning")
            return redirect(url_for('auth.login'))
        redir = _block_admin_passenger_action()
        if redir:
            return redir

        service_id = request.form.get('service_id')
        travel_date_str = request.form.get('travel_date', (date.today() + timedelta(days=2)).strftime('%Y-%m-%d'))
        pax_name = request.form.get('passenger_name', session.get('full_name', 'Passenger'))
        pax_age = request.form.get('passenger_age', '30')
        pax_gender = request.form.get('passenger_gender', 'Male')
        seats = request.form.get('seats_booked', '1')
        payment_method = request.form.get('payment_method', 'UPI')

        try:
            t_date = datetime.strptime(travel_date_str, '%Y-%m-%d').date()
        except ValueError:
            t_date = date.today() + timedelta(days=2)

        ok, msg, _ = book_transport_service(
            session['user_id'], service_id, t_date, pax_name, pax_age, pax_gender, seats, payment_method
        )
        flash(msg, "success" if ok else "danger")
        return redirect(url_for('eco.air_bus'))

    mode = request.args.get('mode', '')
    origin = request.args.get('origin', '').strip()
    destination = request.args.get('destination', '').strip()
    services = search_transport_services(mode or None, origin or None, destination or None)

    my_bookings = []
    if session.get('user_id') and session.get('role') != 'admin':
        my_bookings = MultimodalBooking.query.filter_by(user_id=session['user_id']).order_by(MultimodalBooking.created_at.desc()).limit(10).all()

    return render_template(
        'ecosystem/air_bus.html',
        services=services,
        mode=mode,
        origin=origin,
        destination=destination,
        my_bookings=my_bookings,
        default_date=(date.today() + timedelta(days=2)).strftime('%Y-%m-%d')
    )


@eco_bp.route('/hotels', methods=['GET', 'POST'])
def hotels():
    if request.method == 'POST':
        if 'user_id' not in session:
            flash("Please log in to book IRCTC Hotels.", "warning")
            return redirect(url_for('auth.login'))
        redir = _block_admin_passenger_action()
        if redir:
            return redir

        hotel_id = request.form.get('hotel_id')
        ci_str = request.form.get('check_in_date', '')
        co_str = request.form.get('check_out_date', '')
        rooms = request.form.get('rooms_count', '1')
        guests = request.form.get('guests_count', '2')
        guest_name = request.form.get('guest_name', session.get('full_name', 'Guest'))
        payment_method = request.form.get('payment_method', 'UPI')

        try:
            ci = datetime.strptime(ci_str, '%Y-%m-%d').date()
            co = datetime.strptime(co_str, '%Y-%m-%d').date()
        except ValueError:
            ci = date.today() + timedelta(days=2)
            co = ci + timedelta(days=2)

        ok, msg, _ = book_hotel(session['user_id'], hotel_id, ci, co, rooms, guests, guest_name, payment_method)
        flash(msg, "success" if ok else "danger")
        return redirect(url_for('eco.hotels'))

    city = request.args.get('city', '').strip()
    tier = request.args.get('tier', '').strip()
    hotels_list = search_hotels(city or None, tier or None)
    cities = sorted({h.city for h in Hotel.query.filter_by(is_active=True).all()})

    my_hotel_bookings = []
    if session.get('user_id') and session.get('role') != 'admin':
        my_hotel_bookings = HotelBooking.query.filter_by(user_id=session['user_id']).order_by(HotelBooking.created_at.desc()).limit(10).all()

    return render_template(
        'ecosystem/hotels.html',
        hotels=hotels_list,
        cities=cities,
        city=city,
        tier=tier,
        my_hotel_bookings=my_hotel_bookings,
        default_checkin=(date.today() + timedelta(days=2)).strftime('%Y-%m-%d'),
        default_checkout=(date.today() + timedelta(days=4)).strftime('%Y-%m-%d')
    )


@eco_bp.route('/tourism', methods=['GET', 'POST'])
def tourism_packages():
    if request.method == 'POST':
        if 'user_id' not in session:
            flash("Please log in to book Tour Packages or Luxury Trains.", "warning")
            return redirect(url_for('auth.login'))
        redir = _block_admin_passenger_action()
        if redir:
            return redir

        pkg_id = request.form.get('package_id')
        travelers = request.form.get('travelers_count', '2')
        lead_name = request.form.get('lead_passenger_name', session.get('full_name', 'Guest'))
        cabin_tier = request.form.get('cabin_or_tier', 'Deluxe Comfort')
        payment_method = request.form.get('payment_method', 'UPI')

        ok, msg, _ = book_tour_package(session['user_id'], pkg_id, travelers, lead_name, cabin_tier, payment_method)
        flash(msg, "success" if ok else "danger")
        return redirect(url_for('eco.tourism_packages'))

    category = request.args.get('category', '').strip()
    packages = get_tour_packages(category or None)

    my_tour_bookings = []
    if session.get('user_id') and session.get('role') != 'admin':
        my_tour_bookings = TourBooking.query.filter_by(user_id=session['user_id']).order_by(TourBooking.created_at.desc()).limit(10).all()

    return render_template(
        'ecosystem/tourism.html',
        packages=packages,
        category=category,
        my_tour_bookings=my_tour_bookings
    )


# ==============================================================================
# 5. CO-BRANDED CREDIT CARDS, LOYALTY & RAIL MADAD INTEGRATION
# ==============================================================================

@eco_bp.route('/loyalty', methods=['GET', 'POST'])
def loyalty_cards():
    products = CreditCardProduct.query.filter_by(is_active=True).all()
    account = None
    if session.get('user_id') and session.get('role') != 'admin':
        account = get_or_create_loyalty_account(session['user_id'])

    if request.method == 'POST':
        if 'user_id' not in session:
            flash("Please log in to apply for an IRCTC Co-Branded Credit Card.", "warning")
            return redirect(url_for('auth.login'))
        redir = _block_admin_passenger_action()
        if redir:
            return redir

        card_id = request.form.get('card_product_id')
        ok, msg, _ = apply_cobranded_card(session['user_id'], card_id)
        flash(msg, "success" if ok else "danger")
        return redirect(url_for('eco.loyalty_cards'))

    return render_template('ecosystem/loyalty.html', products=products, account=account)


@eco_bp.route('/rail-madad', methods=['GET', 'POST'])
def rail_madad():
    if request.method == 'POST':
        category = request.form.get('incident_category', 'Coach Cleanliness')
        description = request.form.get('description', '').strip()
        phone = request.form.get('contact_phone', '').strip()
        pnr = request.form.get('pnr', '').strip()
        train_no = request.form.get('train_number', '').strip()
        coach_seat = request.form.get('coach_seat', '').strip()
        priority = request.form.get('priority', 'NORMAL')

        if not description or not phone:
            flash("Please enter complaint description and valid contact mobile number.", "warning")
            return redirect(url_for('eco.rail_madad'))

        comp = submit_rail_madad_complaint(
            user_id=session.get('user_id'),
            incident_category=category,
            description=description,
            contact_phone=phone,
            pnr=pnr,
            train_number=train_no,
            coach_seat=coach_seat,
            priority=priority
        )
        flash(
            f"Rail Madad Ticket Registered! Ref: {comp.reference_no} | Assigned Unit: {comp.assigned_unit}",
            "success"
        )
        return redirect(url_for('eco.rail_madad', ref=comp.reference_no))

    track_ref = request.args.get('ref', '').strip()
    tracked_complaint = RailMadadComplaint.query.filter_by(reference_no=track_ref).first() if track_ref else None
    my_complaints = []
    if session.get('user_id') and session.get('role') != 'admin':
        my_complaints = RailMadadComplaint.query.filter_by(user_id=session['user_id']).order_by(RailMadadComplaint.created_at.desc()).limit(10).all()

    return render_template(
        'ecosystem/rail_madad.html',
        track_ref=track_ref,
        tracked_complaint=tracked_complaint,
        my_complaints=my_complaints
    )


# ==============================================================================
# 6. ASK DISHA 2.0 AI ASSISTANT API
# ==============================================================================

@eco_bp.route('/api/ask-disha/chat', methods=['POST'])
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


@eco_bp.route('/api/ask-disha/history', methods=['GET'])
def ask_disha_history():
    history = get_disha_history(user_id=session.get('user_id'), session_token=session.get('disha_token'))
    return jsonify({'history': history}), 200
