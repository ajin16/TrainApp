from models import Booking, RouteStation
from services.booking_service import (
    CLASS_LABELS,
    QUOTA_LABELS,
    assign_berth_type,
    compute_journey_duration,
)


def get_coach_bay_matrix(
    travel_class: str, seat_no: int | None, coach_no: str | None = None
) -> dict | None:
    """Build visual coach bay layout showing passenger's berth within its bay."""
    if not seat_no:
        return None

    cls = (travel_class or "SL").upper()
    if cls in ("3A", "SL"):
        bay_size = 8
    elif cls == "2A":
        bay_size = 6
    elif cls in ("CC", "2S"):
        bay_size = 5
    elif cls == "1A":
        bay_size = 4
    else:
        bay_size = 8

    bay_index = (int(seat_no) - 1) // bay_size
    start_seat = bay_index * bay_size + 1
    end_seat = start_seat + bay_size - 1

    slots = []
    for s in range(start_seat, end_seat + 1):
        slots.append(
            {
                "seat_no": s,
                "berth_type": assign_berth_type(cls, s),
                "is_passenger": s == int(seat_no),
            }
        )

    return {
        "coach_no": coach_no or "",
        "travel_class": cls,
        "bay_number": bay_index + 1,
        "bay_size": bay_size,
        "seats": slots,
    }


def format_status_badge(status: str) -> str:
    """Return Bootstrap badge class for passenger/booking status."""
    s = (status or "").upper()
    if s == "CNF" or s == "BOOKED" or s == "ACTIVE":
        return "success"
    if s == "RAC" or s == "PARTIALLY_CANCELLED":
        return "warning"
    if s == "VIKALP_SHIFTED":
        return "info"
    return "danger"


def get_ticket_summary(booking: Booking) -> dict:
    """Compile complete ERS Electronic Reservation Slip metadata for a Booking."""
    src_stop = RouteStation.query.filter_by(
        train_id=booking.train_id, station_id=booking.from_station_id
    ).first()
    dst_stop = RouteStation.query.filter_by(
        train_id=booking.train_id, station_id=booking.to_station_id
    ).first()

    dep_time = (
        src_stop.departure_time
        if src_stop and src_stop.departure_time and "--" not in src_stop.departure_time
        else (src_stop.arrival_time if src_stop else "--:--")
    )
    arr_time = (
        dst_stop.arrival_time
        if dst_stop and dst_stop.arrival_time and "--" not in dst_stop.arrival_time
        else (dst_stop.departure_time if dst_stop else "--:--")
    )
    dep_day = src_stop.day_number if src_stop else 1
    arr_day = dst_stop.day_number if dst_stop else 1

    distance_km = (
        max(1.0, round(dst_stop.distance_km - src_stop.distance_km, 1))
        if src_stop and dst_stop
        else 0.0
    )
    _, duration_str = compute_journey_duration(dep_time, dep_day, arr_time, arr_day)

    pax_rows = []
    for idx, p in enumerate(booking.passengers, start=1):
        bay_matrix = (
            get_coach_bay_matrix(booking.travel_class, p.seat_no, p.coach_no)
            if p.current_status == "CNF" and not p.is_cancelled
            else None
        )
        pax_rows.append(
            {
                "index": idx,
                "passenger": p,
                "badge_class": format_status_badge(p.current_status),
                "bay_matrix": bay_matrix,
            }
        )

    has_wl = any(
        not p.is_cancelled and p.current_status == "WL" for p in booking.passengers
    )

    return {
        "booking": booking,
        "train": booking.train,
        "from_station": booking.from_station,
        "to_station": booking.to_station,
        "departure_time": dep_time,
        "arrival_time": arr_time,
        "departure_day": dep_day,
        "arrival_day": arr_day,
        "distance_km": distance_km,
        "duration_str": duration_str,
        "class_label": CLASS_LABELS.get(booking.travel_class, booking.travel_class),
        "quota_label": QUOTA_LABELS.get(booking.quota or "GN", booking.quota or "GN"),
        "passengers": pax_rows,
        "has_wl": has_wl,
        "status_badge": format_status_badge(booking.status),
    }
