from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from datetime import datetime, date, timedelta, time
from models import db, Station, Train, Booking, Passenger, MasterPassenger, AutopayMandate, utcnow
from services.booking_service import (
    search_trains,
    get_class_availability,
    calculate_fare,
    book_ticket,
    get_chart_vacancies,
    find_alternate_trains_for_route,
    validate_advance_reservation_period,
    validate_tatkal_eligibility,
    validate_current_booking_eligibility,
    archive_or_purge_old_transactions,
    MAX_ADVANCE_BOOKING_DAYS,
    INSURANCE_PREMIUM_PER_PAX
)
from services.cancellation_service import cancel_passengers, calculate_cancellation_refund
from services.chart_service import opt_in_vikalp_for_booking
from services.ticket_service import get_ticket_summary
from services.ecosystem_service import get_or_create_wallet, get_or_create_loyalty_account

user_bp = Blueprint('user', __name__)


def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash("Please log in to access this page.", "warning")
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function


@user_bp.route('/')
def index():
    stations = Station.query.order_by(Station.name).all()
    today = date.today()
    today_str = today.strftime('%Y-%m-%d')
    max_date_str = (today + timedelta(days=MAX_ADVANCE_BOOKING_DAYS)).strftime('%Y-%m-%d')
    tomorrow_str = (today + timedelta(days=1)).strftime('%Y-%m-%d')
    is_tatkal_open = datetime.now().time() >= time(10, 0)
    return render_template(
        'user/index.html',
        stations=stations,
        today_str=today_str,
        max_date_str=max_date_str,
        tomorrow_str=tomorrow_str,
        is_tatkal_open=is_tatkal_open,
        arp_days=MAX_ADVANCE_BOOKING_DAYS
    )


@user_bp.route('/rail-connect')
def rail_connect_portal():
    """IRCTC Rail Connect Mobile App Experience (DB-backed Quick Search, 11 Languages, & Services)."""
    stations = Station.query.order_by(Station.name).all()
    today = date.today()
    wallet = None
    loyalty = None
    recent_bookings = []
    if session.get('user_id') and session.get('role') != 'admin':
        wallet = get_or_create_wallet(session['user_id'])
        loyalty = get_or_create_loyalty_account(session['user_id'])
        recent_bookings = Booking.query.filter_by(user_id=session['user_id']).order_by(Booking.booking_time.desc()).limit(3).all()

    return render_template(
        'user/rail_connect.html',
        stations=stations,
        today_str=today.strftime('%Y-%m-%d'),
        max_date_str=(today + timedelta(days=MAX_ADVANCE_BOOKING_DAYS)).strftime('%Y-%m-%d'),
        wallet=wallet,
        loyalty=loyalty,
        recent_bookings=recent_bookings
    )


@user_bp.route('/search', methods=['GET'])
def search():
    from_code = request.args.get('from_station', '').strip()
    to_code = request.args.get('to_station', '').strip()
    journey_date_str = request.args.get('journey_date', '').strip()
    quota = request.args.get('quota', 'GN').strip()

    if not from_code or not to_code or not journey_date_str:
        flash("Please select Source, Destination, and Journey Date.", "warning")
        return redirect(url_for('user.index'))

    try:
        journey_date = datetime.strptime(journey_date_str, '%Y-%m-%d').date()
    except ValueError:
        flash("Invalid date format.", "danger")
        return redirect(url_for('user.index'))

    is_arp_valid, arp_err = validate_advance_reservation_period(journey_date)
    if not is_arp_valid:
        flash(arp_err, "warning")
        return redirect(url_for('user.index'))

    tatkal_warning = None
    if quota in ('TQ', 'PT'):
        is_tatkal_valid, tatkal_err = validate_tatkal_eligibility(journey_date, quota)
        if not is_tatkal_valid:
            tatkal_warning = tatkal_err
            flash(tatkal_err, "warning")

    results, from_st, to_st = search_trains(from_code, to_code, journey_date, quota=quota)
    stations = Station.query.order_by(Station.name).all()

    today = date.today()
    max_date_str = (today + timedelta(days=MAX_ADVANCE_BOOKING_DAYS)).strftime('%Y-%m-%d')

    return render_template(
        'user/search_results.html',
        results=results,
        from_st=from_st,
        to_st=to_st,
        journey_date=journey_date_str,
        journey_date_obj=journey_date,
        quota=quota,
        stations=stations,
        tatkal_warning=tatkal_warning,
        max_date_str=max_date_str
    )


@user_bp.route('/chart-vacancy', methods=['GET'])
def chart_vacancy():
    """Live Chart Vacancy & Berth Selection Portal (fetches vacant berths from MySQL)."""
    trains = (
        Train.query.filter(
            Train.is_active == True,
            Train.source_station_id != Train.destination_station_id
        )
        .options(db.joinedload(Train.source_station), db.joinedload(Train.destination_station))
        .order_by(Train.train_number)
        .all()
    )
    train_id = request.args.get('train_id', type=int)
    j_date_str = request.args.get('journey_date', date.today().strftime('%Y-%m-%d'))
    only_lower = request.args.get('only_lower', '0') == '1'

    vacancy_data = None
    try:
        j_date = datetime.strptime(j_date_str, '%Y-%m-%d').date()
    except ValueError:
        j_date = date.today()
        j_date_str = j_date.strftime('%Y-%m-%d')

    if train_id:
        vacancy_data = get_chart_vacancies(train_id, j_date)
        if vacancy_data and only_lower:
            for cls_item in vacancy_data['classes']:
                cls_item['vacant_seats'] = [s for s in cls_item['vacant_seats'] if s['is_lower']]
                cls_item['vacant_count'] = len(cls_item['vacant_seats'])

    today = date.today()
    return render_template(
        'user/chart_vacancy.html',
        trains=trains,
        selected_train_id=train_id,
        journey_date=j_date_str,
        only_lower=only_lower,
        vacancy_data=vacancy_data,
        today_str=today.strftime('%Y-%m-%d'),
        max_date_str=(today + timedelta(days=MAX_ADVANCE_BOOKING_DAYS)).strftime('%Y-%m-%d')
    )


@user_bp.route('/book/<int:train_id>', methods=['GET', 'POST'])
@login_required
def book_form(train_id):
    if session.get('role') == 'admin':
        flash("Administrator accounts cannot book passenger tickets. Please manage train services in the Admin Operations Portal.", "warning")
        return redirect(url_for('admin.dashboard'))

    from_code = request.args.get('from', '')
    to_code = request.args.get('to', '')
    j_date_str = request.args.get('date', '')
    travel_class = request.args.get('class', 'SL')
    quota = request.args.get('quota', 'GN')
    preselected_seat = request.args.get('preferred_seat', '')

    train = Train.query.get_or_404(train_id)
    from_st = Station.query.filter_by(code=from_code).first_or_404()
    to_st = Station.query.filter_by(code=to_code).first_or_404()

    try:
        journey_date = datetime.strptime(j_date_str, '%Y-%m-%d').date()
    except ValueError:
        flash("Invalid journey date.", "danger")
        return redirect(url_for('user.index'))

    is_arp_valid, arp_err = validate_advance_reservation_period(journey_date)
    if not is_arp_valid:
        flash(arp_err, "danger")
        return redirect(url_for('user.search', from_station=from_code, to_station=to_code, journey_date=date.today().strftime('%Y-%m-%d')))

    avail = get_class_availability(train_id, journey_date, travel_class, quota=quota)

    src_r = next((r for r in train.routes if r.station_id == from_st.id), None)
    dst_r = next((r for r in train.routes if r.station_id == to_st.id), None)
    distance = dst_r.distance_km - src_r.distance_km if (src_r and dst_r) else 100.0

    dynamic_pt = 1.5
    if quota == 'PT' and avail['total_cnf'] > 0:
        dynamic_pt = round(1.5 + (avail['cnf_count'] / max(1, avail['total_cnf'])) * 0.5, 2)
    fare_info = calculate_fare(distance, travel_class, quota=quota, dynamic_pt_factor=dynamic_pt)

    # Fetch Master Passenger List and Alternate Trains for Vikalp directly from MySQL
    master_passengers = MasterPassenger.query.filter_by(user_id=session['user_id']).order_by(MasterPassenger.name).all()
    alternate_trains = find_alternate_trains_for_route(from_st.id, to_st.id, journey_date, exclude_train_id=train_id)

    # Fetch available vacant seats in this class for optional specific berth selection
    vacancies = get_chart_vacancies(train_id, journey_date)
    vacant_class_seats = []
    if vacancies:
        for vc in vacancies['classes']:
            if vc['travel_class'] == travel_class:
                vacant_class_seats = vc['vacant_seats'][:24]
                break

    if request.method == 'POST':
        selected_quota = request.form.get('quota', quota)
        names = request.form.getlist('p_name[]')
        ages = request.form.getlist('p_age[]')
        genders = request.form.getlist('p_gender[]')
        berths = request.form.getlist('p_berth[]')
        preferred_seats = request.form.getlist('p_seat[]')

        vikalp_opted = request.form.get('vikalp_opted') == '1'
        vikalp_train_ids = request.form.getlist('vikalp_trains')
        travel_insurance_opted = request.form.get('travel_insurance') == '1'
        nominee_name = request.form.get('nominee_name', '').strip() or 'Legal Heir'

        if selected_quota in ('TQ', 'PT'):
            is_tatkal_valid, tatkal_err = validate_tatkal_eligibility(journey_date, selected_quota)
            if not is_tatkal_valid:
                flash(tatkal_err, "danger")
                return render_template(
                    'user/book_ticket.html',
                    train=train, from_st=from_st, to_st=to_st, journey_date=journey_date,
                    travel_class=travel_class, quota=selected_quota, avail=avail, fare_info=fare_info,
                    distance=distance, master_passengers=master_passengers, alternate_trains=alternate_trains,
                    vacant_class_seats=vacant_class_seats, preselected_seat=preselected_seat,
                    insurance_per_pax=INSURANCE_PREMIUM_PER_PAX
                )

        if selected_quota == 'CB':
            is_cb_valid, cb_err = validate_current_booking_eligibility(train_id, journey_date, selected_quota)
            if not is_cb_valid:
                flash(cb_err, "danger")
                return render_template(
                    'user/book_ticket.html',
                    train=train, from_st=from_st, to_st=to_st, journey_date=journey_date,
                    travel_class=travel_class, quota=selected_quota, avail=avail, fare_info=fare_info,
                    distance=distance, master_passengers=master_passengers, alternate_trains=alternate_trains,
                    vacant_class_seats=vacant_class_seats, preselected_seat=preselected_seat,
                    insurance_per_pax=INSURANCE_PREMIUM_PER_PAX
                )

        passengers_data = []
        for i in range(len(names)):
            if names[i].strip():
                p_seat = preferred_seats[i].strip() if i < len(preferred_seats) else ''
                passengers_data.append({
                    'name': names[i].strip(),
                    'age': int(ages[i]) if i < len(ages) and ages[i].isdigit() else 25,
                    'gender': genders[i] if i < len(genders) else 'Male',
                    'berth_preference': berths[i] if i < len(berths) else 'No Preference',
                    'preferred_seat_no': int(p_seat) if p_seat.isdigit() else None
                })

        if not passengers_data:
            flash("Please add at least one passenger.", "warning")
            return redirect(request.url)

        final_fare_info = calculate_fare(distance, travel_class, quota=selected_quota, dynamic_pt_factor=dynamic_pt)
        ins_total = round(INSURANCE_PREMIUM_PER_PAX * len(passengers_data), 2) if travel_insurance_opted else 0.0
        base_total = round(final_fare_info['total_per_passenger'] * len(passengers_data), 2)

        session['pending_booking'] = {
            'train_id': train_id,
            'from_station_id': from_st.id,
            'to_station_id': to_st.id,
            'journey_date': j_date_str,
            'travel_class': travel_class,
            'quota': selected_quota,
            'passengers_data': passengers_data,
            'distance': distance,
            'fare_info': final_fare_info,
            'base_ticket_total': base_total,
            'insurance_opted': travel_insurance_opted,
            'insurance_premium': ins_total,
            'nominee_name': nominee_name,
            'vikalp_opted': vikalp_opted,
            'vikalp_train_ids': vikalp_train_ids,
            'booking_channel': session.get('channel_mode', 'WEB'),
            'total_fare': round(base_total + ins_total, 2)
        }
        return redirect(url_for('user.payment_mock'))

    return render_template(
        'user/book_ticket.html',
        train=train,
        from_st=from_st,
        to_st=to_st,
        journey_date=journey_date,
        travel_class=travel_class,
        quota=quota,
        avail=avail,
        fare_info=fare_info,
        distance=distance,
        master_passengers=master_passengers,
        alternate_trains=alternate_trains,
        vacant_class_seats=vacant_class_seats,
        preselected_seat=preselected_seat,
        insurance_per_pax=INSURANCE_PREMIUM_PER_PAX
    )


@user_bp.route('/payment', methods=['GET', 'POST'])
@login_required
def payment_mock():
    if session.get('role') == 'admin':
        return redirect(url_for('admin.dashboard'))
    pending = session.get('pending_booking')
    if not pending:
        flash("No active booking session found.", "warning")
        return redirect(url_for('user.index'))

    train = db.session.get(Train, pending['train_id'])
    from_st = db.session.get(Station, pending['from_station_id'])
    to_st = db.session.get(Station, pending['to_station_id'])

    wallet = get_or_create_wallet(session['user_id'])
    loyalty = get_or_create_loyalty_account(session['user_id'])
    autopay_mandates = AutopayMandate.query.filter_by(user_id=session['user_id'], is_active=True).all()

    if request.method == 'POST':
        payment_method = request.form.get('payment_method', 'UPI')
        redeem_pts = 0
        if request.form.get('redeem_loyalty') == '1':
            redeem_pts = int(request.form.get('loyalty_points_to_redeem', loyalty.points_balance) or 0)

        j_date = datetime.strptime(pending['journey_date'], '%Y-%m-%d').date()
        success, res = book_ticket(
            user_id=session['user_id'],
            train_id=pending['train_id'],
            from_station_id=pending['from_station_id'],
            to_station_id=pending['to_station_id'],
            journey_date=j_date,
            travel_class=pending['travel_class'],
            quota=pending['quota'],
            passengers_data=pending['passengers_data'],
            server_now=datetime.now(),
            booking_channel=pending.get('booking_channel', 'WEB'),
            payment_method=payment_method,
            vikalp_opted=pending.get('vikalp_opted', False),
            vikalp_train_ids=pending.get('vikalp_train_ids', []),
            travel_insurance_opted=pending.get('insurance_opted', False),
            nominee_name=pending.get('nominee_name'),
            loyalty_points_to_redeem=redeem_pts
        )

        if success:
            session.pop('pending_booking', None)
            flash(f"Ticket Booked Successfully! PNR: {res.pnr} | Payment: {payment_method}", "success")
            return redirect(url_for('user.ticket_detail', booking_id=res.id))
        else:
            flash(f"Booking Failed: {res}", "danger")
            return redirect(url_for('user.payment_mock'))

    return render_template(
        'user/payment_mock.html',
        pending=pending,
        train=train,
        from_st=from_st,
        to_st=to_st,
        wallet=wallet,
        loyalty=loyalty,
        autopay_mandates=autopay_mandates
    )


@user_bp.route('/vikalp/<int:booking_id>', methods=['POST'])
@login_required
def opt_in_vikalp(booking_id):
    """Enable Vikalp Alternate Train Accommodation on an existing Waitlisted PNR."""
    booking = Booking.query.get_or_404(booking_id)
    if booking.user_id != session['user_id'] and session.get('role') != 'admin':
        flash("Unauthorized access.", "danger")
        return redirect(url_for('user.my_bookings'))

    alt_ids = request.form.getlist('vikalp_trains')
    ok, msg = opt_in_vikalp_for_booking(booking_id, alt_ids)
    flash(msg, "success" if ok else "warning")
    return redirect(url_for('user.ticket_detail', booking_id=booking_id))


@user_bp.route('/pnr', methods=['GET', 'POST'])
def pnr_status():
    pnr_query = request.args.get('pnr', '').strip() or request.form.get('pnr', '').strip()
    booking_summary = None
    alternate_trains = []
    error_msg = None

    if pnr_query:
        booking = Booking.query.filter_by(pnr=pnr_query).first()
        if booking:
            booking_summary = get_ticket_summary(booking)
            if booking_summary['has_wl'] and not booking.chart_prepared:
                alternate_trains = find_alternate_trains_for_route(
                    booking.from_station_id, booking.to_station_id, booking.journey_date, exclude_train_id=booking.train_id
                )
        else:
            error_msg = f"No booking found for PNR: '{pnr_query}'."

    return render_template(
        'user/pnr_status.html',
        pnr_query=pnr_query,
        summary=booking_summary,
        alternate_trains=alternate_trains,
        error_msg=error_msg
    )


@user_bp.route('/my-bookings')
@login_required
def my_bookings():
    if session.get('role') == 'admin':
        return redirect(url_for('admin.bookings_list'))
    archive_or_purge_old_transactions(retention_days=5, purge=False)

    filter_type = request.args.get('filter', 'recent').strip().lower()
    cutoff_5_days = utcnow() - timedelta(days=5)

    base_query = Booking.query.filter_by(user_id=session['user_id'])
    recent_count = base_query.filter(Booking.is_archived == False, Booking.booking_time >= cutoff_5_days).count()
    archived_count = base_query.filter((Booking.is_archived == True) | (Booking.booking_time < cutoff_5_days)).count()
    total_count = base_query.count()

    load_options = (
        db.joinedload(Booking.train).joinedload(Train.routes),
        db.joinedload(Booking.from_station),
        db.joinedload(Booking.to_station),
        db.selectinload(Booking.passengers)
    )

    if filter_type == 'archived':
        bookings = base_query.options(*load_options).filter(
            (Booking.is_archived == True) | (Booking.booking_time < cutoff_5_days)
        ).order_by(Booking.booking_time.desc()).all()
    elif filter_type == 'all':
        bookings = base_query.options(*load_options).order_by(Booking.booking_time.desc()).all()
    else:
        filter_type = 'recent'
        bookings = base_query.options(*load_options).filter(
            Booking.is_archived == False,
            Booking.booking_time >= cutoff_5_days
        ).order_by(Booking.booking_time.desc()).all()

    summaries = [get_ticket_summary(b) for b in bookings]
    return render_template(
        'user/my_bookings.html',
        summaries=summaries,
        filter_type=filter_type,
        recent_count=recent_count,
        archived_count=archived_count,
        total_count=total_count,
        retention_days=5
    )


@user_bp.route('/ticket/<int:booking_id>')
@login_required
def ticket_detail(booking_id):
    booking = Booking.query.options(
        db.joinedload(Booking.train).joinedload(Train.routes),
        db.joinedload(Booking.from_station),
        db.joinedload(Booking.to_station),
        db.selectinload(Booking.passengers)
    ).filter_by(id=booking_id).first_or_404()

    if booking.user_id != session['user_id'] and session.get('role') != 'admin':
        flash("Unauthorized access to ticket.", "danger")
        return redirect(url_for('user.my_bookings'))

    summary = get_ticket_summary(booking)
    alternate_trains = []
    if summary['has_wl'] and not booking.chart_prepared:
        alternate_trains = find_alternate_trains_for_route(
            booking.from_station_id, booking.to_station_id, booking.journey_date, exclude_train_id=booking.train_id
        )
    return render_template('user/ticket_detail.html', summary=summary, alternate_trains=alternate_trains)


@user_bp.route('/cancel/<int:booking_id>', methods=['GET', 'POST'])
@login_required
def cancel_ticket_form(booking_id):
    booking = Booking.query.get_or_404(booking_id)
    if booking.user_id != session['user_id'] and session.get('role') != 'admin':
        flash("Unauthorized access.", "danger")
        return redirect(url_for('user.my_bookings'))

    if booking.status == 'CANCELLED':
        flash("This booking is already fully cancelled.", "info")
        return redirect(url_for('user.ticket_detail', booking_id=booking_id))

    if booking.chart_prepared:
        flash("Cannot cancel tickets after chart preparation.", "warning")
        return redirect(url_for('user.ticket_detail', booking_id=booking_id))

    fare_per_passenger = booking.total_fare / max(1, len(booking.passengers))
    active_passengers = [p for p in booking.passengers if not p.is_cancelled]

    if request.method == 'POST':
        p_ids = request.form.getlist('passenger_ids')
        p_ids = [int(pid) for pid in p_ids if pid.isdigit()]

        if not p_ids:
            flash("Please select at least one passenger to cancel.", "warning")
            return redirect(url_for('user.cancel_ticket_form', booking_id=booking_id))

        success, msg, total_refund = cancel_passengers(booking_id, p_ids)
        flash(msg, "success" if success else "danger")
        return redirect(url_for('user.ticket_detail', booking_id=booking_id))

    passenger_refund_previews = []
    for p in active_passengers:
        fee, refund = calculate_cancellation_refund(booking.travel_class, p.current_status, fare_per_passenger)
        passenger_refund_previews.append({
            'passenger': p,
            'fee': fee,
            'refund': refund
        })

    return render_template(
        'user/cancel_ticket.html',
        booking=booking,
        previews=passenger_refund_previews
    )


@user_bp.route('/train-schedule', methods=['GET'])
@user_bp.route('/train-schedule/<string:train_number>', methods=['GET'])
def train_schedule(train_number=None):
    query_num = train_number or request.args.get('train_number', '').strip()
    selected_train = None
    schedule_details = []
    error_msg = None

    all_trains = (
        Train.query.filter(
            Train.is_active == True,
            Train.source_station_id != Train.destination_station_id
        )
        .options(db.joinedload(Train.source_station), db.joinedload(Train.destination_station))
        .order_by(Train.train_number)
        .all()
    )

    if query_num:
        selected_train = Train.query.filter(
            (Train.train_number == query_num) | (Train.name.ilike(f"%{query_num}%"))
        ).first()

        if selected_train:
            for route in selected_train.routes:
                halt_mins = "--"
                if route.arrival_time != '--:--' and route.departure_time != '--:--':
                    try:
                        arr_t = datetime.strptime(route.arrival_time, '%H:%M')
                        dep_t = datetime.strptime(route.departure_time, '%H:%M')
                        diff = int((dep_t - arr_t).total_seconds() / 60)
                        halt_mins = f"{diff} min" if diff > 0 else "1 min"
                    except Exception:
                        halt_mins = "--"
                elif route.stop_number == 1:
                    halt_mins = "Origin"
                elif route.stop_number == len(selected_train.routes):
                    halt_mins = "Destination"

                schedule_details.append({
                    'stop_number': route.stop_number,
                    'station_code': route.station.code,
                    'station_name': route.station.name,
                    'city': route.station.city,
                    'arrival_time': route.arrival_time,
                    'departure_time': route.departure_time,
                    'halt_mins': halt_mins,
                    'distance_km': route.distance_km,
                    'day_number': route.day_number
                })
        else:
            error_msg = f"No train found matching query: '{query_num}'."

    return render_template(
        'user/train_schedule.html',
        all_trains=all_trains,
        selected_train=selected_train,
        schedule_details=schedule_details,
        query_num=query_num,
        error_msg=error_msg
    )
