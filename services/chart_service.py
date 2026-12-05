import os
from datetime import datetime, date, timedelta, time
from models import (
    db, Booking, Passenger, ChartLog, Train, RouteStation, CoachQuotaConfig,
    VikalpSelection, Wallet, WalletTransaction, utcnow
)
from services.booking_service import (
    COACH_PREFIXES, generate_pnr, get_class_availability, get_occupied_seat_numbers,
    find_available_seat_number, find_alternate_trains_for_route, _generate_ref
)

# IRCTC 8-Hour Auto-Charting Constant
AUTO_CHART_HOURS_BEFORE = 8


def opt_in_vikalp_for_booking(booking_id, alternate_train_ids=None):
    """
    Opt an existing waitlisted booking into IRCTC VIKALP (Alternate Train Accommodation Scheme).
    """
    booking = db.session.get(Booking, booking_id)
    if not booking:
        return False, "Booking not found."
    if booking.chart_prepared:
        return False, "Cannot update Vikalp preference after Reservation Chart is prepared."

    has_wl = any(p.current_status == 'WL' and not p.is_cancelled for p in booking.passengers)
    if not has_wl:
        return False, "Vikalp option is only applicable for Waitlisted (WL) bookings."

    booking.vikalp_opted = True
    # Replace prior opted rows cleanly
    VikalpSelection.query.filter_by(booking_id=booking_id, status='OPTED').delete()

    target_ids = [int(tid) for tid in (alternate_train_ids or []) if str(tid).isdigit()]
    if not target_ids:
        alternates = find_alternate_trains_for_route(
            booking.from_station_id, booking.to_station_id, booking.journey_date, exclude_train_id=booking.train_id
        )
        target_ids = [a['train'].id for a in alternates[:3]]

    if not target_ids:
        db.session.commit()
        return True, "Vikalp opted! No direct alternate train found for current date yet; system will monitor same-route capacity."

    for alt_tid in target_ids:
        db.session.add(VikalpSelection(
            booking_id=booking.id,
            alternate_train_id=alt_tid,
            alternate_journey_date=booking.journey_date,
            status='OPTED'
        ))
    db.session.commit()
    return True, f"Vikalp Activated for PNR {booking.pnr} across {len(target_ids)} alternate train(s) at ₹0 extra cost!"


def _try_vikalp_transfer_wl_booking(booking, wl_passengers):
    """
    Attempt to automatically shift Waitlisted passengers in a Vikalp-opted booking
    to an alternate train on the same route having vacant CNF berths at zero extra fare.
    Returns (transferred_count, new_booking_pnr | None).
    """
    if not booking.vikalp_opted or not wl_passengers:
        return 0, None

    selections = VikalpSelection.query.filter_by(booking_id=booking.id, status='OPTED').all()
    candidate_train_ids = [sel.alternate_train_id for sel in selections]
    if not candidate_train_ids:
        alts = find_alternate_trains_for_route(
            booking.from_station_id, booking.to_station_id, booking.journey_date, exclude_train_id=booking.train_id
        )
        candidate_train_ids = [a['train'].id for a in alts]

    for alt_tid in candidate_train_ids:
        if alt_tid == booking.train_id:
            continue
        alt_train = db.session.get(Train, alt_tid)
        if not alt_train or not alt_train.is_active:
            continue

        # Check alternate train has equivalent travel_class (or fallback to 3A/SL)
        cfg = CoachQuotaConfig.query.filter_by(train_id=alt_tid, travel_class=booking.travel_class).first()
        target_class = booking.travel_class
        if not cfg:
            cfg = CoachQuotaConfig.query.filter_by(train_id=alt_tid).first()
            if not cfg:
                continue
            target_class = cfg.travel_class

        avail = get_class_availability(alt_tid, booking.journey_date, target_class, quota='GN')
        if avail['cnf_left'] >= len(wl_passengers):
            # Perform zero-cost Vikalp Transfer!
            new_pnr = generate_pnr()
            transferred_booking = Booking(
                pnr=new_pnr,
                user_id=booking.user_id,
                train_id=alt_tid,
                from_station_id=booking.from_station_id,
                to_station_id=booking.to_station_id,
                journey_date=booking.journey_date,
                travel_class=target_class,
                quota=booking.quota,
                total_fare=0.0,  # Zero extra charge per IRCTC Vikalp scheme!
                status='BOOKED',
                booking_channel=booking.booking_channel,
                payment_method=booking.payment_method,
                vikalp_opted=True,
                vikalp_transferred_from_pnr=booking.pnr
            )
            db.session.add(transferred_booking)
            db.session.flush()

            occupied = get_occupied_seat_numbers(alt_tid, booking.journey_date, target_class)
            prefix = COACH_PREFIXES.get(target_class, 'B')

            for orig_p in wl_passengers:
                seat_no, b_type = find_available_seat_number(
                    target_class, occupied, 1, cfg.total_cnf_seats, orig_p.berth_preference, orig_p.age
                )
                occupied.add(seat_no)
                coach_num = ((seat_no - 1) // 72) + 1
                new_p = Passenger(
                    booking_id=transferred_booking.id,
                    name=orig_p.name,
                    age=orig_p.age,
                    gender=orig_p.gender,
                    berth_preference=orig_p.berth_preference,
                    booking_status='VIKALP_CNF',
                    current_status='CNF',
                    coach_no=f"{prefix}{coach_num}",
                    seat_no=seat_no,
                    berth_type=b_type,
                    is_cancelled=False
                )
                db.session.add(new_p)

                orig_p.current_status = 'VIKALP_SHIFTED'
                orig_p.coach_no = alt_train.train_number[:10]
                orig_p.berth_type = f"PNR {new_pnr}"[:20]

            for sel in selections:
                if sel.alternate_train_id == alt_tid:
                    sel.status = 'TRANSFERRED'
                    sel.transferred_pnr = new_pnr
                else:
                    sel.status = 'REJECTED'

            booking.status = 'VIKALP_SHIFTED'
            return len(wl_passengers), new_pnr

    return 0, None


def prepare_reservation_chart(train_id, journey_date, trigger_type='MANUAL'):
    """
    Simulates IRCTC Reservation Chart Preparation:
    - Triggered automatically 8 hours before origin departure (or manually by admin).
    - Checks if chart is already prepared (idempotent).
    - Processes Vikalp Alternate Train Shifts at ₹0 cost before cancelling remaining WL.
    - Locks all bookings for this train run (chart_prepared = True).
    - Finalizes seat assignments for RAC passengers.
    - Auto-cancels remaining non-shifted Waitlisted (WL) passengers with refund.
    """
    train = db.session.get(Train, train_id)
    if not train:
        return False, "Train not found.", None

    existing_log = ChartLog.query.filter_by(train_id=train_id, journey_date=journey_date).first()
    if existing_log:
        return True, f"Reservation chart for Train {train.train_number} on {journey_date.strftime('%d-%b-%Y')} is already prepared.", {
            'chart_log_id': existing_log.id,
            'train_id': train.id,
            'train_number': train.train_number,
            'train_name': train.name,
            'journey_date': journey_date.strftime('%Y-%m-%d'),
            'total_passengers': existing_log.total_passengers,
            'cnf_count': existing_log.cnf_count,
            'rac_count': existing_log.rac_count,
            'wl_count': existing_log.wl_count,
            'auto_cancelled_wl': existing_log.auto_cancelled_wl_count,
            'prepared_at': existing_log.prepared_at,
            'already_prepared': True
        }

    bookings = Booking.query.filter_by(train_id=train_id, journey_date=journey_date).all()

    total_passengers = 0
    cnf_count = 0
    rac_count = 0
    wl_count = 0
    auto_cancelled_wl = 0
    vikalp_shifted_count = 0

    for booking in bookings:
        booking.chart_prepared = True

        # Handle Vikalp opt-in transfers first for WL passengers in this booking
        wl_in_booking = [p for p in booking.passengers if not p.is_cancelled and p.current_status == 'WL']
        if booking.vikalp_opted and wl_in_booking:
            shifted, _ = _try_vikalp_transfer_wl_booking(booking, wl_in_booking)
            vikalp_shifted_count += shifted

        for p in booking.passengers:
            if p.is_cancelled or p.current_status == 'VIKALP_SHIFTED':
                continue

            total_passengers += 1
            if p.current_status == 'CNF':
                cnf_count += 1
            elif p.current_status == 'RAC':
                rac_count += 1
                if not p.seat_no:
                    p.seat_no = (p.rac_wl_number + 1) // 2 if p.rac_wl_number else 1
                    p.coach_no = 'RAC'
                    p.berth_type = 'Side Lower (Shared)'
            elif p.current_status == 'WL':
                wl_count += 1
                p.is_cancelled = True
                p.current_status = 'AUTO_CANCELLED_WL'
                fare_share = booking.total_fare / max(1, len(booking.passengers))
                refund_amt = max(0.0, fare_share - 60.0)
                p.refund_amount = refund_amt
                p.cancelled_at = utcnow()
                auto_cancelled_wl += 1

                if refund_amt > 0 and booking.payment_method == 'EWALLET':
                    w = Wallet.query.filter_by(user_id=booking.user_id).first()
                    if w:
                        w.balance = round(w.balance + refund_amt, 2)
                        db.session.add(WalletTransaction(
                            wallet_id=w.id,
                            tx_ref=_generate_ref('WLR'),
                            tx_type='REFUND',
                            amount=round(refund_amt, 2),
                            description=f"Auto-chart WL cancellation refund (PNR {booking.pnr})",
                            reference_pnr=booking.pnr
                        ))

    chart_log = ChartLog(
        train_id=train_id,
        journey_date=journey_date,
        prepared_at=utcnow(),
        total_passengers=total_passengers,
        cnf_count=cnf_count,
        rac_count=rac_count,
        wl_count=wl_count,
        auto_cancelled_wl_count=auto_cancelled_wl
    )
    db.session.add(chart_log)
    db.session.commit()

    report = {
        'chart_log_id': chart_log.id,
        'train_id': train.id,
        'train_number': train.train_number,
        'train_name': train.name,
        'journey_date': journey_date.strftime('%Y-%m-%d'),
        'total_passengers': total_passengers,
        'cnf_count': cnf_count,
        'rac_count': rac_count,
        'wl_count': wl_count,
        'auto_cancelled_wl': auto_cancelled_wl,
        'vikalp_shifted': vikalp_shifted_count,
        'prepared_at': chart_log.prepared_at,
        'already_prepared': False,
        'trigger_type': trigger_type
    }
    return True, f"Reservation chart prepared successfully for Train {train.train_number} ({total_passengers} passengers processed, {vikalp_shifted_count} Vikalp shifted).", report


def get_train_origin_departure_time(train):
    """Get the scheduled departure time string from the origin station (stop 1)."""
    origin_route = next((r for r in train.routes if r.stop_number == 1), None)
    if origin_route and origin_route.departure_time and origin_route.departure_time != '--:--':
        return origin_route.departure_time
    return '06:00'


def check_and_auto_prepare_charts(hours_before=AUTO_CHART_HOURS_BEFORE, now=None):
    """
    Automated Charting Engine:
    Scans upcoming train departures and automatically creates reservation charts
    for any train departing within the next `hours_before` hours (default 8 hours)
    that has not yet been charted.
    """
    if now is None:
        now = datetime.now()

    charts_created = []
    candidate_dates = [
        now.date(),
        now.date() + timedelta(days=1),
        now.date() + timedelta(days=2)
    ]

    # Single bulk query for already-charted (train_id, journey_date) pairs
    existing_pairs = set(
        db.session.query(ChartLog.train_id, ChartLog.journey_date).filter(
            ChartLog.journey_date.in_(candidate_dates)
        ).all()
    )

    # Only scan active trains that have distinct origin/destination and loaded stops
    active_trains = (
        Train.query.filter(
            Train.is_active == True,
            Train.source_station_id != Train.destination_station_id
        )
        .options(db.selectinload(Train.routes))
        .all()
    )

    for train in active_trains:
        if len(train.routes) < 2:
            continue
        for j_date in candidate_dates:
            if (train.id, j_date) in existing_pairs:
                continue
            day_name = j_date.strftime('%a')
            operates = (
                'Daily' in (train.operating_days or '') or
                day_name in (train.operating_days or '')
            )
            if not operates:
                continue

            dep_time_str = get_train_origin_departure_time(train)
            try:
                dep_t = datetime.strptime(dep_time_str, '%H:%M').time()
            except ValueError:
                dep_t = time(6, 0)

            scheduled_departure_dt = datetime.combine(j_date, dep_t)
            diff_hours = (scheduled_departure_dt - now).total_seconds() / 3600.0

            if diff_hours <= hours_before and diff_hours >= -48.0:
                success, msg, report = prepare_reservation_chart(
                    train.id,
                    j_date,
                    trigger_type=f'AUTO_{hours_before}H'
                )
                if success and report:
                    existing_pairs.add((train.id, j_date))
                    report['scheduled_departure'] = scheduled_departure_dt.strftime('%d-%b-%Y %H:%M')
                    report['hours_before_departure'] = round(diff_hours, 1)
                    charts_created.append(report)

    return {
        'checked_at': now,
        'hours_before': hours_before,
        'count': len(charts_created),
        'charts_created': charts_created
    }


def get_upcoming_train_chart_statuses(hours_before=AUTO_CHART_HOURS_BEFORE, lookahead_days=2, now=None):
    """Build live monitoring list of upcoming train runs with 8-hour auto-charting status (bulk SQL optimized)."""
    if now is None:
        now = datetime.now()

    today = now.date()
    dates_to_check = [today + timedelta(days=i) for i in range(lookahead_days + 1)]

    # Bulk-load active trains with valid routes
    active_trains = (
        Train.query.filter(
            Train.is_active == True,
            Train.source_station_id != Train.destination_station_id
        )
        .options(
            db.selectinload(Train.routes),
            db.joinedload(Train.source_station),
            db.joinedload(Train.destination_station)
        )
        .order_by(Train.train_number)
        .all()
    )

    # Bulk-load existing ChartLogs for dates_to_check
    chart_logs_map = {
        (cl.train_id, cl.journey_date): cl
        for cl in ChartLog.query.filter(ChartLog.journey_date.in_(dates_to_check)).all()
    }

    # Bulk-aggregate CNF / RAC / WL counts per (train_id, journey_date) in 1 query
    pax_rows = (
        db.session.query(
            Booking.train_id,
            Booking.journey_date,
            Passenger.current_status,
            db.func.count(Passenger.id)
        )
        .join(Passenger, Passenger.booking_id == Booking.id)
        .filter(
            Booking.journey_date.in_(dates_to_check),
            Passenger.is_cancelled == False
        )
        .group_by(Booking.train_id, Booking.journey_date, Passenger.current_status)
        .all()
    )
    pax_counts = {}
    for tid, jd, st, cnt in pax_rows:
        entry = pax_counts.setdefault((tid, jd), {'CNF': 0, 'RAC': 0, 'WL': 0, 'TOTAL': 0})
        if st in entry:
            entry[st] += cnt
        entry['TOTAL'] += cnt

    schedules = []

    for train in active_trains:
        if len(train.routes) < 2:
            continue
        for j_date in dates_to_check:
            day_name = j_date.strftime('%a')
            operates = (
                'Daily' in (train.operating_days or '') or
                day_name in (train.operating_days or '')
            )
            if not operates:
                continue

            dep_time_str = get_train_origin_departure_time(train)
            try:
                dep_t = datetime.strptime(dep_time_str, '%H:%M').time()
            except ValueError:
                dep_t = time(6, 0)

            scheduled_departure_dt = datetime.combine(j_date, dep_t)
            time_until_dep_seconds = (scheduled_departure_dt - now).total_seconds()
            time_until_dep_hours = time_until_dep_seconds / 3600.0

            chart_log = chart_logs_map.get((train.id, j_date))
            counts = pax_counts.get((train.id, j_date), {'CNF': 0, 'RAC': 0, 'WL': 0, 'TOTAL': 0})
            cnf_count = counts['CNF']
            rac_count = counts['RAC']
            wl_count = counts['WL']
            total_pax = counts['TOTAL']

            if chart_log:
                status_code = 'CHARTED'
                status_label = 'Chart Prepared'
                badge_class = 'bg-success'
                can_prepare = False
            elif time_until_dep_hours <= hours_before and time_until_dep_hours >= -12.0:
                status_code = 'DUE_NOW'
                status_label = f'Due for Charting (<{hours_before}h)'
                badge_class = 'bg-warning text-dark'
                can_prepare = True
            elif time_until_dep_hours < -12.0:
                status_code = 'DEPARTED'
                status_label = 'Departed / Past'
                badge_class = 'bg-secondary'
                can_prepare = False
            else:
                status_code = 'SCHEDULED'
                hours_until_auto = max(0, time_until_dep_hours - hours_before)
                status_label = f'Auto-Charts in {int(hours_until_auto)}h {int((hours_until_auto % 1) * 60)}m'
                badge_class = 'bg-info text-dark'
                can_prepare = True

            if time_until_dep_hours > 0:
                h = int(time_until_dep_hours)
                m = int((time_until_dep_hours % 1) * 60)
                countdown_str = f"in {h}h {m}m"
            else:
                countdown_str = "Departed"

            schedules.append({
                'train_id': train.id,
                'train_number': train.train_number,
                'train_name': train.name,
                'source_code': train.source_station.code,
                'dest_code': train.destination_station.code,
                'journey_date': j_date,
                'journey_date_str': j_date.strftime('%Y-%m-%d'),
                'departure_time': dep_time_str,
                'scheduled_departure_dt': scheduled_departure_dt,
                'countdown_str': countdown_str,
                'time_until_dep_hours': time_until_dep_hours,
                'status_code': status_code,
                'status_label': status_label,
                'badge_class': badge_class,
                'can_prepare': can_prepare,
                'chart_log': chart_log,
                'cnf_count': cnf_count,
                'rac_count': rac_count,
                'wl_count': wl_count,
                'total_passengers': total_pax
            })

    schedules.sort(key=lambda s: s['scheduled_departure_dt'])
    return schedules


def get_full_passenger_chart(chart_log_id):
    """Generate Official Railway Station Reservation Chart Display."""
    chart_log = db.session.get(ChartLog, chart_log_id)
    if not chart_log:
        return None

    train = chart_log.train
    bookings = Booking.query.filter_by(
        train_id=chart_log.train_id,
        journey_date=chart_log.journey_date
    ).options(db.selectinload(Booking.passengers), db.joinedload(Booking.from_station), db.joinedload(Booking.to_station)).all()

    confirmed_list = []
    rac_list = []
    cancelled_wl_list = []
    other_cancelled_list = []

    for b in bookings:
        for p in b.passengers:
            p_dict = {
                'id': p.id,
                'name': p.name,
                'age': p.age,
                'gender': p.gender,
                'pnr': b.pnr,
                'travel_class': b.travel_class,
                'quota': b.quota,
                'from_station': b.from_station.code,
                'to_station': b.to_station.code,
                'coach_no': p.coach_no or '--',
                'seat_no': p.seat_no or '--',
                'berth_type': p.berth_type or 'Berth',
                'status': p.current_status,
                'booking_status': p.booking_status,
                'refund_amount': p.refund_amount
            }

            if p.current_status == 'CNF':
                confirmed_list.append(p_dict)
            elif p.current_status == 'RAC':
                rac_list.append(p_dict)
            elif p.current_status == 'AUTO_CANCELLED_WL':
                cancelled_wl_list.append(p_dict)
            elif p.is_cancelled:
                other_cancelled_list.append(p_dict)

    confirmed_list.sort(key=lambda x: (str(x['coach_no']), int(x['seat_no']) if str(x['seat_no']).isdigit() else 999))

    return {
        'chart_log': chart_log,
        'train': train,
        'journey_date': chart_log.journey_date,
        'prepared_at': chart_log.prepared_at,
        'confirmed_passengers': confirmed_list,
        'rac_passengers': rac_list,
        'cancelled_wl_passengers': cancelled_wl_list,
        'other_cancelled_passengers': other_cancelled_list,
        'total_confirmed': len(confirmed_list),
        'total_rac': len(rac_list),
        'total_auto_refunded': len(cancelled_wl_list)
    }
