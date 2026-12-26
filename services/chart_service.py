import random
from datetime import date, datetime, time, timedelta
from sqlalchemy import func

from models import (
    Booking,
    ChartLog,
    CoachQuotaConfig,
    Passenger,
    RouteStation,
    Train,
    VikalpSelection,
    Wallet,
    WalletTransaction,
    db,
    utcnow_naive,
)
from services.booking_service import (
    find_available_seat_number,
    generate_unique_pnr,
    get_class_availability,
    get_coach_and_berth,
    get_ist_now,
    get_quota_pool_bounds,
    is_train_operating_on_date,
)

AUTO_CHART_HOURS_BEFORE = 8


def _try_vikalp_transfer_wl_booking(booking: Booking) -> Booking | None:
    """
    Attempt zero-cost Vikalp transfer of WL passengers to an opted alternate train
    with sufficient vacant CNF seats.
    """
    if not booking.vikalp_opted:
        return None

    wl_passengers = [
        p for p in booking.passengers if not p.is_cancelled and p.current_status == "WL"
    ]
    if not wl_passengers:
        return None

    selections = (
        VikalpSelection.query.filter_by(booking_id=booking.id, status="OPTED")
        .order_by(VikalpSelection.id.asc())
        .all()
    )
    if not selections:
        return None

    for sel in selections:
        alt_train = db.session.get(Train, sel.alternate_train_id)
        if not alt_train or not alt_train.is_active:
            continue
        alt_date = sel.alternate_journey_date or booking.journey_date
        if not is_train_operating_on_date(alt_train.operating_days, alt_date):
            continue

        src_stop = RouteStation.query.filter_by(
            train_id=alt_train.id, station_id=booking.from_station_id
        ).first()
        dst_stop = RouteStation.query.filter_by(
            train_id=alt_train.id, station_id=booking.to_station_id
        ).first()
        if not src_stop or not dst_stop or src_stop.stop_number >= dst_stop.stop_number:
            continue

        cfg = CoachQuotaConfig.query.filter_by(
            train_id=alt_train.id, travel_class=booking.travel_class
        ).first()
        if not cfg:
            continue

        avail = get_class_availability(alt_train.id, alt_date, cfg, quota="GN")
        if avail["available_cnf"] < len(wl_passengers):
            continue

        bounds = get_quota_pool_bounds(cfg, "GN")
        occupied = set(avail["occupied_seats"])
        new_pnr = generate_unique_pnr()
        alt_charted = (
            ChartLog.query.filter_by(train_id=alt_train.id, journey_date=alt_date).first()
            is not None
        )

        new_booking = Booking(
            pnr=new_pnr,
            user_id=booking.user_id,
            train_id=alt_train.id,
            from_station_id=booking.from_station_id,
            to_station_id=booking.to_station_id,
            journey_date=alt_date,
            travel_class=booking.travel_class,
            quota=booking.quota,
            total_fare=0.0,
            booking_time=utcnow_naive(),
            status="BOOKED",
            chart_prepared=alt_charted,
            is_archived=False,
            booking_channel=booking.booking_channel,
            payment_method=booking.payment_method,
            gateway_fee=0.0,
            vikalp_opted=False,
            vikalp_transferred_from_pnr=booking.pnr,
            travel_insurance_opted=False,
            insurance_premium=0.0,
        )
        db.session.add(new_booking)
        db.session.flush()

        for pax in wl_passengers:
            seat_no = find_available_seat_number(
                travel_class=booking.travel_class,
                age=pax.age,
                berth_preference=pax.berth_preference,
                occupied_seats=occupied,
                min_seat=bounds["min_seat"],
                max_seat=bounds["max_seat"],
            )
            if seat_no is None:
                continue
            occupied.add(seat_no)
            coach_no, berth_type = get_coach_and_berth(booking.travel_class, seat_no)
            db.session.add(
                Passenger(
                    booking_id=new_booking.id,
                    name=pax.name,
                    age=pax.age,
                    gender=pax.gender,
                    berth_preference=pax.berth_preference,
                    booking_status="CNF",
                    current_status="CNF",
                    coach_no=coach_no,
                    seat_no=seat_no,
                    berth_type=berth_type,
                    rac_wl_number=None,
                )
            )
            pax.current_status = "VIKALP_SHIFTED"
            pax.coach_no = "VIKALP"
            pax.seat_no = None
            pax.berth_type = f"Shifted to {alt_train.train_number}"
            pax.rac_wl_number = None

        active_non_shifted = [
            p
            for p in booking.passengers
            if not p.is_cancelled and p.current_status != "VIKALP_SHIFTED"
        ]
        if not active_non_shifted:
            booking.status = "VIKALP_SHIFTED"

        sel.status = "TRANSFERRED"
        sel.transferred_pnr = new_pnr
        for other_sel in selections:
            if other_sel.id != sel.id and other_sel.status == "OPTED":
                other_sel.status = "REJECTED"

        return new_booking

    return None


def prepare_reservation_chart(
    train_id: int,
    journey_date: date,
    now: datetime | None = None,
) -> ChartLog:
    """
    Idempotently prepare final reservation chart for (train_id, journey_date):
    1. Lock bookings (chart_prepared=True)
    2. Execute Vikalp transfers for opted WL bookings
    3. Finalize RAC shared Side-Lower assignments
    4. Auto-cancel unshifted WL passengers and refund e-Wallet balances
    """
    existing = ChartLog.query.filter_by(
        train_id=train_id, journey_date=journey_date
    ).first()
    if existing:
        return existing

    ts = now or utcnow_naive()
    bookings = (
        Booking.query.filter_by(train_id=train_id, journey_date=journey_date)
        .order_by(Booking.id.asc())
        .all()
    )

    for b in bookings:
        b.chart_prepared = True

    # 1. Vikalp transfers for WL bookings
    for b in bookings:
        if b.vikalp_opted and b.status not in ("CANCELLED", "VIKALP_SHIFTED"):
            _try_vikalp_transfer_wl_booking(b)

    cnf_count = 0
    rac_count = 0
    auto_cancelled_wl_count = 0
    total_passengers = 0

    for b in bookings:
        fare_base = max(
            0.0,
            float(b.total_fare)
            - float(b.gateway_fee or 0.0)
            - float(b.insurance_premium or 0.0),
        )
        per_pax_fare = fare_base / max(1, len(b.passengers))
        booking_wl_refund = 0.0

        for pax in b.passengers:
            total_passengers += 1
            if pax.is_cancelled:
                continue
            if pax.current_status == "CNF":
                cnf_count += 1
            elif pax.current_status == "RAC":
                rac_count += 1
                if not pax.berth_type or "Shared" not in pax.berth_type:
                    pax.berth_type = "Side Lower (Shared)"
                if not pax.coach_no or pax.coach_no == "RAC":
                    pax.coach_no = "RAC"
            elif pax.current_status == "WL":
                refund = max(0.0, round(per_pax_fare - 60.0, 2))
                pax.current_status = "AUTO_CANCELLED_WL"
                pax.is_cancelled = True
                pax.cancelled_at = ts
                pax.refund_amount = refund
                pax.coach_no = None
                pax.seat_no = None
                pax.berth_type = "Auto-Cancelled WL"
                pax.rac_wl_number = None
                auto_cancelled_wl_count += 1
                booking_wl_refund = round(booking_wl_refund + refund, 2)

        if booking_wl_refund > 0 and b.payment_method == "EWALLET":
            wallet = Wallet.query.filter_by(user_id=b.user_id).first()
            if wallet:
                wallet.balance = round(wallet.balance + booking_wl_refund, 2)
                tx_ref = f"EW-AC-{b.pnr}-{random.randint(100, 999)}"
                db.session.add(
                    WalletTransaction(
                        wallet_id=wallet.id,
                        tx_ref=tx_ref,
                        tx_type="REFUND",
                        amount=booking_wl_refund,
                        description=f"Charting auto-cancel WL refund for PNR {b.pnr}",
                        reference_pnr=b.pnr,
                    )
                )

        remaining_active = [
            p
            for p in b.passengers
            if not p.is_cancelled and p.current_status != "VIKALP_SHIFTED"
        ]
        if not remaining_active and b.status not in ("CANCELLED", "VIKALP_SHIFTED"):
            b.status = "CANCELLED"
            if b.insurance_policy:
                b.insurance_policy.status = "CANCELLED"

    chart_log = ChartLog(
        train_id=train_id,
        journey_date=journey_date,
        prepared_at=ts,
        total_passengers=total_passengers,
        cnf_count=cnf_count,
        rac_count=rac_count,
        wl_count=0,
        auto_cancelled_wl_count=auto_cancelled_wl_count,
    )
    db.session.add(chart_log)
    db.session.commit()
    return chart_log


def check_and_auto_prepare_charts(
    hours_before: int = AUTO_CHART_HOURS_BEFORE,
    now: datetime | None = None,
) -> list[ChartLog]:
    """Scan active trains departing within [now - 48h, now + hours_before] and chart them."""
    current_dt = now or get_ist_now()
    today = current_dt.date()
    candidate_dates = [today + timedelta(days=offset) for offset in (-1, 0, 1, 2)]

    existing_charts = {
        (cl.train_id, cl.journey_date)
        for cl in ChartLog.query.filter(
            ChartLog.journey_date.in_(candidate_dates)
        ).all()
    }

    active_trains = Train.query.filter_by(is_active=True).all()
    origin_stops = {
        rs.train_id: rs
        for rs in RouteStation.query.filter(RouteStation.stop_number == 1).all()
    }

    prepared = []
    for train in active_trains:
        origin = origin_stops.get(train.id)
        if not origin:
            continue
        dep_str = (
            origin.departure_time
            if origin.departure_time and "--" not in origin.departure_time
            else "00:00"
        )
        hh, mm = map(int, dep_str.split(":"))

        for jdate in candidate_dates:
            if (train.id, jdate) in existing_charts:
                continue
            if not is_train_operating_on_date(train.operating_days, jdate):
                continue
            dep_dt = datetime.combine(jdate, time(hh, mm))
            diff_hours = (dep_dt - current_dt).total_seconds() / 3600.0
            if -48.0 <= diff_hours <= float(hours_before):
                cl = prepare_reservation_chart(train.id, jdate, now=current_dt)
                prepared.append(cl)
                existing_charts.add((train.id, jdate))

    return prepared


def get_upcoming_train_chart_statuses(now: datetime | None = None) -> list[dict]:
    """Aggregate T-8 Hours Departure & Charting Radar for today, +1, +2."""
    current_dt = now or get_ist_now()
    today = current_dt.date()
    dates = [today, today + timedelta(days=1), today + timedelta(days=2)]

    trains = Train.query.filter_by(is_active=True).order_by(Train.train_number.asc()).all()
    origin_stops = {
        rs.train_id: rs
        for rs in RouteStation.query.filter(RouteStation.stop_number == 1).all()
    }
    chart_map = {
        (c.train_id, c.journey_date): c
        for c in ChartLog.query.filter(ChartLog.journey_date.in_(dates)).all()
    }

    # Bulk passenger status counts grouped by (train_id, journey_date, current_status)
    agg_rows = (
        db.session.query(
            Booking.train_id,
            Booking.journey_date,
            Passenger.current_status,
            func.count(Passenger.id),
        )
        .join(Passenger, Passenger.booking_id == Booking.id)
        .filter(
            Booking.journey_date.in_(dates),
            Passenger.is_cancelled.is_(False),
        )
        .group_by(Booking.train_id, Booking.journey_date, Passenger.current_status)
        .all()
    )
    counts_map: dict[tuple[int, date], dict[str, int]] = {}
    for tid, jd, st, cnt in agg_rows:
        bucket = counts_map.setdefault((tid, jd), {"CNF": 0, "RAC": 0, "WL": 0})
        if st in bucket:
            bucket[st] += int(cnt)

    radar = []
    for jdate in dates:
        for train in trains:
            if not is_train_operating_on_date(train.operating_days, jdate):
                continue
            origin = origin_stops.get(train.id)
            dep_str = (
                origin.departure_time
                if origin and origin.departure_time and "--" not in origin.departure_time
                else "00:00"
            )
            hh, mm = map(int, dep_str.split(":"))
            dep_dt = datetime.combine(jdate, time(hh, mm))
            diff_hours = (dep_dt - current_dt).total_seconds() / 3600.0

            cl = chart_map.get((train.id, jdate))
            pax_counts = counts_map.get(
                (train.id, jdate), {"CNF": 0, "RAC": 0, "WL": 0}
            )

            if cl:
                state = "CHARTED"
                countdown = f"Prepared {cl.prepared_at.strftime('%d-%b %H:%M')}"
            elif -12.0 <= diff_hours <= float(AUTO_CHART_HOURS_BEFORE):
                state = "DUE_NOW"
                if diff_hours >= 0:
                    hrs = int(diff_hours)
                    mins = int((diff_hours - hrs) * 60)
                    countdown = f"Departs in {hrs}h {mins:02d}m (Due Now)"
                else:
                    countdown = "Departure Passed — Chart Pending"
            elif diff_hours > float(AUTO_CHART_HOURS_BEFORE):
                state = "SCHEDULED"
                rem = diff_hours - float(AUTO_CHART_HOURS_BEFORE)
                hrs = int(rem)
                mins = int((rem - hrs) * 60)
                countdown = f"Auto-Charts in {hrs}h {mins:02d}m"
            else:
                state = "DEPARTED"
                countdown = "Departed"

            radar.append(
                {
                    "train": train,
                    "journey_date": jdate,
                    "departure_time": dep_str,
                    "departure_dt": dep_dt,
                    "time_until_dep_hours": round(diff_hours, 2),
                    "state": state,
                    "countdown": countdown,
                    "chart_log": cl,
                    "cnf_count": pax_counts["CNF"],
                    "rac_count": pax_counts["RAC"],
                    "wl_count": pax_counts["WL"],
                }
            )

    radar.sort(key=lambda r: r["departure_dt"])
    return radar


def get_full_passenger_chart(chart_log_id: int) -> dict:
    """Return structured printable reservation chart slip separated by passenger status."""
    chart_log = db.session.get(ChartLog, chart_log_id)
    if not chart_log:
        raise ValueError("Chart log not found.")

    bookings = (
        Booking.query.filter_by(
            train_id=chart_log.train_id, journey_date=chart_log.journey_date
        )
        .order_by(Booking.id.asc())
        .all()
    )

    confirmed = []
    rac = []
    auto_cancelled_wl = []
    other_cancelled = []

    for b in bookings:
        for p in b.passengers:
            entry = {"booking": b, "passenger": p}
            if p.current_status == "CNF" and not p.is_cancelled:
                confirmed.append(entry)
            elif p.current_status == "RAC" and not p.is_cancelled:
                rac.append(entry)
            elif p.current_status == "AUTO_CANCELLED_WL":
                auto_cancelled_wl.append(entry)
            else:
                other_cancelled.append(entry)

    confirmed.sort(
        key=lambda e: (
            e["booking"].travel_class,
            e["passenger"].coach_no or "ZZZ",
            e["passenger"].seat_no or 9999,
        )
    )

    return {
        "chart_log": chart_log,
        "train": chart_log.train,
        "confirmed": confirmed,
        "rac": rac,
        "auto_cancelled_wl": auto_cancelled_wl,
        "other_cancelled": other_cancelled,
    }
