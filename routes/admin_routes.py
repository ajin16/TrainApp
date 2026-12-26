from datetime import date, datetime, timedelta
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func, or_

from models import (
    Booking,
    ChartLog,
    CoachQuotaConfig,
    Passenger,
    RouteStation,
    Station,
    Train,
    User,
    db,
    utcnow_naive,
)
from routes.decorators import admin_required
from services.booking_service import (
    CLASS_LABELS,
    DISTANCE_MULTIPLIERS,
    MAX_ADVANCE_BOOKING_DAYS,
    archive_or_purge_old_transactions,
    get_ist_now,
)
from services.cancellation_service import cancel_passengers
from services.chart_service import (
    AUTO_CHART_HOURS_BEFORE,
    check_and_auto_prepare_charts,
    get_full_passenger_chart,
    get_upcoming_train_chart_statuses,
    prepare_reservation_chart,
)
from services.ticket_service import get_ticket_summary

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    auto_prepared = check_and_auto_prepare_charts(hours_before=AUTO_CHART_HOURS_BEFORE)
    if auto_prepared:
        flash(
            f"Auto-Charting Engine finalized {len(auto_prepared)} due departure(s) within T-{AUTO_CHART_HOURS_BEFORE}h.",
            "info",
        )

    total_revenue = (
        db.session.query(func.coalesce(func.sum(Booking.total_fare), 0.0))
        .filter(Booking.status != "CANCELLED")
        .scalar()
        or 0.0
    )
    pax_counts = dict(
        db.session.query(Passenger.current_status, func.count(Passenger.id))
        .filter(Passenger.is_cancelled.is_(False))
        .group_by(Passenger.current_status)
        .all()
    )
    active_trains = Train.query.filter_by(is_active=True).count()
    total_stations = Station.query.count()
    total_users = User.query.filter_by(role="user").count()

    radar = get_upcoming_train_chart_statuses()
    recent_bookings = (
        Booking.query.order_by(Booking.booking_time.desc()).limit(10).all()
    )
    recent_charts = ChartLog.query.order_by(ChartLog.prepared_at.desc()).limit(10).all()

    return render_template(
        "admin/dashboard.html",
        total_revenue=round(float(total_revenue), 2),
        cnf_count=pax_counts.get("CNF", 0),
        rac_count=pax_counts.get("RAC", 0),
        wl_count=pax_counts.get("WL", 0),
        active_trains=active_trains,
        total_stations=total_stations,
        total_users=total_users,
        radar=radar,
        recent_bookings=recent_bookings,
        recent_charts=recent_charts,
    )


@admin_bp.route("/auto-chart", methods=["GET", "POST"])
@admin_required
def auto_chart():
    prepared = check_and_auto_prepare_charts(hours_before=AUTO_CHART_HOURS_BEFORE)
    flash(
        f"T-{AUTO_CHART_HOURS_BEFORE}h Auto-Charting scan completed: {len(prepared)} train run(s) charted.",
        "success" if prepared else "info",
    )
    return redirect(url_for("admin.chart"))


@admin_bp.route("/chart", methods=["GET", "POST"])
@admin_required
def chart():
    if request.method == "POST":
        train_id = request.form.get("train_id", type=int)
        date_str = request.form.get("journey_date")
        try:
            jdate = datetime.strptime(date_str, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            flash("Invalid journey date provided for charting.", "danger")
            return redirect(url_for("admin.chart"))

        if not train_id:
            flash("Please select a train.", "danger")
            return redirect(url_for("admin.chart"))

        cl = prepare_reservation_chart(train_id, jdate)
        flash(
            f"Chart finalized for {cl.train.train_number} on {jdate.strftime('%d-%b-%Y')} "
            f"(CNF: {cl.cnf_count}, RAC: {cl.rac_count}, Auto-Cancelled WL: {cl.auto_cancelled_wl_count}).",
            "success",
        )
        return redirect(url_for("admin.view_chart", chart_log_id=cl.id))

    radar = get_upcoming_train_chart_statuses()
    recent_logs = ChartLog.query.order_by(ChartLog.prepared_at.desc()).limit(30).all()
    trains = Train.query.filter_by(is_active=True).order_by(Train.train_number.asc()).all()
    return render_template(
        "admin/chart.html",
        radar=radar,
        recent_logs=recent_logs,
        trains=trains,
        today=get_ist_now().date(),
    )


@admin_bp.route("/chart/view/<int:chart_log_id>")
@admin_required
def view_chart(chart_log_id):
    try:
        data = get_full_passenger_chart(chart_log_id)
    except ValueError:
        abort(404)
    return render_template("admin/chart_view.html", **data)


@admin_bp.route("/trains", methods=["GET", "POST"])
@admin_required
def trains():
    if request.method == "POST":
        train_number = (request.form.get("train_number") or "").strip()
        name = (request.form.get("name") or "").strip()
        src_id = request.form.get("source_station_id", type=int)
        dst_id = request.form.get("destination_station_id", type=int)
        operating_days = (request.form.get("operating_days") or "Daily").strip()
        dep_time = (request.form.get("departure_time") or "06:00").strip()
        arr_time = (request.form.get("arrival_time") or "18:00").strip()
        distance_km = request.form.get("distance_km", type=float) or 500.0
        day_number = request.form.get("day_number", type=int) or 1

        if not train_number or not name or not src_id or not dst_id or src_id == dst_id:
            flash("Valid train number, name, and distinct origin/destination are required.", "danger")
            return redirect(url_for("admin.trains"))

        if Train.query.filter_by(train_number=train_number).first():
            flash(f"Train {train_number} already exists.", "warning")
            return redirect(url_for("admin.trains"))

        train = Train(
            train_number=train_number,
            name=name,
            source_station_id=src_id,
            destination_station_id=dst_id,
            operating_days=operating_days,
            is_active=True,
        )
        db.session.add(train)
        db.session.flush()

        db.session.add(
            RouteStation(
                train_id=train.id,
                station_id=src_id,
                stop_number=1,
                distance_km=0.0,
                arrival_time="--:--",
                departure_time=dep_time,
                day_number=1,
            )
        )
        db.session.add(
            RouteStation(
                train_id=train.id,
                station_id=dst_id,
                stop_number=2,
                distance_km=distance_km,
                arrival_time=arr_time,
                departure_time="--:--",
                day_number=day_number,
            )
        )
        db.session.add(
            CoachQuotaConfig(
                train_id=train.id,
                travel_class="3A",
                total_cnf_seats=48,
                total_rac_seats=8,
                total_wl_seats=12,
                base_fare_per_km=1.8,
            )
        )
        db.session.add(
            CoachQuotaConfig(
                train_id=train.id,
                travel_class="SL",
                total_cnf_seats=72,
                total_rac_seats=12,
                total_wl_seats=20,
                base_fare_per_km=1.0,
            )
        )
        db.session.commit()
        flash(f"Train {train_number} ({name}) created with default 3A & SL quotas.", "success")
        return redirect(url_for("admin.train_detail", train_id=train.id))

    q = (request.args.get("q") or "").strip()
    query = Train.query
    if q:
        query = query.filter(
            or_(Train.train_number.ilike(f"%{q}%"), Train.name.ilike(f"%{q}%"))
        )
    train_list = query.order_by(Train.train_number.asc()).limit(150).all()
    stations = Station.query.order_by(Station.name.asc()).all()
    return render_template("admin/trains.html", trains=train_list, stations=stations, q=q)


@admin_bp.route("/train/<int:train_id>", methods=["GET", "POST"])
@admin_required
def train_detail(train_id):
    train = db.session.get(Train, train_id)
    if not train:
        abort(404)

    if request.method == "POST":
        action = request.form.get("action")
        if action == "add_route":
            station_id = request.form.get("station_id", type=int)
            stop_number = request.form.get("stop_number", type=int) or (len(train.routes) + 1)
            distance_km = request.form.get("distance_km", type=float) or 0.0
            arrival_time = (request.form.get("arrival_time") or "--:--").strip()
            departure_time = (request.form.get("departure_time") or "--:--").strip()
            day_number = request.form.get("day_number", type=int) or 1

            if not station_id:
                flash("Please select a station.", "danger")
                return redirect(url_for("admin.train_detail", train_id=train.id))

            # Shift existing stops at or after stop_number if inserting intermediate halt
            for existing in sorted(train.routes, key=lambda r: r.stop_number, reverse=True):
                if existing.stop_number >= stop_number:
                    existing.stop_number += 1

            db.session.add(
                RouteStation(
                    train_id=train.id,
                    station_id=station_id,
                    stop_number=stop_number,
                    distance_km=distance_km,
                    arrival_time=arrival_time,
                    departure_time=departure_time,
                    day_number=day_number,
                )
            )
            db.session.commit()
            flash("Route halt added to timetable.", "success")
        elif action == "save_quota":
            tclass = (request.form.get("travel_class") or "").upper()
            total_cnf = request.form.get("total_cnf_seats", type=int) or 48
            total_rac = request.form.get("total_rac_seats", type=int) or 8
            total_wl = request.form.get("total_wl_seats", type=int) or 12
            fare_km = request.form.get("base_fare_per_km", type=float) or DISTANCE_MULTIPLIERS.get(
                tclass, 1.0
            )
            if tclass not in CLASS_LABELS:
                flash("Invalid travel class.", "danger")
                return redirect(url_for("admin.train_detail", train_id=train.id))

            cfg = CoachQuotaConfig.query.filter_by(
                train_id=train.id, travel_class=tclass
            ).first()
            if cfg:
                cfg.total_cnf_seats = total_cnf
                cfg.total_rac_seats = total_rac
                cfg.total_wl_seats = total_wl
                cfg.base_fare_per_km = fare_km
            else:
                db.session.add(
                    CoachQuotaConfig(
                        train_id=train.id,
                        travel_class=tclass,
                        total_cnf_seats=total_cnf,
                        total_rac_seats=total_rac,
                        total_wl_seats=total_wl,
                        base_fare_per_km=fare_km,
                    )
                )
            db.session.commit()
            flash(f"Coach quota & fare config saved for {tclass}.", "success")

        return redirect(url_for("admin.train_detail", train_id=train.id))

    stations = Station.query.order_by(Station.name.asc()).all()
    return render_template(
        "admin/train_detail.html",
        train=train,
        stations=stations,
        class_labels=CLASS_LABELS,
    )


@admin_bp.route("/train/<int:train_id>/toggle-status", methods=["POST"])
@admin_required
def toggle_train_status(train_id):
    train = db.session.get(Train, train_id)
    if not train:
        abort(404)
    train.is_active = not train.is_active
    db.session.commit()
    state = "activated" if train.is_active else "deactivated"
    flash(f"Train {train.train_number} {state}.", "info")
    return redirect(request.referrer or url_for("admin.trains"))


@admin_bp.route("/stations", methods=["GET", "POST"])
@admin_required
def stations():
    if request.method == "POST":
        code = (request.form.get("code") or "").strip().upper()
        name = (request.form.get("name") or "").strip()
        city = (request.form.get("city") or "").strip()
        state = (request.form.get("state") or "").strip()

        if not code or not name or not city or not state:
            flash("All station fields (Code, Name, City, State) are required.", "danger")
            return redirect(url_for("admin.stations"))

        if Station.query.filter_by(code=code).first():
            flash(f"Station code {code} already exists.", "warning")
            return redirect(url_for("admin.stations"))

        db.session.add(Station(code=code, name=name, city=city, state=state))
        db.session.commit()
        flash(f"Station {name} ({code}) added to Network Master.", "success")
        return redirect(url_for("admin.stations"))

    q = (request.args.get("q") or "").strip()
    query = Station.query
    if q:
        query = query.filter(
            or_(
                Station.code.ilike(f"%{q}%"),
                Station.name.ilike(f"%{q}%"),
                Station.city.ilike(f"%{q}%"),
                Station.state.ilike(f"%{q}%"),
            )
        )
    station_list = query.order_by(Station.name.asc()).all()
    return render_template("admin/stations.html", stations=station_list, q=q)


@admin_bp.route("/bookings")
@admin_required
def bookings():
    pnr = (request.args.get("pnr") or "").strip()
    status = (request.args.get("status") or "").strip().upper()
    travel_class = (request.args.get("travel_class") or "").strip().upper()

    query = Booking.query
    if pnr:
        query = query.filter(Booking.pnr.ilike(f"%{pnr}%"))
    if status:
        query = query.filter(Booking.status == status)
    if travel_class:
        query = query.filter(Booking.travel_class == travel_class)

    booking_list = query.order_by(Booking.booking_time.desc()).limit(150).all()
    return render_template(
        "admin/bookings.html",
        bookings=booking_list,
        pnr=pnr,
        status=status,
        travel_class=travel_class,
        class_labels=CLASS_LABELS,
    )


@admin_bp.route("/booking/<int:booking_id>", methods=["GET", "POST"])
@admin_required
def booking_detail(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)

    if request.method == "POST":
        pax_ids = [int(x) for x in request.form.getlist("passenger_ids") if x.isdigit()]
        try:
            res = cancel_passengers(booking.id, pax_ids)
            flash(
                f"Admin cancelled {res['cancelled_count']} passenger(s). "
                f"Refund ₹{res['total_refund']:.2f}. Cascade: {res['promoted_rac_to_cnf']} RAC→CNF, "
                f"{res['promoted_wl_to_rac']} WL→RAC.",
                "success",
            )
            return redirect(url_for("admin.booking_detail", booking_id=booking.id))
        except ValueError as exc:
            flash(str(exc), "danger")

    summary = get_ticket_summary(booking)
    return render_template("admin/booking_detail.html", summary=summary)


@admin_bp.route("/users")
@admin_required
def users():
    role = (request.args.get("role") or "").strip().lower()
    q = (request.args.get("q") or "").strip()

    query = User.query
    if role in ("admin", "user"):
        query = query.filter(User.role == role)
    if q:
        query = query.filter(
            or_(
                User.username.ilike(f"%{q}%"),
                User.email.ilike(f"%{q}%"),
                User.full_name.ilike(f"%{q}%"),
            )
        )
    user_list = query.order_by(User.id.asc()).limit(150).all()

    counts = dict(
        db.session.query(Booking.user_id, func.count(Booking.id))
        .group_by(Booking.user_id)
        .all()
    )
    return render_template(
        "admin/users.html",
        users=user_list,
        booking_counts=counts,
        role=role,
        q=q,
    )


@admin_bp.route("/policies", methods=["GET", "POST"])
@admin_required
def policies():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "run_auto_chart":
            prepared = check_and_auto_prepare_charts(hours_before=AUTO_CHART_HOURS_BEFORE)
            flash(
                f"T-{AUTO_CHART_HOURS_BEFORE}h Auto-Charting executed: {len(prepared)} run(s) finalized.",
                "success" if prepared else "info",
            )
        elif action == "run_retention_archive":
            res = archive_or_purge_old_transactions(retention_days=5, purge=False)
            flash(
                f"5-Day Retention Archive completed: {res['archived']} booking(s) marked archived.",
                "success",
            )
        elif action == "run_retention_purge":
            res = archive_or_purge_old_transactions(retention_days=5, purge=True)
            flash(
                f"5-Day Retention Purge completed: {res['purged']} old booking(s) permanently purged.",
                "warning",
            )
        return redirect(url_for("admin.policies"))

    cutoff = utcnow_naive() - timedelta(days=5)
    pending_archive = Booking.query.filter(
        Booking.booking_time < cutoff, Booking.is_archived.is_(False)
    ).count()
    archived_count = Booking.query.filter(Booking.is_archived.is_(True)).count()
    total_charts = ChartLog.query.count()

    return render_template(
        "admin/policies.html",
        arp_days=MAX_ADVANCE_BOOKING_DAYS,
        auto_chart_hours=AUTO_CHART_HOURS_BEFORE,
        pending_archive=pending_archive,
        archived_count=archived_count,
        total_charts=total_charts,
    )
