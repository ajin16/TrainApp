import random
import re
from datetime import date, datetime, time, timedelta, timezone
from sqlalchemy import or_
from sqlalchemy.orm import aliased

from models import (
    AutopayMandate,
    Booking,
    ChartLog,
    CoachQuotaConfig,
    InsurancePolicy,
    Passenger,
    RouteStation,
    Station,
    Train,
    VikalpSelection,
    Wallet,
    WalletTransaction,
    db,
    utcnow_naive,
)

MAX_ADVANCE_BOOKING_DAYS = 30
TATKAL_OPEN_TIME = time(10, 0, 0)
INSURANCE_SUM_INSURED = 1000000.0
INSURANCE_PREMIUM_PER_PAX = 0.45
CARD_GATEWAY_FEE = 17.70

IST = timezone(timedelta(hours=5, minutes=30))

DISTANCE_MULTIPLIERS = {
    "1A": 3.5,
    "2A": 2.5,
    "3A": 1.8,
    "CC": 1.5,
    "SL": 1.0,
    "2S": 0.6,
}

RESERVATION_FEES = {
    "1A": 40.0,
    "2A": 40.0,
    "3A": 40.0,
    "CC": 20.0,
    "SL": 20.0,
    "2S": 20.0,
}

SUPERFAST_CHARGES = {
    "1A": 45.0,
    "2A": 45.0,
    "3A": 45.0,
    "CC": 30.0,
    "SL": 30.0,
    "2S": 30.0,
}

GST_RATES = {
    "1A": 0.05,
    "2A": 0.05,
    "3A": 0.05,
    "CC": 0.05,
    "SL": 0.0,
    "2S": 0.0,
}

COACH_PREFIXES = {
    "1A": "H",
    "2A": "A",
    "3A": "B",
    "SL": "S",
    "CC": "C",
    "2S": "D",
}

CLASS_LABELS = {
    "1A": "AC First Class (1A)",
    "2A": "AC 2 Tier (2A)",
    "3A": "AC 3 Tier (3A)",
    "CC": "AC Chair Car (CC)",
    "SL": "Sleeper (SL)",
    "2S": "Second Sitting (2S)",
}

QUOTA_LABELS = {
    "GN": "General (GN)",
    "TQ": "Tatkal (TQ)",
    "PT": "Premium Tatkal (PT)",
    "CB": "Current Booking (CB)",
    "LD": "Ladies (LD)",
    "SS": "Senior Citizen / Lower Berth (SS)",
}


def get_ist_now() -> datetime:
    """Return current Indian Standard Time (UTC+05:30) as a naive datetime."""
    return datetime.now(IST).replace(tzinfo=None)


def validate_advance_reservation_period(
    journey_date: date,
    max_days: int = MAX_ADVANCE_BOOKING_DAYS,
    today: date | None = None,
) -> tuple[bool, str | None]:
    """Validate that journey_date falls within [today, today + max_days]."""
    today_date = today or get_ist_now().date()
    if journey_date < today_date:
        return False, "Journey date cannot be in the past."
    if journey_date > today_date + timedelta(days=max_days):
        return (
            False,
            f"Advance Reservation Period (ARP) violation: Bookings are restricted up to {max_days} days in advance.",
        )
    return True, None


def validate_quota_rules(
    train_id: int,
    journey_date: date,
    quota: str,
    now: datetime | None = None,
) -> tuple[bool, str | None]:
    """Validate ARP, Tatkal 10:00 AM / tomorrow lock, and Current Booking chart state."""
    server_now = now or get_ist_now()
    today_date = server_now.date()
    ok, arp_err = validate_advance_reservation_period(journey_date, today=today_date)
    if not ok:
        return False, arp_err

    q = (quota or "GN").strip().upper()
    if q not in QUOTA_LABELS:
        return False, f"Unsupported quota '{q}'."

    if q in ("TQ", "PT"):
        tomorrow = today_date + timedelta(days=1)
        if journey_date != tomorrow:
            return (
                False,
                f"{QUOTA_LABELS[q]} booking is only permitted for journeys departing tomorrow ({tomorrow.strftime('%d-%b-%Y')}).",
            )
        if server_now.time() < TATKAL_OPEN_TIME:
            return (
                False,
                f"{QUOTA_LABELS[q]} booking opens daily at 10:00 AM IST.",
            )

    if q == "CB":
        chart_exists = ChartLog.query.filter_by(
            train_id=train_id, journey_date=journey_date
        ).first()
        if not chart_exists:
            return (
                False,
                "Current Booking (CB) opens only after the reservation chart has been prepared.",
            )

    return True, None


def resolve_station(query_str: str | None) -> Station | None:
    """Resolve station input by 'Name (CODE)', code, name, or city."""
    if not query_str:
        return None
    cleaned = query_str.strip()
    if not cleaned:
        return None

    paren_match = re.search(r"\(([A-Za-z0-9]{2,10})\)\s*$", cleaned)
    if paren_match:
        st = Station.query.filter(
            Station.code == paren_match.group(1).upper()
        ).first()
        if st:
            return st

    st = Station.query.filter(Station.code == cleaned.upper()).first()
    if st:
        return st

    st = Station.query.filter(
        or_(Station.name.ilike(cleaned), Station.city.ilike(cleaned))
    ).first()
    if st:
        return st

    st = Station.query.filter(
        or_(
            Station.name.ilike(f"{cleaned}%"),
            Station.city.ilike(f"{cleaned}%"),
        )
    ).first()
    if st:
        return st

    return Station.query.filter(
        or_(
            Station.name.ilike(f"%{cleaned}%"),
            Station.city.ilike(f"%{cleaned}%"),
            Station.code.ilike(f"%{cleaned}%"),
        )
    ).first()


def is_train_operating_on_date(operating_days: str | None, journey_date: date) -> bool:
    """Check if a train operates on the given weekday."""
    if not operating_days or "daily" in operating_days.lower():
        return True
    short_day = journey_date.strftime("%a").lower()
    full_day = journey_date.strftime("%A").lower()
    tokens = [t.strip().lower() for t in re.split(r"[,;/\s]+", operating_days) if t.strip()]
    return short_day in tokens or full_day in tokens


def parse_time_to_mins(time_str: str, day_number: int = 1) -> int:
    """Convert HH:MM + day_number into cumulative minutes from Day 1 00:00."""
    if not time_str or "--" in time_str:
        return (day_number - 1) * 1440
    parts = time_str.strip().split(":")
    hh = int(parts[0])
    mm = int(parts[1])
    return (max(1, day_number) - 1) * 1440 + hh * 60 + mm


def compute_journey_duration(
    dep_time: str, dep_day: int, arr_time: str, arr_day: int
) -> tuple[int, str]:
    """Compute segment journey duration in minutes and formatted 'Xh YYm' string."""
    dep_mins = parse_time_to_mins(dep_time, dep_day)
    arr_mins = parse_time_to_mins(arr_time, arr_day)
    delta = arr_mins - dep_mins
    if delta < 0:
        delta += 1440
    return delta, f"{delta // 60}h {delta % 60:02d}m"


def get_coach_and_berth(travel_class: str, seat_no: int) -> tuple[str, str]:
    """Compute deterministic coach label and berth/seat type from class & seat number."""
    cls = (travel_class or "SL").upper()
    prefix = COACH_PREFIXES.get(cls, "S")
    coach_num = ((max(1, seat_no) - 1) // 72) + 1
    coach_no = f"{prefix}{coach_num}"
    berth_type = assign_berth_type(cls, seat_no)
    return coach_no, berth_type


def assign_berth_type(travel_class: str, seat_no: int) -> str:
    """Determine IRCTC berth/seat type for a given class and 1-based seat number."""
    cls = (travel_class or "SL").upper()
    idx = max(1, seat_no) - 1
    if cls in ("3A", "SL"):
        cycle = [
            "Lower",
            "Middle",
            "Upper",
            "Lower",
            "Middle",
            "Upper",
            "Side Lower",
            "Side Upper",
        ]
        return cycle[idx % 8]
    if cls == "2A":
        cycle = [
            "Lower",
            "Upper",
            "Lower",
            "Upper",
            "Side Lower",
            "Side Upper",
        ]
        return cycle[idx % 6]
    if cls in ("CC", "2S"):
        cycle = ["Window", "Middle", "Aisle", "Aisle", "Window"]
        return cycle[idx % 5]
    if cls == "1A":
        return "Cabin" if seat_no % 2 == 1 else "Coupe"
    return "Lower"


def get_quota_pool_bounds(config: CoachQuotaConfig, quota: str) -> dict:
    """Partition CoachQuotaConfig capacity into 70% General and 30% Tatkal pools."""
    total_cnf = max(1, int(config.total_cnf_seats))
    total_rac = max(0, int(config.total_rac_seats))
    total_wl = max(0, int(config.total_wl_seats))

    tatkal_cnf = max(1, round(total_cnf * 0.30))
    tatkal_wl = max(1, round(total_wl * 0.30)) if total_wl > 0 else 1
    general_cnf = max(0, total_cnf - tatkal_cnf)

    q = (quota or "GN").upper()
    if q in ("TQ", "PT"):
        min_seat = general_cnf + 1 if general_cnf < total_cnf else 1
        max_seat = total_cnf
        pool_cnf = max(0, max_seat - min_seat + 1)
    elif q == "CB":
        min_seat = 1
        max_seat = total_cnf
        pool_cnf = total_cnf
    else:
        min_seat = 1
        max_seat = general_cnf
        pool_cnf = general_cnf

    return {
        "total_cnf": total_cnf,
        "total_rac": total_rac,
        "total_wl": total_wl,
        "general_cnf": general_cnf,
        "tatkal_cnf": tatkal_cnf,
        "tatkal_wl": tatkal_wl,
        "min_seat": min_seat,
        "max_seat": max_seat,
        "pool_cnf": pool_cnf,
    }


def calculate_fare(
    distance_km: float,
    travel_class: str,
    quota: str = "GN",
    cnf_count: int = 0,
    total_cnf: int = 1,
    base_fare_per_km: float | None = None,
) -> dict:
    """Calculate IRCTC per-passenger fare breakdown including surcharges, surge & GST."""
    cls = (travel_class or "SL").upper()
    q = (quota or "GN").upper()
    multiplier = (
        base_fare_per_km
        if base_fare_per_km and base_fare_per_km > 0
        else DISTANCE_MULTIPLIERS.get(cls, 1.0)
    )
    base_fare = max(50.0, round(float(distance_km) * float(multiplier), 2))
    reservation_fee = RESERVATION_FEES.get(cls, 20.0)
    superfast_charge = SUPERFAST_CHARGES.get(cls, 30.0)

    tatkal_charge = 0.0
    surge_factor = 1.0
    if q == "TQ":
        if cls in ("1A", "2A"):
            tatkal_charge = max(400.0, round(0.30 * base_fare, 2))
        elif cls in ("3A", "CC"):
            tatkal_charge = max(300.0, round(0.30 * base_fare, 2))
        elif cls == "SL":
            tatkal_charge = max(100.0, round(0.20 * base_fare, 2))
        else:
            tatkal_charge = max(15.0, round(0.10 * base_fare, 2))
    elif q == "PT":
        ratio = max(0.0, min(1.0, float(cnf_count) / max(1, int(total_cnf))))
        surge_factor = round(1.5 + ratio * 0.5, 4)
        if cls in ("1A", "2A", "3A", "CC"):
            tatkal_charge = round(max(400.0, 0.35 * base_fare) * surge_factor, 2)
        else:
            tatkal_charge = round(max(150.0, 0.25 * base_fare) * surge_factor, 2)

    subtotal = round(base_fare + reservation_fee + superfast_charge + tatkal_charge, 2)
    gst_rate = GST_RATES.get(cls, 0.0)
    gst = round(subtotal * gst_rate, 2)
    per_passenger = round(subtotal + gst, 2)

    return {
        "base_fare": base_fare,
        "reservation_fee": reservation_fee,
        "superfast_charge": superfast_charge,
        "tatkal_charge": tatkal_charge,
        "surge_factor": surge_factor,
        "subtotal": subtotal,
        "gst": gst,
        "per_passenger": per_passenger,
    }


def _get_active_class_passengers(
    train_id: int, journey_date: date, travel_class: str
) -> list[tuple[Passenger, Booking]]:
    return (
        db.session.query(Passenger, Booking)
        .join(Booking, Passenger.booking_id == Booking.id)
        .filter(
            Booking.train_id == train_id,
            Booking.journey_date == journey_date,
            Booking.travel_class == travel_class,
            Passenger.is_cancelled.is_(False),
        )
        .order_by(Passenger.id.asc())
        .all()
    )


def get_class_availability(
    train_id: int,
    journey_date: date,
    config: CoachQuotaConfig,
    quota: str = "GN",
) -> dict:
    """Compute live seat/RAC/WL availability and display status for a train class & quota."""
    q = (quota or "GN").upper()
    bounds = get_quota_pool_bounds(config, q)
    active_rows = _get_active_class_passengers(
        train_id, journey_date, config.travel_class
    )

    occupied_seats = {
        p.seat_no
        for p, _ in active_rows
        if p.current_status == "CNF" and p.seat_no is not None
    }
    pool_seats = list(range(bounds["min_seat"], bounds["max_seat"] + 1))
    free_pool_seats = [s for s in pool_seats if s not in occupied_seats]

    active_rac = [p for p, _ in active_rows if p.current_status == "RAC"]
    active_gn_wl = [
        p
        for p, b in active_rows
        if p.current_status == "WL" and (b.quota or "GN").upper() in ("GN", "LD", "SS")
    ]
    active_tq_wl = [
        p
        for p, b in active_rows
        if p.current_status == "WL" and (b.quota or "GN").upper() in ("TQ", "PT")
    ]

    chart_prepared = (
        ChartLog.query.filter_by(train_id=train_id, journey_date=journey_date).first()
        is not None
    )

    cnf_used_in_pool = len(pool_seats) - len(free_pool_seats)
    avail_cnf = len(free_pool_seats)

    if q == "CB":
        if not chart_prepared:
            status_code = "NOT_OPEN"
            display_text = "Chart Not Prepared"
            bookable = False
        elif avail_cnf > 0:
            status_code = "CURR_AVBL"
            display_text = f"CURR_AVBL-{avail_cnf}"
            bookable = True
        else:
            status_code = "NAV"
            display_text = "REGRET / FULL"
            bookable = False
    elif q == "PT":
        if avail_cnf > 0:
            status_code = "AVAILABLE"
            display_text = f"AVAILABLE-{avail_cnf}"
            bookable = True
        else:
            status_code = "NAV"
            display_text = "NOT AVAILABLE"
            bookable = False
    elif q == "TQ":
        if avail_cnf > 0:
            status_code = "AVAILABLE"
            display_text = f"AVAILABLE-{avail_cnf}"
            bookable = True
        elif len(active_tq_wl) < bounds["tatkal_wl"]:
            next_wl = len(active_tq_wl) + 1
            status_code = "WL"
            display_text = f"TQWL {next_wl}"
            bookable = True
        else:
            status_code = "NAV"
            display_text = "TQWL REGRET"
            bookable = False
    else:
        # GN, LD, SS
        if avail_cnf > 0:
            status_code = "AVAILABLE"
            display_text = f"AVAILABLE-{avail_cnf}"
            bookable = True
        elif len(active_rac) < bounds["total_rac"]:
            next_rac = len(active_rac) + 1
            status_code = "RAC"
            display_text = f"RAC {next_rac}"
            bookable = True
        elif len(active_gn_wl) < bounds["total_wl"]:
            next_wl = len(active_gn_wl) + 1
            status_code = "WL"
            display_text = f"WL {next_wl}"
            bookable = True
        else:
            status_code = "NAV"
            display_text = "REGRET / WL FULL"
            bookable = False

    return {
        "travel_class": config.travel_class,
        "class_label": CLASS_LABELS.get(config.travel_class, config.travel_class),
        "quota": q,
        "status_code": status_code,
        "display_text": display_text,
        "bookable": bookable,
        "available_cnf": avail_cnf,
        "free_seats": free_pool_seats,
        "occupied_seats": occupied_seats,
        "cnf_used_in_pool": cnf_used_in_pool,
        "pool_cnf": bounds["pool_cnf"],
        "total_cnf": bounds["total_cnf"],
        "general_cnf": bounds["general_cnf"],
        "tatkal_cnf": bounds["tatkal_cnf"],
        "rac_count": len(active_rac),
        "total_rac": bounds["total_rac"],
        "gn_wl_count": len(active_gn_wl),
        "total_wl": bounds["total_wl"],
        "tq_wl_count": len(active_tq_wl),
        "tatkal_wl": bounds["tatkal_wl"],
        "chart_prepared": chart_prepared,
    }


def search_trains(
    from_query: str,
    to_query: str,
    journey_date: date,
    quota: str = "GN",
) -> dict:
    """
    Search active trains between any two stations (including intermediate halts)
    operating on journey_date, returning sorted results and computed fares.
    """
    from_station = resolve_station(from_query)
    to_station = resolve_station(to_query)
    if not from_station or not to_station:
        return {
            "from_station": from_station,
            "to_station": to_station,
            "results": [],
            "error": "Please select valid origin and destination stations from the directory.",
        }
    if from_station.id == to_station.id:
        return {
            "from_station": from_station,
            "to_station": to_station,
            "results": [],
            "error": "Origin and destination stations cannot be the same.",
        }

    rs_from = aliased(RouteStation)
    rs_to = aliased(RouteStation)

    matches = (
        db.session.query(Train, rs_from, rs_to)
        .join(rs_from, Train.id == rs_from.train_id)
        .join(rs_to, Train.id == rs_to.train_id)
        .filter(
            Train.is_active.is_(True),
            rs_from.station_id == from_station.id,
            rs_to.station_id == to_station.id,
            rs_from.stop_number < rs_to.stop_number,
        )
        .all()
    )

    q = (quota or "GN").upper()
    results = []
    for train, src_stop, dst_stop in matches:
        if not is_train_operating_on_date(train.operating_days, journey_date):
            continue

        distance_km = max(1.0, round(dst_stop.distance_km - src_stop.distance_km, 1))
        dep_time = (
            src_stop.departure_time
            if src_stop.departure_time and "--" not in src_stop.departure_time
            else src_stop.arrival_time
        )
        arr_time = (
            dst_stop.arrival_time
            if dst_stop.arrival_time and "--" not in dst_stop.arrival_time
            else dst_stop.departure_time
        )
        dur_mins, dur_str = compute_journey_duration(
            dep_time, src_stop.day_number, arr_time, dst_stop.day_number
        )

        class_cards = []
        ordered_classes = ["1A", "2A", "3A", "CC", "SL", "2S"]
        configs_by_cls = {c.travel_class: c for c in train.configs}
        for cls in ordered_classes:
            cfg = configs_by_cls.get(cls)
            if not cfg:
                continue
            avail = get_class_availability(train.id, journey_date, cfg, quota=q)
            fare = calculate_fare(
                distance_km=distance_km,
                travel_class=cls,
                quota=q,
                cnf_count=avail["cnf_used_in_pool"],
                total_cnf=max(1, avail["pool_cnf"]),
                base_fare_per_km=cfg.base_fare_per_km,
            )
            avail["fare"] = fare["per_passenger"]
            avail["fare_breakdown"] = fare
            class_cards.append(avail)

        results.append(
            {
                "train": train,
                "from_station": from_station,
                "to_station": to_station,
                "from_stop": src_stop,
                "to_stop": dst_stop,
                "departure_time": dep_time,
                "arrival_time": arr_time,
                "departure_day": src_stop.day_number,
                "arrival_day": dst_stop.day_number,
                "distance_km": distance_km,
                "duration_mins": dur_mins,
                "duration_str": dur_str,
                "classes": class_cards,
            }
        )

    results.sort(key=lambda r: parse_time_to_mins(r["departure_time"], 1))
    return {
        "from_station": from_station,
        "to_station": to_station,
        "results": results,
        "error": None,
    }


def find_available_seat_number(
    travel_class: str,
    age: int,
    berth_preference: str,
    occupied_seats: set[int],
    min_seat: int,
    max_seat: int,
    preferred_seat_no: int | None = None,
) -> int | None:
    """
    Find a collision-free seat number within [min_seat, max_seat].
    Honors explicit preferred_seat_no if free, applies Senior Citizen Lower berth
    priority, and scans for matching berth preferences.
    """
    if (
        preferred_seat_no is not None
        and 1 <= int(preferred_seat_no) <= 500
        and min_seat <= int(preferred_seat_no) <= max_seat
        and int(preferred_seat_no) not in occupied_seats
    ):
        return int(preferred_seat_no)

    free_seats = [
        s for s in range(min_seat, max_seat + 1) if s not in occupied_seats
    ]
    if not free_seats:
        return None

    target_pref = (berth_preference or "No Preference").strip()
    if int(age) >= 60 and target_pref in ("No Preference", "", "Lower"):
        if travel_class in ("CC", "2S"):
            target_pref = "Window"
        elif travel_class != "1A":
            target_pref = "Lower"

    if target_pref and target_pref != "No Preference":
        for seat in free_seats:
            if assign_berth_type(travel_class, seat).lower() == target_pref.lower():
                return seat

    return free_seats[0]


def generate_unique_pnr() -> str:
    """Generate a unique 10-digit IRCTC PNR starting with 2, 4, 6, or 8."""
    for _ in range(50):
        pnr = f"{random.choice(['2', '4', '6', '8'])}{random.randint(100000000, 999999999)}"
        if not Booking.query.filter_by(pnr=pnr).first():
            return pnr
    raise RuntimeError("Failed to generate unique PNR after retries.")


def book_ticket(
    user_id: int,
    train_id: int,
    from_station_id: int,
    to_station_id: int,
    journey_date: date,
    travel_class: str,
    quota: str,
    passengers_data: list[dict],
    payment_method: str = "UPI",
    booking_channel: str = "WEB",
    travel_insurance_opted: bool = False,
    nominee_name: str | None = None,
    vikalp_opted: bool = False,
    alternate_train_ids: list[int] | None = None,
    mandate_id: int | None = None,
    now: datetime | None = None,
) -> Booking:
    """Execute end-to-end atomic booking, payment validation, seat allocation, insurance, and Vikalp."""
    if not passengers_data or not (1 <= len(passengers_data) <= 6):
        raise ValueError("Between 1 and 6 passengers are allowed per ticket.")

    q = (quota or "GN").upper()
    cls = (travel_class or "SL").upper()
    pay_method = (payment_method or "UPI").upper()
    channel = (booking_channel or "WEB").upper()

    ok, err = validate_quota_rules(train_id, journey_date, q, now=now)
    if not ok:
        raise ValueError(err)

    train = db.session.get(Train, train_id)
    if not train or not train.is_active:
        raise ValueError("Selected train is inactive or does not exist.")

    if not is_train_operating_on_date(train.operating_days, journey_date):
        raise ValueError(
            f"Train {train.train_number} does not operate on {journey_date.strftime('%A')}."
        )

    src_stop = RouteStation.query.filter_by(
        train_id=train_id, station_id=from_station_id
    ).first()
    dst_stop = RouteStation.query.filter_by(
        train_id=train_id, station_id=to_station_id
    ).first()
    if not src_stop or not dst_stop or src_stop.stop_number >= dst_stop.stop_number:
        raise ValueError("Invalid boarding and deboarding station sequence.")

    cfg = CoachQuotaConfig.query.filter_by(
        train_id=train_id, travel_class=cls
    ).first()
    if not cfg:
        raise ValueError(f"Class {cls} is not configured on train {train.train_number}.")

    distance_km = max(1.0, round(dst_stop.distance_km - src_stop.distance_km, 1))
    avail = get_class_availability(train_id, journey_date, cfg, quota=q)
    bounds = get_quota_pool_bounds(cfg, q)

    fare_info = calculate_fare(
        distance_km=distance_km,
        travel_class=cls,
        quota=q,
        cnf_count=avail["cnf_used_in_pool"],
        total_cnf=max(1, avail["pool_cnf"]),
        base_fare_per_km=cfg.base_fare_per_km,
    )
    pax_count = len(passengers_data)
    insurance_premium = (
        round(INSURANCE_PREMIUM_PER_PAX * pax_count, 2)
        if travel_insurance_opted
        else 0.0
    )
    gateway_fee = CARD_GATEWAY_FEE if pay_method == "CARD" else 0.0
    total_fare = round(
        fare_info["per_passenger"] * pax_count + insurance_premium + gateway_fee, 2
    )

    # Validate Payment BEFORE creating DB booking
    wallet = None
    if pay_method == "EWALLET":
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        if not wallet or wallet.balance < total_fare:
            bal = wallet.balance if wallet else 0.0
            raise ValueError(
                f"Insufficient IRCTC e-Wallet balance (Available: ₹{bal:.2f}, Required: ₹{total_fare:.2f})."
            )
    elif pay_method == "UPI_AUTOPAY":
        mandate_q = AutopayMandate.query.filter_by(user_id=user_id, is_active=True)
        if mandate_id:
            mandate = mandate_q.filter_by(id=mandate_id).first()
        else:
            mandate = mandate_q.order_by(AutopayMandate.id.asc()).first()
        if not mandate:
            raise ValueError("No active UPI AutoPay mandate found for your account.")
        if mandate.max_limit < total_fare:
            raise ValueError(
                f"UPI AutoPay mandate limit (₹{mandate.max_limit:.2f}) is below ticket fare (₹{total_fare:.2f})."
            )

    # Simulate / allocate seats & check capacity before committing
    occupied_seats = set(avail["occupied_seats"])
    rac_count = avail["rac_count"]
    gn_wl_count = avail["gn_wl_count"]
    tq_wl_count = avail["tq_wl_count"]

    allocated_passengers = []
    has_wl = False
    for pax in passengers_data:
        name = (pax.get("name") or "").strip()
        age = int(pax.get("age", 0))
        gender = (pax.get("gender") or "Male").strip()
        berth_pref = (pax.get("berth_preference") or "No Preference").strip()
        pref_seat_raw = pax.get("preferred_seat_no")
        pref_seat_no = (
            int(pref_seat_raw)
            if pref_seat_raw not in (None, "", "None")
            else None
        )

        if not name or age <= 0 or age > 125:
            raise ValueError("Each passenger must have a valid name and age (1–125).")

        seat_no = find_available_seat_number(
            travel_class=cls,
            age=age,
            berth_preference=berth_pref,
            occupied_seats=occupied_seats,
            min_seat=bounds["min_seat"],
            max_seat=bounds["max_seat"],
            preferred_seat_no=pref_seat_no,
        )

        if seat_no is not None:
            occupied_seats.add(seat_no)
            coach_no, berth_type = get_coach_and_berth(cls, seat_no)
            allocated_passengers.append(
                {
                    "name": name,
                    "age": age,
                    "gender": gender,
                    "berth_preference": berth_pref,
                    "booking_status": "CNF",
                    "current_status": "CNF",
                    "coach_no": coach_no,
                    "seat_no": seat_no,
                    "berth_type": berth_type,
                    "rac_wl_number": None,
                }
            )
            continue

        # Not enough CNF seats in pool -> handle quota-specific fallback
        if q in ("PT", "CB"):
            raise ValueError(
                f"Confirmed seats exhausted for {QUOTA_LABELS[q]} in {cls}."
            )
        if q == "TQ":
            if tq_wl_count < bounds["tatkal_wl"]:
                tq_wl_count += 1
                has_wl = True
                allocated_passengers.append(
                    {
                        "name": name,
                        "age": age,
                        "gender": gender,
                        "berth_preference": berth_pref,
                        "booking_status": f"TQWL / {tq_wl_count}",
                        "current_status": "WL",
                        "coach_no": "WL",
                        "seat_no": None,
                        "berth_type": "No Berth Allocated",
                        "rac_wl_number": tq_wl_count,
                    }
                )
            else:
                raise ValueError("Tatkal Waiting List (TQWL) limit reached.")
        else:
            # GN / LD / SS -> RAC -> WL -> NAV
            if rac_count < bounds["total_rac"]:
                rac_count += 1
                allocated_passengers.append(
                    {
                        "name": name,
                        "age": age,
                        "gender": gender,
                        "berth_preference": berth_pref,
                        "booking_status": f"RAC / {rac_count}",
                        "current_status": "RAC",
                        "coach_no": "RAC",
                        "seat_no": None,
                        "berth_type": "Side Lower (Shared)",
                        "rac_wl_number": rac_count,
                    }
                )
            elif gn_wl_count < bounds["total_wl"]:
                gn_wl_count += 1
                has_wl = True
                allocated_passengers.append(
                    {
                        "name": name,
                        "age": age,
                        "gender": gender,
                        "berth_preference": berth_pref,
                        "booking_status": f"WL / {gn_wl_count}",
                        "current_status": "WL",
                        "coach_no": "WL",
                        "seat_no": None,
                        "berth_type": "No Berth Allocated",
                        "rac_wl_number": gn_wl_count,
                    }
                )
            else:
                raise ValueError(f"Waiting List full for {cls} on selected date.")

    pnr = generate_unique_pnr()
    chart_already_prepared = (
        ChartLog.query.filter_by(train_id=train_id, journey_date=journey_date).first()
        is not None
    )

    booking = Booking(
        pnr=pnr,
        user_id=user_id,
        train_id=train_id,
        from_station_id=from_station_id,
        to_station_id=to_station_id,
        journey_date=journey_date,
        travel_class=cls,
        quota=q,
        total_fare=total_fare,
        booking_time=utcnow_naive(),
        status="BOOKED",
        chart_prepared=chart_already_prepared,
        is_archived=False,
        booking_channel=channel,
        payment_method=pay_method,
        gateway_fee=gateway_fee,
        vikalp_opted=bool(vikalp_opted and has_wl and alternate_train_ids),
        travel_insurance_opted=bool(travel_insurance_opted),
        insurance_premium=insurance_premium,
    )
    db.session.add(booking)
    db.session.flush()

    for pax_row in allocated_passengers:
        db.session.add(Passenger(booking_id=booking.id, **pax_row))

    if pay_method == "EWALLET" and wallet is not None:
        wallet.balance = round(wallet.balance - total_fare, 2)
        tx_ref = f"EW-DB-{pnr}-{random.randint(100, 999)}"
        db.session.add(
            WalletTransaction(
                wallet_id=wallet.id,
                tx_ref=tx_ref,
                tx_type="DEBIT",
                amount=total_fare,
                description=f"Ticket Booking PNR {pnr} ({train.train_number})",
                reference_pnr=pnr,
            )
        )

    if travel_insurance_opted:
        policy_num = f"SBI-IRCTC-{10000 + booking.id}"
        if InsurancePolicy.query.filter_by(policy_number=policy_num).first():
            policy_num = f"SBI-IRCTC-{booking.id}-{random.randint(100, 999)}"
        db.session.add(
            InsurancePolicy(
                policy_number=policy_num,
                booking_id=booking.id,
                user_id=user_id,
                provider_name="SBI General / Liberty Travel Insurance",
                sum_insured=INSURANCE_SUM_INSURED,
                premium_amount=insurance_premium,
                insured_passengers_count=pax_count,
                nominee_name=(nominee_name or "").strip() or None,
                status="ACTIVE",
            )
        )

    if vikalp_opted and has_wl and alternate_train_ids:
        seen_alts = set()
        for alt_id in alternate_train_ids[:3]:
            alt_int = int(alt_id)
            if alt_int == train_id or alt_int in seen_alts:
                continue
            seen_alts.add(alt_int)
            db.session.add(
                VikalpSelection(
                    booking_id=booking.id,
                    alternate_train_id=alt_int,
                    alternate_journey_date=journey_date,
                    status="OPTED",
                )
            )

    db.session.commit()
    return booking


def get_chart_vacancies(
    train_id: int,
    journey_date: date,
    travel_class: str,
    only_lower: bool = False,
) -> dict:
    """Build live coach-by-coach seat vacancy matrix for a train run & class."""
    cls = (travel_class or "3A").upper()
    cfg = CoachQuotaConfig.query.filter_by(
        train_id=train_id, travel_class=cls
    ).first()
    if not cfg:
        return {"coaches": [], "total_vacant": 0, "total_seats": 0, "error": "Class not configured."}

    avail = get_class_availability(train_id, journey_date, cfg, quota="GN")
    bounds = get_quota_pool_bounds(cfg, "GN")
    occupied = avail["occupied_seats"]

    coaches_map: dict[str, list[dict]] = {}
    vacant_seats = []
    for seat_no in range(1, bounds["total_cnf"] + 1):
        coach_no, berth_type = get_coach_and_berth(cls, seat_no)
        is_occ = seat_no in occupied
        pool = "GN" if seat_no <= bounds["general_cnf"] else "TQ"
        is_lower_window = berth_type in ("Lower", "Side Lower", "Window")
        if only_lower and (is_occ or not is_lower_window):
            include_in_filter = False
        else:
            include_in_filter = True

        seat_info = {
            "seat_no": seat_no,
            "coach_no": coach_no,
            "berth_type": berth_type,
            "is_occupied": is_occ,
            "pool": pool,
            "is_lower_window": is_lower_window,
            "matches_filter": include_in_filter,
        }
        coaches_map.setdefault(coach_no, []).append(seat_info)
        if not is_occ and (not only_lower or is_lower_window):
            vacant_seats.append(seat_info)

    coaches = [
        {
            "coach_no": c_name,
            "seats": seats,
            "vacant_count": sum(1 for s in seats if not s["is_occupied"]),
            "filtered_vacant_count": sum(
                1 for s in seats if not s["is_occupied"] and s["matches_filter"]
            ),
        }
        for c_name, seats in coaches_map.items()
    ]

    return {
        "coaches": coaches,
        "vacant_seats": vacant_seats,
        "total_vacant": len(vacant_seats),
        "total_seats": bounds["total_cnf"],
        "general_cnf": bounds["general_cnf"],
        "tatkal_cnf": bounds["tatkal_cnf"],
        "error": None,
    }


def find_alternate_trains_for_route(
    from_station_id: int,
    to_station_id: int,
    journey_date: date,
    exclude_train_id: int | None = None,
    travel_class: str | None = None,
) -> list[dict]:
    """Find active same-corridor trains suitable as Vikalp alternates."""
    rs_from = aliased(RouteStation)
    rs_to = aliased(RouteStation)

    q = (
        db.session.query(Train, rs_from, rs_to)
        .join(rs_from, Train.id == rs_from.train_id)
        .join(rs_to, Train.id == rs_to.train_id)
        .filter(
            Train.is_active.is_(True),
            rs_from.station_id == from_station_id,
            rs_to.station_id == to_station_id,
            rs_from.stop_number < rs_to.stop_number,
        )
    )
    if exclude_train_id:
        q = q.filter(Train.id != exclude_train_id)

    alternates = []
    for train, src_stop, dst_stop in q.all():
        if not is_train_operating_on_date(train.operating_days, journey_date):
            continue
        available_cnf = 0
        if travel_class:
            cfg = CoachQuotaConfig.query.filter_by(
                train_id=train.id, travel_class=travel_class
            ).first()
            if not cfg:
                continue
            avail = get_class_availability(train.id, journey_date, cfg, quota="GN")
            available_cnf = avail["available_cnf"]
        alternates.append(
            {
                "train": train,
                "departure_time": src_stop.departure_time,
                "arrival_time": dst_stop.arrival_time,
                "available_cnf": available_cnf,
            }
        )
    return alternates


def archive_or_purge_old_transactions(
    retention_days: int = 5,
    purge: bool = False,
    now: datetime | None = None,
) -> dict:
    """Apply the 5-day booking retention policy: soft-archive or hard-purge."""
    ref_now = now or utcnow_naive()
    cutoff = ref_now - timedelta(days=int(retention_days))

    query = Booking.query.filter(Booking.booking_time < cutoff)
    if not purge:
        query = query.filter(Booking.is_archived.is_(False))

    targets = query.all()
    count = len(targets)
    if purge:
        for b in targets:
            db.session.delete(b)
        db.session.commit()
        return {"archived": 0, "purged": count, "cutoff": cutoff}

    for b in targets:
        b.is_archived = True
        b.archived_at = ref_now
    db.session.commit()
    return {"archived": count, "purged": 0, "cutoff": cutoff}
