import random
import re
import string
from datetime import datetime, date, timedelta, time
from models import (
    db, Train, RouteStation, Station, CoachQuotaConfig, Booking, Passenger,
    ChartLog, VikalpSelection, InsurancePolicy, Wallet, WalletTransaction,
    AutopayMandate, UserLoyaltyAccount, LoyaltyTransaction, utcnow
)

BERTH_TYPES_SLEEPER_3AC = ['Lower', 'Middle', 'Upper', 'Lower', 'Middle', 'Upper', 'Side Lower', 'Side Upper']
BERTH_TYPES_2AC = ['Lower', 'Upper', 'Lower', 'Upper', 'Side Lower', 'Side Upper']
BERTH_TYPES_CHAIR = ['Window', 'Middle', 'Aisle', 'Aisle', 'Window']

COACH_PREFIXES = {
    '1A': 'H',
    '2A': 'A',
    '3A': 'B',
    'SL': 'S',
    'CC': 'C',
    '2S': 'D'
}

# 14-Day Advance Reservation Period (ARP) Constant
MAX_ADVANCE_BOOKING_DAYS = 14
TATKAL_OPEN_TIME = time(10, 0, 0)  # 10:00 AM server time
INSURANCE_PREMIUM_PER_PAX = 0.45
INSURANCE_SUM_INSURED = 1000000.0  # ₹10 Lakh Accidental Coverage


def _generate_ref(prefix):
    suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
    return f"{prefix}-{datetime.now().strftime('%y%m%d')}-{suffix}"


def validate_advance_reservation_period(journey_date, max_days=MAX_ADVANCE_BOOKING_DAYS):
    """
    Validate that the journey date is within the allowed 14-day booking window.
    Returns (is_valid: bool, error_msg: str | None).
    """
    today = date.today()
    max_date = today + timedelta(days=max_days)

    if journey_date < today:
        return False, f"Journey date ({journey_date.strftime('%d-%b-%Y')}) cannot be in the past."

    if journey_date > max_date:
        return False, (
            f"Advance Reservation Period (ARP) violation: Bookings are restricted up to {max_days} days in advance. "
            f"Allowed booking range: {today.strftime('%d-%b-%Y')} to {max_date.strftime('%d-%b-%Y')}."
        )

    return True, None


def validate_tatkal_eligibility(journey_date, quota, server_now=None):
    """
    Validate Tatkal & Premium Tatkal booking constraints:
    1. Quota is TQ or PT.
    2. Opens daily at exactly 10:00 AM local server time.
    3. Strictly allows ticket booking ONLY for the immediate next day (today + 1 day).
    Returns (is_valid: bool, error_msg: str | None).
    """
    if quota not in ('TQ', 'PT'):
        return True, None

    if server_now is None:
        server_now = datetime.now()

    today = date.today()
    tomorrow = today + timedelta(days=1)
    label = "Premium Tatkal" if quota == 'PT' else "Tatkal"

    # Date constraint: strictly immediate next day
    if journey_date != tomorrow:
        return False, (
            f"Tatkal quota restriction: {label} bookings are strictly permitted ONLY for tomorrow's travel "
            f"({tomorrow.strftime('%d-%b-%Y')}). Selected date: {journey_date.strftime('%d-%b-%Y')} is not eligible."
        )

    # Time constraint: opens at exactly 10:00 AM server time
    if server_now.time() < TATKAL_OPEN_TIME:
        return False, (
            f"Tatkal booking opens daily at exactly 10:00 AM local server time. "
            f"Current server time is {server_now.strftime('%I:%M:%S %p')}. {label} booking window is currently CLOSED."
        )

    return True, None


def validate_current_booking_eligibility(train_id, journey_date, quota):
    """Validate Current Booking (CB): strictly allowed only after reservation chart preparation."""
    if quota != 'CB':
        return True, None

    chart_log = ChartLog.query.filter_by(train_id=train_id, journey_date=journey_date).first()
    if not chart_log:
        return False, (
            f"Current Booking (CB) opens strictly AFTER final reservation chart preparation "
            f"for {journey_date.strftime('%d-%b-%Y')}. Chart has not been prepared yet."
        )
    return True, None


def archive_or_purge_old_transactions(retention_days=5, purge=True):
    """
    5-Day Transaction Retention Policy:
    Permanently purges or archives booking transaction records older than retention_days.
    Returns count of affected records.
    """
    cutoff = utcnow() - timedelta(days=retention_days)
    if purge:
        old_bookings = Booking.query.filter(Booking.booking_time < cutoff).all()
        count = len(old_bookings)
        if count > 0:
            for b in old_bookings:
                db.session.delete(b)
            db.session.commit()
        return count
    else:
        old_bookings = Booking.query.filter(
            Booking.booking_time < cutoff,
            Booking.is_archived == False
        ).all()
        count = len(old_bookings)
        if count > 0:
            now = utcnow()
            for b in old_bookings:
                b.is_archived = True
                b.archived_at = now
            db.session.commit()
        return count


def delete_old_booking_history(days=5):
    """Automatically delete history from database older than N days."""
    return archive_or_purge_old_transactions(retention_days=days, purge=True)


def generate_pnr():
    """Generate a unique 10-digit PNR string."""
    while True:
        first_digit = random.choice('2468')
        remaining = ''.join(random.choices(string.digits, k=9))
        pnr = first_digit + remaining
        if not Booking.query.filter_by(pnr=pnr).first():
            return pnr


def calculate_fare(distance_km, travel_class, quota='GN', dynamic_pt_factor=1.5):
    """
    Calculate detailed fare breakdown per passenger.
    Supports Regular (GN/LD/SS), Tatkal (TQ), Premium Tatkal (PT with dynamic surge), and Current Booking (CB).
    """
    class_multipliers = {
        '1A': 3.5,
        '2A': 2.5,
        '3A': 1.8,
        'SL': 1.0,
        'CC': 1.5,
        '2S': 0.6
    }

    multiplier = class_multipliers.get(travel_class, 1.0)
    base_fare = round(distance_km * multiplier, 2)
    if base_fare < 50:
        base_fare = 50.0

    reservation_fee = 40.0 if travel_class in ['1A', '2A', '3A'] else 20.0
    superfast_charge = 45.0 if travel_class in ['1A', '2A', '3A'] else 30.0

    subtotal = base_fare + reservation_fee + superfast_charge

    tatkal_surcharge = 0.0
    if quota == 'TQ':
        if travel_class in ['1A', '2A']:
            tatkal_surcharge = max(400.0, round(base_fare * 0.30, 2))
        elif travel_class in ['3A', 'CC']:
            tatkal_surcharge = max(300.0, round(base_fare * 0.30, 2))
        elif travel_class == 'SL':
            tatkal_surcharge = max(100.0, round(base_fare * 0.20, 2))
        else:
            tatkal_surcharge = max(15.0, round(base_fare * 0.10, 2))
    elif quota == 'PT':
        # Premium Tatkal dynamic surge pricing (up to 2x Tatkal/base surge)
        base_tq = max(400.0, round(base_fare * 0.35, 2)) if travel_class in ['1A', '2A', '3A', 'CC'] else max(150.0, round(base_fare * 0.25, 2))
        tatkal_surcharge = round(base_tq * dynamic_pt_factor, 2)

    gst = 0.0
    if travel_class in ['1A', '2A', '3A', 'CC']:
        gst = round((subtotal + tatkal_surcharge) * 0.05, 2)

    total_per_passenger = round(subtotal + tatkal_surcharge + gst, 2)

    return {
        'base_fare': base_fare,
        'reservation_fee': reservation_fee,
        'superfast_charge': superfast_charge,
        'tatkal_surcharge': tatkal_surcharge,
        'gst': gst,
        'total_per_passenger': total_per_passenger
    }


def get_class_availability(train_id, journey_date, travel_class, quota='GN'):
    """
    Compute real-time CNF, RAC, WL seat availability for a train, date, class, and quota.
    Strictly reserves 30% of total CNF seats for Tatkal/PT pool (TQ/PT).
    Current Booking (CB) exposes leftover total vacant seats only after chart preparation.
    """
    config = CoachQuotaConfig.query.filter_by(train_id=train_id, travel_class=travel_class).first()
    if not config:
        return {
            'status': 'NAV',
            'display': 'NOT AVAILABLE',
            'cnf_left': 0, 'rac_left': 0, 'wl_left': 0,
            'total_cnf': 0, 'total_rac': 0, 'total_wl': 0
        }

    # 30% seats reserved for Tatkal quota pool
    tatkal_cnf_seats = max(1, round(config.total_cnf_seats * 0.30))
    general_cnf_seats = max(0, config.total_cnf_seats - tatkal_cnf_seats)
    tatkal_wl_seats = max(1, round(config.total_wl_seats * 0.30))

    counts = db.session.query(
        Booking.quota, Passenger.current_status, db.func.count(Passenger.id)
    ).join(Booking, Passenger.booking_id == Booking.id).filter(
        Booking.train_id == train_id,
        Booking.journey_date == journey_date,
        Booking.travel_class == travel_class,
        Passenger.is_cancelled == False
    ).group_by(Booking.quota, Passenger.current_status).all()

    tatkal_cnf_count = sum(cnt for q, st, cnt in counts if q in ('TQ', 'PT') and st == 'CNF')
    general_cnf_count = sum(cnt for q, st, cnt in counts if q not in ('TQ', 'PT') and st == 'CNF')
    tatkal_wl_count = sum(cnt for q, st, cnt in counts if q == 'TQ' and st == 'WL')
    general_rac_count = sum(cnt for q, st, cnt in counts if q not in ('TQ', 'PT') and st == 'RAC')
    general_wl_count = sum(cnt for q, st, cnt in counts if q not in ('TQ', 'PT') and st == 'WL')

    if quota == 'CB':
        chart_log = ChartLog.query.filter_by(train_id=train_id, journey_date=journey_date).first()
        if not chart_log:
            return {
                'status': 'NAV',
                'display': 'CHART NOT PREPARED',
                'cnf_left': 0, 'rac_left': 0, 'wl_left': 0,
                'total_cnf': config.total_cnf_seats, 'total_rac': 0, 'total_wl': 0,
                'cnf_count': tatkal_cnf_count + general_cnf_count, 'rac_count': 0, 'wl_count': 0,
                'base_fare_per_km': config.base_fare_per_km,
                'tatkal_reserved_seats': tatkal_cnf_seats,
                'general_quota_seats': general_cnf_seats
            }
        total_occupied_cnf = tatkal_cnf_count + general_cnf_count
        cb_cnf_left = max(0, config.total_cnf_seats - total_occupied_cnf)
        return {
            'status': 'AVAILABLE' if cb_cnf_left > 0 else 'NAV',
            'display': f"CURR_AVBL - {cb_cnf_left}" if cb_cnf_left > 0 else "REGRET / NO VACANCY",
            'cnf_left': cb_cnf_left, 'rac_left': 0, 'wl_left': 0,
            'total_cnf': config.total_cnf_seats, 'total_rac': 0, 'total_wl': 0,
            'cnf_count': total_occupied_cnf, 'rac_count': 0, 'wl_count': 0,
            'base_fare_per_km': config.base_fare_per_km,
            'tatkal_reserved_seats': tatkal_cnf_seats,
            'general_quota_seats': general_cnf_seats
        }

    if quota == 'PT':
        cnf_left = max(0, tatkal_cnf_seats - tatkal_cnf_count)
        # Premium Tatkal never enters WL (CNF-only quota per IRCTC rules)
        return {
            'status': 'AVAILABLE' if cnf_left > 0 else 'NAV',
            'display': f"PREM TATKAL - {cnf_left}" if cnf_left > 0 else "PT REGRET / FULL",
            'cnf_left': cnf_left,
            'rac_left': 0,
            'wl_left': 0,
            'total_cnf': tatkal_cnf_seats,
            'total_rac': 0,
            'total_wl': 0,
            'cnf_count': tatkal_cnf_count,
            'rac_count': 0,
            'wl_count': 0,
            'base_fare_per_km': config.base_fare_per_km,
            'tatkal_reserved_seats': tatkal_cnf_seats,
            'general_quota_seats': general_cnf_seats
        }

    if quota == 'TQ':
        cnf_left = max(0, tatkal_cnf_seats - tatkal_cnf_count)
        rac_left = 0
        wl_left = max(0, tatkal_wl_seats - tatkal_wl_count)

        if cnf_left > 0:
            display = f"TATKAL - {cnf_left}"
            status_code = 'AVAILABLE'
        elif wl_left > 0:
            display = f"TQWL {tatkal_wl_count + 1}"
            status_code = 'WL'
        else:
            display = "REGRET / TATKAL FULL"
            status_code = 'NAV'

        return {
            'status': status_code,
            'display': display,
            'cnf_left': cnf_left,
            'rac_left': rac_left,
            'wl_left': wl_left,
            'total_cnf': tatkal_cnf_seats,
            'total_rac': 0,
            'total_wl': tatkal_wl_seats,
            'cnf_count': tatkal_cnf_count,
            'rac_count': 0,
            'wl_count': tatkal_wl_count,
            'base_fare_per_km': config.base_fare_per_km,
            'tatkal_reserved_seats': tatkal_cnf_seats,
            'general_quota_seats': general_cnf_seats
        }
    else:
        cnf_left = max(0, general_cnf_seats - general_cnf_count)
        rac_left = max(0, config.total_rac_seats - general_rac_count)
        wl_left = max(0, config.total_wl_seats - general_wl_count)

        if cnf_left > 0:
            display = f"AVAILABLE - {cnf_left}"
            status_code = 'AVAILABLE'
        elif rac_left > 0:
            rac_number = general_rac_count + 1
            display = f"RAC {rac_number}"
            status_code = 'RAC'
        elif wl_left > 0:
            wl_number = general_wl_count + 1
            display = f"WL {wl_number}"
            status_code = 'WL'
        else:
            display = "REGRET / NOT AVAILABLE"
            status_code = 'NAV'

        return {
            'status': status_code,
            'display': display,
            'cnf_left': cnf_left,
            'rac_left': rac_left,
            'wl_left': wl_left,
            'total_cnf': general_cnf_seats,
            'total_rac': config.total_rac_seats,
            'total_wl': config.total_wl_seats,
            'cnf_count': general_cnf_count,
            'rac_count': general_rac_count,
            'wl_count': general_wl_count,
            'base_fare_per_km': config.base_fare_per_km,
            'tatkal_reserved_seats': tatkal_cnf_seats,
            'general_quota_seats': general_cnf_seats
        }


def resolve_station(query_str):
    """
    Intelligently resolve a Station object from code, full name, city, or formatted 'Name (CODE)' string.
    Supports case-insensitive matching and partial searches.
    """
    if not query_str:
        return None
    query_str = str(query_str).strip()
    if not query_str:
        return None

    # 1. Match code inside parentheses e.g. "Salem (SA)" or "New Delhi (NDLS)"
    match = re.search(r'\(([A-Za-z0-9]+)\)', query_str)
    if match:
        st = Station.query.filter_by(code=match.group(1).upper()).first()
        if st:
            return st

    # 2. Direct code match (e.g. "NDLS", "MAS", "SA")
    st = Station.query.filter_by(code=query_str.upper()).first()
    if st:
        return st

    # 3. Exact name match (case-insensitive)
    st = Station.query.filter(Station.name.ilike(query_str)).first()
    if st:
        return st

    # 4. Prefix or substring name/city match
    st = Station.query.filter(
        (Station.name.ilike(f"{query_str}%")) |
        (Station.city.ilike(f"{query_str}%")) |
        (Station.name.ilike(f"%{query_str}%"))
    ).first()
    return st


def search_trains(from_station_code, to_station_code, journey_date, quota='GN'):
    """
    Find trains running between source and destination stations on given date.
    Supports intermediate-to-intermediate station searches, operating days validation,
    and all IRCTC quotas (GN, TQ, PT, CB, LD, SS).
    """
    from_st = resolve_station(from_station_code)
    to_st = resolve_station(to_station_code)

    if not from_st or not to_st or from_st.id == to_st.id:
        return [], from_st, to_st

    results = []
    # Pre-filter matching train_ids directly in SQL via RouteStation self-join
    rs_from = db.aliased(RouteStation)
    rs_to = db.aliased(RouteStation)
    matching_ids = [
        row[0] for row in db.session.query(rs_from.train_id)
        .join(rs_to, rs_from.train_id == rs_to.train_id)
        .filter(
            rs_from.station_id == from_st.id,
            rs_to.station_id == to_st.id,
            rs_from.stop_number < rs_to.stop_number
        ).distinct().all()
    ]
    if not matching_ids:
        return [], from_st, to_st

    trains = Train.query.filter(Train.is_active == True, Train.id.in_(matching_ids)).options(
        db.joinedload(Train.routes).joinedload(RouteStation.station),
        db.joinedload(Train.configs),
        db.joinedload(Train.source_station),
        db.joinedload(Train.destination_station)
    ).all()

    day_name_short = journey_date.strftime('%a')
    day_name_long = journey_date.strftime('%A')

    for train in trains:
        op_days = train.operating_days or 'Daily'
        operates = (
            'Daily' in op_days or
            day_name_short in op_days or
            day_name_long in op_days
        )
        if not operates:
            continue

        src_route = None
        dst_route = None
        sorted_routes = sorted(train.routes, key=lambda r: r.stop_number)

        for r in sorted_routes:
            if r.station_id == from_st.id:
                src_route = r
            elif r.station_id == to_st.id:
                dst_route = r

        if src_route and dst_route and src_route.stop_number < dst_route.stop_number:
            distance = max(1.0, round(dst_route.distance_km - src_route.distance_km, 1))
            intermediate_halts = max(0, dst_route.stop_number - src_route.stop_number - 1)

            duration_str = "--"
            if src_route.departure_time != '--:--' and dst_route.arrival_time != '--:--':
                try:
                    dep_parts = [int(x) for x in src_route.departure_time.split(':')]
                    arr_parts = [int(x) for x in dst_route.arrival_time.split(':')]
                    dep_mins = (src_route.day_number - 1) * 1440 + dep_parts[0] * 60 + dep_parts[1]
                    arr_mins = (dst_route.day_number - 1) * 1440 + arr_parts[0] * 60 + arr_parts[1]
                    diff_mins = arr_mins - dep_mins
                    if diff_mins < 0:
                        diff_mins += 1440
                    h = diff_mins // 60
                    m = diff_mins % 60
                    duration_str = f"{h}h {m:02d}m"
                except Exception:
                    duration_str = "--"

            is_intermediate_boarding = (src_route.stop_number > 1)
            is_intermediate_deboarding = (dst_route.stop_number < len(sorted_routes))
            is_intermediate = is_intermediate_boarding or is_intermediate_deboarding

            halt_stations = [
                r.station.name for r in sorted_routes
                if src_route.stop_number < r.stop_number < dst_route.stop_number
            ]

            availabilities = {}
            for cfg in train.configs:
                avail = get_class_availability(train.id, journey_date, cfg.travel_class, quota=quota)
                dynamic_pt = 1.5
                if quota == 'PT' and avail['total_cnf'] > 0:
                    fill_ratio = avail['cnf_count'] / max(1, avail['total_cnf'])
                    dynamic_pt = round(1.5 + fill_ratio * 0.5, 2)
                fare_info = calculate_fare(distance, cfg.travel_class, quota=quota, dynamic_pt_factor=dynamic_pt)
                availabilities[cfg.travel_class] = {
                    'availability': avail,
                    'fare': fare_info['total_per_passenger']
                }

            results.append({
                'train': train,
                'src_route': src_route,
                'dst_route': dst_route,
                'distance_km': distance,
                'intermediate_halts': intermediate_halts,
                'halt_stations': halt_stations,
                'duration_str': duration_str,
                'is_intermediate': is_intermediate,
                'is_intermediate_boarding': is_intermediate_boarding,
                'is_intermediate_deboarding': is_intermediate_deboarding,
                'origin_station': train.source_station,
                'final_destination': train.destination_station,
                'all_stops': sorted_routes,
                'classes': availabilities
            })

    results.sort(key=lambda item: item['src_route'].departure_time if item['src_route'].departure_time != '--:--' else '99:99')
    return results, from_st, to_st


def assign_berth_type(travel_class, seat_no):
    """Determine berth/seat type based on seat number and travel class."""
    if travel_class in ['3A', 'SL']:
        mod = (seat_no - 1) % 8
        return BERTH_TYPES_SLEEPER_3AC[mod]
    elif travel_class == '2A':
        mod = (seat_no - 1) % 6
        return BERTH_TYPES_2AC[mod]
    elif travel_class in ['CC', '2S']:
        mod = (seat_no - 1) % 5
        return BERTH_TYPES_CHAIR[mod]
    elif travel_class == '1A':
        return 'Cabin' if seat_no % 2 == 1 else 'Coupe'
    return 'Lower'


def get_occupied_seat_numbers(train_id, journey_date, travel_class):
    """Return set of seat numbers currently occupied by active CNF passengers for this train run."""
    occupied = db.session.query(Passenger.seat_no).join(Booking).filter(
        Booking.train_id == train_id,
        Booking.journey_date == journey_date,
        Booking.travel_class == travel_class,
        Passenger.current_status == 'CNF',
        Passenger.is_cancelled == False,
        Passenger.seat_no.isnot(None)
    ).all()
    return {s[0] for s in occupied}


def get_chart_vacancies(train_id, journey_date, from_station_code=None, to_station_code=None):
    """
    Fetch live vacant berths per class and coach from DB for Chart Vacancy & Seat Selection.
    Returns coach-grouped vacant seats (coach_no, seat_no, berth_type, is_lower_priority).
    """
    train = db.session.get(Train, train_id)
    if not train:
        return None

    chart_log = ChartLog.query.filter_by(train_id=train_id, journey_date=journey_date).first()
    sorted_routes = sorted(train.routes, key=lambda r: r.stop_number)
    from_st = resolve_station(from_station_code) if from_station_code else train.source_station
    to_st = resolve_station(to_station_code) if to_station_code else train.destination_station

    class_vacancies = []
    total_vacant = 0

    for cfg in train.configs:
        t_class = cfg.travel_class
        prefix = COACH_PREFIXES.get(t_class, 'B')
        occupied = get_occupied_seat_numbers(train_id, journey_date, t_class)
        vacant_seats = []
        for s in range(1, cfg.total_cnf_seats + 1):
            if s not in occupied:
                coach_num = ((s - 1) // 72) + 1
                b_type = assign_berth_type(t_class, s)
                vacant_seats.append({
                    'seat_no': s,
                    'coach_no': f"{prefix}{coach_num}",
                    'berth_type': b_type,
                    'is_lower': 'lower' in b_type.lower() or b_type == 'Window'
                })
        total_vacant += len(vacant_seats)
        class_vacancies.append({
            'travel_class': t_class,
            'total_capacity': cfg.total_cnf_seats,
            'occupied_count': len(occupied),
            'vacant_count': len(vacant_seats),
            'vacant_seats': vacant_seats
        })

    return {
        'train': train,
        'journey_date': journey_date,
        'chart_prepared': chart_log is not None,
        'chart_log': chart_log,
        'from_st': from_st or train.source_station,
        'to_st': to_st or train.destination_station,
        'all_stops': sorted_routes,
        'classes': class_vacancies,
        'total_vacant': total_vacant
    }


def find_alternate_trains_for_route(from_station_id, to_station_id, journey_date, exclude_train_id=None):
    """Query DB for active alternate trains covering from_station_id -> to_station_id on journey_date."""
    from_st = db.session.get(Station, from_station_id)
    to_st = db.session.get(Station, to_station_id)
    if not from_st or not to_st:
        return []

    results, _, _ = search_trains(from_st.code, to_st.code, journey_date, quota='GN')
    alternates = []
    for r in results:
        if exclude_train_id and r['train'].id == exclude_train_id:
            continue
        alternates.append(r)
    return alternates


def find_available_seat_number(travel_class, occupied_seats, min_seat, max_seat, preference, passenger_age, exact_seat_no=None):
    """
    Find an unoccupied seat number between min_seat and max_seat without collision.
    Respects exact_seat_no if explicitly chosen in Seat Selector / Chart Vacancy and still vacant.
    Senior citizens (age >= 60) prioritize Lower berth.
    """
    if exact_seat_no is not None and exact_seat_no not in occupied_seats and 1 <= exact_seat_no <= 500:
        return exact_seat_no, assign_berth_type(travel_class, exact_seat_no)

    target_pref = preference
    if passenger_age >= 60 and preference in ['No Preference', 'Lower']:
        target_pref = 'Lower'

    free_seats = [s for s in range(min_seat, max_seat + 1) if s not in occupied_seats]
    if not free_seats:
        free_seats = [s for s in range(1, 500) if s not in occupied_seats]
        if not free_seats:
            return 1, assign_berth_type(travel_class, 1)

    if target_pref and target_pref != 'No Preference':
        for s in free_seats:
            b_type = assign_berth_type(travel_class, s)
            if b_type.lower() == target_pref.lower():
                return s, b_type

    chosen = free_seats[0]
    return chosen, assign_berth_type(travel_class, chosen)


def find_preferred_seat_number(travel_class, current_cnf_count, preference, passenger_age):
    """Backward-compatible wrapper for legacy callers."""
    total_capacity = 72
    target_pref = preference
    if passenger_age >= 60 and preference in ['No Preference', 'Lower']:
        target_pref = 'Lower'

    start_seat = current_cnf_count + 1
    for check_seat in range(start_seat, min(start_seat + 16, total_capacity + 1)):
        b_type = assign_berth_type(travel_class, check_seat)
        if target_pref != 'No Preference' and b_type.lower() == target_pref.lower():
            return check_seat, b_type

    fallback_seat = start_seat
    return fallback_seat, assign_berth_type(travel_class, fallback_seat)


def book_ticket(
    user_id,
    train_id,
    from_station_id,
    to_station_id,
    journey_date,
    travel_class,
    quota,
    passengers_data,
    server_now=None,
    booking_channel='WEB',
    payment_method='UPI',
    vikalp_opted=False,
    vikalp_train_ids=None,
    travel_insurance_opted=False,
    nominee_name=None,
    loyalty_points_to_redeem=0
):
    """
    Process ticket booking across all IRCTC channels & quotas (GN, TQ, PT, CB, LD, SS).
    Supports e-Wallet / UPI AutoPay zero-fee checkout, Travel Insurance (up to ₹10 Lakh),
    Vikalp alternate train opt-in, Loyalty point earning & redemption, and exact vacant seat selection.
    """
    # 1. Validate Advance Reservation Period (14 Days)
    is_arp_valid, arp_err = validate_advance_reservation_period(journey_date)
    if not is_arp_valid:
        return False, arp_err

    # 2. Validate Tatkal / Premium Tatkal Rules
    is_tatkal_valid, tatkal_err = validate_tatkal_eligibility(journey_date, quota, server_now=server_now)
    if not is_tatkal_valid:
        return False, tatkal_err

    # 3. Validate Current Booking Rules (after chart preparation)
    is_cb_valid, cb_err = validate_current_booking_eligibility(train_id, journey_date, quota)
    if not is_cb_valid:
        return False, cb_err

    train = db.session.get(Train, train_id)
    from_st = db.session.get(Station, from_station_id)
    to_st = db.session.get(Station, to_station_id)

    if not train or not from_st or not to_st:
        return False, "Invalid train or station selected."

    src_r = RouteStation.query.filter_by(train_id=train_id, station_id=from_station_id).first()
    dst_r = RouteStation.query.filter_by(train_id=train_id, station_id=to_station_id).first()
    if not src_r or not dst_r or src_r.stop_number >= dst_r.stop_number:
        return False, "Invalid station sequence for selected train."

    distance = max(1.0, round(dst_r.distance_km - src_r.distance_km, 1))
    avail = get_class_availability(train_id, journey_date, travel_class, quota=quota)

    total_passengers = len(passengers_data)
    available_total_capacity = avail['cnf_left'] + avail['rac_left'] + avail['wl_left']
    if total_passengers > available_total_capacity:
        quota_labels = {'TQ': 'Tatkal', 'PT': 'Premium Tatkal', 'CB': 'Current Booking'}
        q_lbl = quota_labels.get(quota, 'General')
        return False, f"Not enough seats available in {q_lbl} quota. Max available: {available_total_capacity}"

    dynamic_pt = 1.5
    if quota == 'PT' and avail['total_cnf'] > 0:
        dynamic_pt = round(1.5 + (avail['cnf_count'] / max(1, avail['total_cnf'])) * 0.5, 2)

    fare_info = calculate_fare(distance, travel_class, quota, dynamic_pt_factor=dynamic_pt)
    base_ticket_total = round(fare_info['total_per_passenger'] * total_passengers, 2)

    # Zero-gateway-fee on e-Wallet and UPI AutoPay; standard nominal PG fee on Card
    gateway_fee = 17.70 if payment_method == 'CARD' else 0.0
    insurance_premium = round(INSURANCE_PREMIUM_PER_PAX * total_passengers, 2) if travel_insurance_opted else 0.0

    # Loyalty points redemption (₹1 value per point)
    redeemed_points = 0
    loyalty_acc = UserLoyaltyAccount.query.filter_by(user_id=user_id).first()
    if loyalty_points_to_redeem and int(loyalty_points_to_redeem) > 0:
        if not loyalty_acc or loyalty_acc.points_balance <= 0:
            return False, "No IRCTC Loyalty Reward Points available to redeem."
        req_pts = int(loyalty_points_to_redeem)
        max_redeemable = min(req_pts, loyalty_acc.points_balance, int(base_ticket_total))
        redeemed_points = max(0, max_redeemable)

    final_total_fare = round(max(0.0, base_ticket_total + insurance_premium + gateway_fee - redeemed_points), 2)

    # Validate & verify e-Wallet or UPI AutoPay mandate BEFORE inserting booking
    wallet = None
    if payment_method == 'EWALLET':
        wallet = Wallet.query.filter_by(user_id=user_id).first()
        if not wallet:
            return False, "IRCTC e-Wallet is not activated. Activate and top-up your e-Wallet first."
        if wallet.balance < final_total_fare:
            return False, f"Insufficient IRCTC e-Wallet balance (Available: ₹{wallet.balance:.2f}, Required: ₹{final_total_fare:.2f})."
    elif payment_method == 'UPI_AUTOPAY':
        mandate = AutopayMandate.query.filter_by(user_id=user_id, is_active=True).first()
        if not mandate:
            return False, "No active UPI AutoPay mandate found. Configure AutoPay in your e-Wallet console first."
        if final_total_fare > mandate.max_limit:
            return False, f"Amount ₹{final_total_fare:.2f} exceeds your active UPI AutoPay mandate limit (₹{mandate.max_limit:.2f})."

    pnr = generate_pnr()
    chart_prepared_flag = (quota == 'CB')

    booking = Booking(
        pnr=pnr,
        user_id=user_id,
        train_id=train_id,
        from_station_id=from_station_id,
        to_station_id=to_station_id,
        journey_date=journey_date,
        travel_class=travel_class,
        quota=quota,
        total_fare=final_total_fare,
        status='BOOKED',
        chart_prepared=chart_prepared_flag,
        booking_channel=booking_channel,
        payment_method=payment_method,
        gateway_fee=gateway_fee,
        vikalp_opted=bool(vikalp_opted),
        travel_insurance_opted=bool(travel_insurance_opted),
        insurance_premium=insurance_premium,
        loyalty_points_used=redeemed_points
    )
    db.session.add(booking)
    db.session.flush()

    coach_prefix = COACH_PREFIXES.get(travel_class, 'B')
    occupied_seats = get_occupied_seat_numbers(train_id, journey_date, travel_class)
    cfg = CoachQuotaConfig.query.filter_by(train_id=train_id, travel_class=travel_class).first()
    tatkal_cnf_seats = max(1, round(cfg.total_cnf_seats * 0.30)) if cfg else 10
    general_cnf_seats = max(0, cfg.total_cnf_seats - tatkal_cnf_seats) if cfg else 20

    has_wl_pax = False
    for p_data in passengers_data:
        current_avail = get_class_availability(train_id, journey_date, travel_class, quota=quota)

        status = ''
        coach_no = None
        seat_no = None
        berth_type = None
        rac_wl_num = None

        p_age = int(p_data.get('age', 30))
        p_pref = p_data.get('berth_preference', 'No Preference')
        exact_seat = p_data.get('preferred_seat_no')
        if exact_seat is not None and str(exact_seat).isdigit():
            exact_seat = int(exact_seat)
        else:
            exact_seat = None

        if current_avail['cnf_left'] > 0:
            status = 'CNF'
            if quota in ('TQ', 'PT'):
                min_s = general_cnf_seats + 1
                max_s = cfg.total_cnf_seats if cfg else 30
            elif quota == 'CB':
                min_s = 1
                max_s = cfg.total_cnf_seats if cfg else 30
            else:
                min_s = 1
                max_s = general_cnf_seats

            seat_no, berth_type = find_available_seat_number(
                travel_class, occupied_seats, min_s, max_s, p_pref, p_age, exact_seat_no=exact_seat
            )
            occupied_seats.add(seat_no)
            coach_num = ((seat_no - 1) // 72) + 1
            coach_no = f"{coach_prefix}{coach_num}"
        elif current_avail['rac_left'] > 0:
            status = 'RAC'
            rac_wl_num = current_avail['rac_count'] + 1
            coach_no = 'RAC'
            seat_no = (rac_wl_num + 1) // 2
            berth_type = 'Side Lower (Shared)'
        else:
            status = 'WL'
            has_wl_pax = True
            rac_wl_num = current_avail['wl_count'] + 1
            coach_no = 'TQWL' if quota == 'TQ' else 'WL'
            seat_no = None
            berth_type = 'No Berth Allocated'

        b_status_str = f"TQWL / {rac_wl_num}" if (quota == 'TQ' and status == 'WL') else (f"{status} / {rac_wl_num}" if rac_wl_num else "CNF")
        passenger = Passenger(
            booking_id=booking.id,
            name=p_data['name'],
            age=p_age,
            gender=p_data['gender'],
            berth_preference=p_pref,
            booking_status=b_status_str,
            current_status=status,
            coach_no=coach_no,
            seat_no=seat_no,
            berth_type=berth_type,
            rac_wl_number=rac_wl_num,
            is_cancelled=False
        )
        db.session.add(passenger)
        db.session.flush()

    # Process Wallet Debit
    if payment_method == 'EWALLET' and wallet:
        wallet.balance = round(wallet.balance - final_total_fare, 2)
        db.session.add(WalletTransaction(
            wallet_id=wallet.id,
            tx_ref=_generate_ref('EWL'),
            tx_type='DEBIT',
            amount=final_total_fare,
            description=f"Zero-fee e-Wallet rail ticket payment (Train {train.train_number})",
            reference_pnr=pnr
        ))

    # Process Travel Insurance Policy
    if travel_insurance_opted:
        db.session.add(InsurancePolicy(
            policy_number=_generate_ref('INS'),
            booking_id=booking.id,
            user_id=user_id,
            provider_name='SBI General & Liberty Travel Protect',
            sum_insured=INSURANCE_SUM_INSURED,
            premium_amount=insurance_premium,
            insured_passengers_count=total_passengers,
            nominee_name=nominee_name or 'Legal Heir',
            status='ACTIVE'
        ))

    # Process Vikalp Alternate Train Selections
    if vikalp_opted:
        selected_ids = []
        if vikalp_train_ids:
            selected_ids = [int(tid) for tid in vikalp_train_ids if str(tid).isdigit()]
        if not selected_ids:
            # Automatically shortlist up to 3 eligible same-route alternate trains from DB
            alternates = find_alternate_trains_for_route(from_station_id, to_station_id, journey_date, exclude_train_id=train_id)
            selected_ids = [a['train'].id for a in alternates[:3]]

        for alt_tid in selected_ids:
            db.session.add(VikalpSelection(
                booking_id=booking.id,
                alternate_train_id=alt_tid,
                alternate_journey_date=journey_date,
                status='OPTED'
            ))

    # Process Loyalty Points Redemption & Automatic Accrual
    if loyalty_acc and redeemed_points > 0:
        loyalty_acc.points_balance -= redeemed_points
        db.session.add(LoyaltyTransaction(
            account_id=loyalty_acc.id,
            tx_ref=_generate_ref('LYR'),
            tx_type='REDEEM_TICKET',
            points=-redeemed_points,
            description=f"Redeemed {redeemed_points} pts for Train Ticket PNR {pnr}"
        ))

    if loyalty_acc and final_total_fare >= 100.0:
        card = loyalty_acc.card_product
        rate = (card.reward_rate_pct / 100.0) if card else 0.02
        # Higher earn on AC classes (up to 10%)
        if travel_class not in ['1A', '2A', '3A', 'CC']:
            rate = min(rate, 0.04)
        earned_pts = max(1, int(final_total_fare * rate))
        loyalty_acc.points_balance += earned_pts
        booking.loyalty_points_earned = earned_pts
        db.session.add(LoyaltyTransaction(
            account_id=loyalty_acc.id,
            tx_ref=_generate_ref('LYE'),
            tx_type='EARN',
            points=earned_pts,
            description=f"Earned {earned_pts} reward pts on PNR {pnr} ({travel_class})"
        ))

    db.session.commit()
    return True, booking
