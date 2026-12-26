from datetime import date, datetime, timedelta
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from models import (
    AutopayMandate,
    Booking,
    CoachQuotaConfig,
    MasterPassenger,
    Station,
    Train,
    VikalpSelection,
    Wallet,
    db,
    utcnow_naive,
)
from routes.decorators import login_required, passenger_only
from services.booking_service import (
    CARD_GATEWAY_FEE,
    INSURANCE_PREMIUM_PER_PAX,
    MAX_ADVANCE_BOOKING_DAYS,
    QUOTA_LABELS,
    book_ticket,
    calculate_fare,
    compute_journey_duration,
    find_alternate_trains_for_route,
    get_chart_vacancies,
    get_class_availability,
    get_ist_now,
    parse_time_to_mins,
    search_trains,
    validate_advance_reservation_period,
    validate_quota_rules,
)
from services.cancellation_service import (
    calculate_cancellation_refund,
    cancel_passengers,
)
from services.ticket_service import get_ticket_summary

user_bp = Blueprint("user", __name__)


def _parse_date(date_str: str | None, fallback: date | None = None) -> date | None:
    if not date_str:
        return fallback
    try:
        return datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
    except ValueError:
        return fallback


@user_bp.route("/")
def index():
    today = get_ist_now().date()
    max_date = today + timedelta(days=MAX_ADVANCE_BOOKING_DAYS)
    trains = Train.query.filter_by(is_active=True).order_by(Train.train_number.asc()).all()
    return render_template(
        "user/index.html",
        today=today,
        default_date=(today + timedelta(days=1)),
        max_date=max_date,
        trains=trains,
    )


@user_bp.route("/rail-connect")
def rail_connect():
    session["channel_mode"] = "RAIL_CONNECT_APP"
    today = get_ist_now().date()
    max_date = today + timedelta(days=MAX_ADVANCE_BOOKING_DAYS)
    user_id = session.get("user_id")
    role = session.get("role")
    wallet = None
    recent_bookings = []
    if user_id and role != "admin":
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        recent_bookings = (
            Booking.query.filter_by(user_id=user_id)
            .order_by(Booking.booking_time.desc())
            .limit(3)
            .all()
        )
    return render_template(
        "user/rail_connect.html",
        today=today,
        default_date=(today + timedelta(days=1)),
        max_date=max_date,
        wallet=wallet,
        recent_bookings=recent_bookings,
    )


@user_bp.route("/search")
def search():
    today = get_ist_now().date()
    max_date = today + timedelta(days=MAX_ADVANCE_BOOKING_DAYS)
    from_q = (request.args.get("from_station") or "").strip()
    to_q = (request.args.get("to_station") or "").strip()
    date_str = request.args.get("journey_date")
    quota = (request.args.get("quota") or "GN").strip().upper()
    if quota not in QUOTA_LABELS:
        quota = "GN"

    journey_date = _parse_date(date_str, today + timedelta(days=1))
    arp_ok, arp_err = validate_advance_reservation_period(journey_date, today=today)
    quota_note = None
    if not arp_ok:
        flash(arp_err, "danger")
        search_data = {
            "from_station": None,
            "to_station": None,
            "results": [],
            "error": arp_err,
        }
    elif not from_q or not to_q:
        search_data = {
            "from_station": None,
            "to_station": None,
            "results": [],
            "error": None,
        }
    else:
        search_data = search_trains(from_q, to_q, journey_date, quota=quota)
        if search_data.get("error"):
            flash(search_data["error"], "warning")

        if quota in ("TQ", "PT"):
            ok_tq, tq_msg = validate_quota_rules(0, journey_date, quota)
            if not ok_tq:
                quota_note = tq_msg

    return render_template(
        "user/search_results.html",
        from_query=from_q,
        to_query=to_q,
        journey_date=journey_date,
        quota=quota,
        quota_labels=QUOTA_LABELS,
        today=today,
        max_date=max_date,
        quota_note=quota_note,
        **search_data,
    )


@user_bp.route("/chart-vacancy")
def chart_vacancy():
    today = get_ist_now().date()
    max_date = today + timedelta(days=MAX_ADVANCE_BOOKING_DAYS)
    trains = Train.query.filter_by(is_active=True).order_by(Train.train_number.asc()).all()

    train_id = request.args.get("train_id", type=int)
    train_number = (request.args.get("train_number") or "").strip()
    if not train_id and train_number:
        t = Train.query.filter_by(train_number=train_number).first()
        if t:
            train_id = t.id
    if not train_id and trains:
        train_id = trains[0].id

    selected_train = db.session.get(Train, train_id) if train_id else None
    journey_date = _parse_date(request.args.get("journey_date"), today + timedelta(days=1))
    travel_class = (request.args.get("travel_class") or "3A").upper()
    only_lower = str(request.args.get("only_lower", "")).lower() in ("1", "true", "on", "yes")

    vacancy_data = None
    available_classes = []
    if selected_train:
        available_classes = [c.travel_class for c in selected_train.configs]
        if available_classes and travel_class not in available_classes:
            travel_class = available_classes[0]
        vacancy_data = get_chart_vacancies(
            selected_train.id, journey_date, travel_class, only_lower=only_lower
        )

    return render_template(
        "user/chart_vacancy.html",
        trains=trains,
        selected_train=selected_train,
        journey_date=journey_date,
        travel_class=travel_class,
        available_classes=available_classes,
        only_lower=only_lower,
        vacancy_data=vacancy_data,
        today=today,
        max_date=max_date,
    )


@user_bp.route("/book/<int:train_id>", methods=["GET", "POST"])
@passenger_only
def book(train_id):
    train = db.session.get(Train, train_id)
    if not train or not train.is_active:
        flash("Selected train is unavailable.", "danger")
        return redirect(url_for("user.index"))

    today = get_ist_now().date()
    from_station_id = request.values.get("from_station_id", type=int) or train.source_station_id
    to_station_id = request.values.get("to_station_id", type=int) or train.destination_station_id
    journey_date = _parse_date(
        request.values.get("journey_date"), today + timedelta(days=1)
    )
    travel_class = (request.values.get("travel_class") or "3A").upper()
    quota = (request.values.get("quota") or "GN").upper()
    preferred_seat_no = request.values.get("preferred_seat_no", type=int)

    ok_rule, rule_err = validate_quota_rules(train.id, journey_date, quota)
    if not ok_rule:
        flash(rule_err, "danger")
        return redirect(url_for("user.search"))

    from_station = db.session.get(Station, from_station_id)
    to_station = db.session.get(Station, to_station_id)
    cfg = CoachQuotaConfig.query.filter_by(
        train_id=train.id, travel_class=travel_class
    ).first()
    if not cfg:
        flash(f"Class {travel_class} is not available on this train.", "warning")
        return redirect(url_for("user.index"))

    route_map = {rs.station_id: rs for rs in train.routes}
    src_stop = route_map.get(from_station_id)
    dst_stop = route_map.get(to_station_id)
    if not src_stop or not dst_stop or src_stop.stop_number >= dst_stop.stop_number:
        flash("Invalid boarding/deboarding station pair for this train.", "danger")
        return redirect(url_for("user.index"))

    distance_km = max(1.0, round(dst_stop.distance_km - src_stop.distance_km, 1))
    avail = get_class_availability(train.id, journey_date, cfg, quota=quota)
    fare_info = calculate_fare(
        distance_km=distance_km,
        travel_class=travel_class,
        quota=quota,
        cnf_count=avail["cnf_used_in_pool"],
        total_cnf=max(1, avail["pool_cnf"]),
        base_fare_per_km=cfg.base_fare_per_km,
    )

    user_id = session["user_id"]
    master_list = (
        MasterPassenger.query.filter_by(user_id=user_id)
        .order_by(MasterPassenger.name.asc())
        .all()
    )
    alternate_trains = find_alternate_trains_for_route(
        from_station_id,
        to_station_id,
        journey_date,
        exclude_train_id=train.id,
        travel_class=travel_class,
    )

    if request.method == "POST":
        names = request.form.getlist("pax_name")
        ages = request.form.getlist("pax_age")
        genders = request.form.getlist("pax_gender")
        prefs = request.form.getlist("pax_berth")
        seat_nos = request.form.getlist("pax_seat_no")

        passengers_data = []
        for idx, nm in enumerate(names):
            clean_name = (nm or "").strip()
            if not clean_name:
                continue
            try:
                age_val = int(ages[idx]) if idx < len(ages) else 0
            except ValueError:
                age_val = 0
            if age_val < 1 or age_val > 125:
                flash(f"Invalid age for passenger {clean_name}.", "danger")
                return redirect(request.url)

            seat_val = None
            if idx < len(seat_nos) and seat_nos[idx].strip():
                try:
                    seat_val = int(seat_nos[idx].strip())
                except ValueError:
                    seat_val = None

            passengers_data.append(
                {
                    "name": clean_name,
                    "age": age_val,
                    "gender": genders[idx] if idx < len(genders) else "Male",
                    "berth_preference": (
                        prefs[idx] if idx < len(prefs) else "No Preference"
                    ),
                    "preferred_seat_no": seat_val,
                }
            )

        if not (1 <= len(passengers_data) <= 6):
            flash("Please add between 1 and 6 passengers.", "danger")
            return redirect(request.url)

        insurance_opted = bool(request.form.get("travel_insurance_opted"))
        nominee_name = (request.form.get("nominee_name") or "").strip()
        vikalp_opted = bool(request.form.get("vikalp_opted"))
        alt_ids = [int(x) for x in request.form.getlist("alternate_train_ids") if x.isdigit()]

        session["pending_booking"] = {
            "train_id": train.id,
            "from_station_id": from_station_id,
            "to_station_id": to_station_id,
            "journey_date": journey_date.isoformat(),
            "travel_class": travel_class,
            "quota": quota,
            "passengers": passengers_data,
            "travel_insurance_opted": insurance_opted,
            "nominee_name": nominee_name,
            "vikalp_opted": vikalp_opted,
            "alternate_train_ids": alt_ids[:3],
            "fare_per_pax": fare_info["per_passenger"],
            "distance_km": distance_km,
            "booking_channel": session.get("channel_mode", "WEB"),
        }
        return redirect(url_for("user.payment"))

    return render_template(
        "user/book.html",
        train=train,
        from_station=from_station,
        to_station=to_station,
        src_stop=src_stop,
        dst_stop=dst_stop,
        journey_date=journey_date,
        travel_class=travel_class,
        quota=quota,
        avail=avail,
        fare_info=fare_info,
        distance_km=distance_km,
        master_list=master_list,
        alternate_trains=alternate_trains,
        preferred_seat_no=preferred_seat_no,
        insurance_per_pax=INSURANCE_PREMIUM_PER_PAX,
    )


@user_bp.route("/payment", methods=["GET", "POST"])
@passenger_only
def payment():
    pending = session.get("pending_booking")
    if not pending:
        flash("No pending booking found. Please search for a train first.", "warning")
        return redirect(url_for("user.index"))

    user_id = session["user_id"]
    train = db.session.get(Train, pending["train_id"])
    from_station = db.session.get(Station, pending["from_station_id"])
    to_station = db.session.get(Station, pending["to_station_id"])
    journey_date = date.fromisoformat(pending["journey_date"])
    pax_count = len(pending["passengers"])
    ticket_fare = round(float(pending["fare_per_pax"]) * pax_count, 2)
    insurance_premium = (
        round(INSURANCE_PREMIUM_PER_PAX * pax_count, 2)
        if pending.get("travel_insurance_opted")
        else 0.0
    )

    wallet = Wallet.query.filter_by(user_id=user_id).first()
    mandates = AutopayMandate.query.filter_by(user_id=user_id, is_active=True).all()

    if request.method == "POST":
        pay_method = (request.form.get("payment_method") or "UPI").upper()
        mandate_id = request.form.get("mandate_id", type=int)
        try:
            booking = book_ticket(
                user_id=user_id,
                train_id=pending["train_id"],
                from_station_id=pending["from_station_id"],
                to_station_id=pending["to_station_id"],
                journey_date=journey_date,
                travel_class=pending["travel_class"],
                quota=pending["quota"],
                passengers_data=pending["passengers"],
                payment_method=pay_method,
                booking_channel=pending.get("booking_channel", "WEB"),
                travel_insurance_opted=bool(pending.get("travel_insurance_opted")),
                nominee_name=pending.get("nominee_name"),
                vikalp_opted=bool(pending.get("vikalp_opted")),
                alternate_train_ids=pending.get("alternate_train_ids"),
                mandate_id=mandate_id,
            )
            session.pop("pending_booking", None)
            flash(
                f"Booking Confirmed! Your PNR is {booking.pnr}.",
                "success",
            )
            return redirect(url_for("user.ticket", booking_id=booking.id))
        except ValueError as exc:
            flash(str(exc), "danger")

    return render_template(
        "user/payment.html",
        pending=pending,
        train=train,
        from_station=from_station,
        to_station=to_station,
        journey_date=journey_date,
        pax_count=pax_count,
        ticket_fare=ticket_fare,
        insurance_premium=insurance_premium,
        card_gateway_fee=CARD_GATEWAY_FEE,
        wallet=wallet,
        mandates=mandates,
    )


@user_bp.route("/vikalp/<int:booking_id>", methods=["POST"])
@login_required
def opt_vikalp(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)
    if booking.user_id != session.get("user_id") and session.get("role") != "admin":
        abort(403)
    if booking.chart_prepared:
        flash("Vikalp cannot be modified after chart preparation.", "warning")
        return redirect(url_for("user.ticket", booking_id=booking.id))

    alt_ids = [int(x) for x in request.form.getlist("alternate_train_ids") if x.isdigit()]
    if not alt_ids:
        flash("Please select at least one alternate train for Vikalp.", "warning")
        return redirect(request.referrer or url_for("user.pnr_enquiry", pnr=booking.pnr))

    existing_alt_ids = {s.alternate_train_id for s in booking.vikalp_selections}
    added = 0
    for aid in alt_ids[:3]:
        if aid != booking.train_id and aid not in existing_alt_ids:
            db.session.add(
                VikalpSelection(
                    booking_id=booking.id,
                    alternate_train_id=aid,
                    alternate_journey_date=booking.journey_date,
                    status="OPTED",
                )
            )
            existing_alt_ids.add(aid)
            added += 1

    booking.vikalp_opted = True
    db.session.commit()
    flash(
        f"Vikalp Scheme activated ({added} alternate train option(s) saved at ₹0 extra charge).",
        "success",
    )
    return redirect(request.referrer or url_for("user.ticket", booking_id=booking.id))


@user_bp.route("/pnr", methods=["GET", "POST"])
def pnr_enquiry():
    pnr = (request.values.get("pnr") or "").strip()
    summary = None
    alternate_trains = []
    searched = bool(pnr)

    if pnr:
        booking = Booking.query.filter_by(pnr=pnr).first()
        if booking:
            summary = get_ticket_summary(booking)
            if summary["has_wl"] and not booking.chart_prepared:
                alternate_trains = find_alternate_trains_for_route(
                    booking.from_station_id,
                    booking.to_station_id,
                    booking.journey_date,
                    exclude_train_id=booking.train_id,
                    travel_class=booking.travel_class,
                )
        else:
            flash(f"No record found for PNR {pnr}.", "warning")

    return render_template(
        "user/pnr.html",
        pnr=pnr,
        searched=searched,
        summary=summary,
        alternate_trains=alternate_trains,
    )


@user_bp.route("/my-bookings")
@login_required
def my_bookings():
    if session.get("role") == "admin":
        return redirect(url_for("admin.bookings"))

    user_id = session["user_id"]
    tab = (request.args.get("tab") or "recent").lower()
    cutoff = utcnow_naive() - timedelta(days=5)

    query = Booking.query.filter_by(user_id=user_id)
    if tab == "archived":
        query = query.filter(
            (Booking.is_archived.is_(True)) | (Booking.booking_time < cutoff)
        )
    elif tab == "all":
        pass
    else:
        tab = "recent"
        query = query.filter(
            Booking.is_archived.is_(False), Booking.booking_time >= cutoff
        )

    bookings = query.order_by(Booking.booking_time.desc()).all()
    return render_template(
        "user/my_bookings.html",
        bookings=bookings,
        tab=tab,
    )


@user_bp.route("/ticket/<int:booking_id>")
@login_required
def ticket(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)
    if booking.user_id != session.get("user_id") and session.get("role") != "admin":
        abort(403)

    summary = get_ticket_summary(booking)
    return render_template("user/ticket.html", summary=summary)


@user_bp.route("/cancel/<int:booking_id>", methods=["GET", "POST"])
@login_required
def cancel_ticket(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)
    if booking.user_id != session.get("user_id") and session.get("role") != "admin":
        abort(403)

    if request.method == "POST":
        pax_ids = [int(x) for x in request.form.getlist("passenger_ids") if x.isdigit()]
        try:
            res = cancel_passengers(booking.id, pax_ids)
            msg = (
                f"Cancelled {res['cancelled_count']} passenger(s). "
                f"Refund: ₹{res['total_refund']:.2f}."
            )
            if res["wallet_credited"]:
                msg += " Credited instantly to IRCTC e-Wallet."
            if res["promoted_rac_to_cnf"] or res["promoted_wl_to_rac"]:
                msg += (
                    f" Cascade upgrades: {res['promoted_rac_to_cnf']} RAC→CNF, "
                    f"{res['promoted_wl_to_rac']} WL→RAC."
                )
            flash(msg, "success")
            return redirect(url_for("user.ticket", booking_id=booking.id))
        except ValueError as exc:
            flash(str(exc), "danger")

    fare_base = max(
        0.0,
        float(booking.total_fare)
        - float(booking.gateway_fee or 0.0)
        - float(booking.insurance_premium or 0.0),
    )
    fare_share = fare_base / max(1, len(booking.passengers))
    previews = []
    for pax in booking.passengers:
        fee, refund = calculate_cancellation_refund(
            booking.travel_class, pax.current_status, fare_share
        )
        previews.append(
            {
                "passenger": pax,
                "fee": fee,
                "refund": refund,
                "fare_share": round(fare_share, 2),
            }
        )

    return render_template(
        "user/cancel.html",
        booking=booking,
        previews=previews,
    )


@user_bp.route("/train-schedule")
@user_bp.route("/train-schedule/<train_number>")
def train_schedule(train_number=None):
    trains = Train.query.filter_by(is_active=True).order_by(Train.train_number.asc()).all()
    lookup_num = (train_number or request.args.get("train_number") or "").strip()
    selected_train = None
    if lookup_num:
        selected_train = Train.query.filter_by(train_number=lookup_num).first()
        if not selected_train:
            flash(f"Train number '{lookup_num}' was not found.", "warning")
    elif trains:
        selected_train = trains[0]

    schedule_rows = []
    total_duration = "--"
    if selected_train and selected_train.routes:
        routes = sorted(selected_train.routes, key=lambda r: r.stop_number)
        origin = routes[0]
        dest = routes[-1]
        _, total_duration = compute_journey_duration(
            origin.departure_time,
            origin.day_number,
            dest.arrival_time,
            dest.day_number,
        )
        for rs in routes:
            halt_mins = 0
            if (
                rs.arrival_time
                and rs.departure_time
                and "--" not in rs.arrival_time
                and "--" not in rs.departure_time
            ):
                arr_m = parse_time_to_mins(rs.arrival_time, 1)
                dep_m = parse_time_to_mins(rs.departure_time, 1)
                halt_mins = dep_m - arr_m
                if halt_mins < 0:
                    halt_mins += 1440
            schedule_rows.append({"stop": rs, "halt_mins": halt_mins})

    return render_template(
        "user/schedule.html",
        trains=trains,
        selected_train=selected_train,
        schedule_rows=schedule_rows,
        total_duration=total_duration,
    )
