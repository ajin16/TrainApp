from datetime import date, datetime
from models import Booking, CoachQuotaConfig, Passenger, Wallet, WalletTransaction, db, utcnow_naive
from services.booking_service import (
    get_coach_and_berth,
    get_quota_pool_bounds,
)


def calculate_cancellation_refund(
    travel_class: str, current_status: str, fare_share: float
) -> tuple[float, float]:
    """Compute IRCTC per-passenger cancellation charge and net refund."""
    cls = (travel_class or "SL").upper()
    status = (current_status or "CNF").upper()

    if status in ("RAC", "WL") or cls == "2S":
        fee = 60.0
    elif cls == "1A":
        fee = 240.0
    elif cls in ("2A", "3A", "CC"):
        fee = 180.0
    elif cls == "SL":
        fee = 120.0
    else:
        fee = 60.0

    refund = max(0.0, round(float(fare_share) - fee, 2))
    return fee, refund


def promote_rac_and_wl(
    train_id: int,
    journey_date: date,
    travel_class: str,
    vacated_seats: list[int] | None = None,
) -> dict:
    """
    Cascade promotions after seat cancellations:
    1. RAC -> CNF into vacated / free General pool seats
    2. General WL -> RAC up to total_rac_seats
    3. Tatkal WL -> CNF into vacated Tatkal pool seats (if any)
    4. Re-index remaining RAC & WL queue numbers sequentially
    """
    cls = (travel_class or "SL").upper()
    cfg = CoachQuotaConfig.query.filter_by(
        train_id=train_id, travel_class=cls
    ).first()
    if not cfg:
        return {"promoted_rac_to_cnf": 0, "promoted_wl_to_rac": 0, "promoted_tqwl_to_cnf": 0}

    bounds = get_quota_pool_bounds(cfg, "GN")
    general_cnf_cap = bounds["general_cnf"]
    total_cnf_cap = bounds["total_cnf"]
    total_rac_cap = bounds["total_rac"]

    active_rows = (
        db.session.query(Passenger, Booking)
        .join(Booking, Passenger.booking_id == Booking.id)
        .filter(
            Booking.train_id == train_id,
            Booking.journey_date == journey_date,
            Booking.travel_class == cls,
            Passenger.is_cancelled.is_(False),
        )
        .order_by(Passenger.id.asc())
        .all()
    )

    occupied_seats = {
        p.seat_no
        for p, _ in active_rows
        if p.current_status == "CNF" and p.seat_no is not None
    }

    preferred_vacated_gn = [
        s
        for s in (vacated_seats or [])
        if 1 <= s <= general_cnf_cap and s not in occupied_seats
    ]
    all_free_gn = [
        s
        for s in range(1, general_cnf_cap + 1)
        if s not in occupied_seats and s not in preferred_vacated_gn
    ]
    gn_free_queue = preferred_vacated_gn + all_free_gn

    rac_queue = [p for p, _ in active_rows if p.current_status == "RAC"]
    gn_wl_queue = [
        p
        for p, b in active_rows
        if p.current_status == "WL" and (b.quota or "GN").upper() in ("GN", "LD", "SS")
    ]
    tq_wl_queue = [
        p
        for p, b in active_rows
        if p.current_status == "WL" and (b.quota or "GN").upper() in ("TQ", "PT")
    ]

    promoted_rac_to_cnf = 0
    promoted_wl_to_rac = 0
    promoted_tqwl_to_cnf = 0

    active_gn_cnf_count = sum(
        1
        for p, _ in active_rows
        if p.current_status == "CNF"
        and p.seat_no is not None
        and p.seat_no <= general_cnf_cap
    )

    # 1. Promote RAC -> CNF
    while active_gn_cnf_count < general_cnf_cap and rac_queue and gn_free_queue:
        pax = rac_queue.pop(0)
        seat_no = gn_free_queue.pop(0)
        occupied_seats.add(seat_no)
        coach_no, berth_type = get_coach_and_berth(cls, seat_no)
        pax.current_status = "CNF"
        pax.coach_no = coach_no
        pax.seat_no = seat_no
        pax.berth_type = berth_type
        pax.rac_wl_number = None
        active_gn_cnf_count += 1
        promoted_rac_to_cnf += 1

    # 2. Promote General WL -> RAC
    active_rac_count = len(rac_queue)
    while active_rac_count < total_rac_cap and gn_wl_queue:
        pax = gn_wl_queue.pop(0)
        pax.current_status = "RAC"
        pax.coach_no = "RAC"
        pax.seat_no = None
        pax.berth_type = "Side Lower (Shared)"
        rac_queue.append(pax)
        active_rac_count += 1
        promoted_wl_to_rac += 1

    # 3. Promote Tatkal WL -> CNF if Tatkal seats vacated
    tq_min = general_cnf_cap + 1 if general_cnf_cap < total_cnf_cap else 1
    tq_free_queue = [
        s for s in range(tq_min, total_cnf_cap + 1) if s not in occupied_seats
    ]
    while tq_wl_queue and tq_free_queue:
        pax = tq_wl_queue.pop(0)
        seat_no = tq_free_queue.pop(0)
        occupied_seats.add(seat_no)
        coach_no, berth_type = get_coach_and_berth(cls, seat_no)
        pax.current_status = "CNF"
        pax.coach_no = coach_no
        pax.seat_no = seat_no
        pax.berth_type = berth_type
        pax.rac_wl_number = None
        promoted_tqwl_to_cnf += 1

    # 4. Re-index remaining RAC and WL positions sequentially
    for idx, pax in enumerate(rac_queue, start=1):
        pax.rac_wl_number = idx

    for idx, pax in enumerate(gn_wl_queue, start=1):
        pax.rac_wl_number = idx

    for idx, pax in enumerate(tq_wl_queue, start=1):
        pax.rac_wl_number = idx

    return {
        "promoted_rac_to_cnf": promoted_rac_to_cnf,
        "promoted_wl_to_rac": promoted_wl_to_rac,
        "promoted_tqwl_to_cnf": promoted_tqwl_to_cnf,
    }


def cancel_passengers(
    booking_id: int,
    passenger_ids: list[int],
    now: datetime | None = None,
) -> dict:
    """Cancel selected passengers on a booking, refund e-Wallet if applicable, and promote queues."""
    booking = db.session.get(Booking, booking_id)
    if not booking:
        raise ValueError("Booking not found.")
    if booking.chart_prepared:
        raise ValueError(
            "Cancellation is blocked because the reservation chart has already been prepared."
        )

    selected_set = {int(pid) for pid in passenger_ids}
    if not selected_set:
        raise ValueError("Please select at least one passenger to cancel.")

    all_pax = list(booking.passengers)
    total_pax = max(1, len(all_pax))
    fare_base = max(
        0.0,
        float(booking.total_fare)
        - float(booking.gateway_fee or 0.0)
        - float(booking.insurance_premium or 0.0),
    )
    fare_share = fare_base / total_pax

    cancel_ts = now or utcnow_naive()
    vacated_seats = []
    cancelled_count = 0
    total_refund = 0.0
    total_fee = 0.0

    for pax in all_pax:
        if pax.id in selected_set and not pax.is_cancelled:
            fee, refund = calculate_cancellation_refund(
                booking.travel_class, pax.current_status, fare_share
            )
            if pax.seat_no is not None:
                vacated_seats.append(pax.seat_no)
            pax.is_cancelled = True
            pax.current_status = "CANCELLED"
            pax.coach_no = None
            pax.seat_no = None
            pax.berth_type = "Cancelled"
            pax.rac_wl_number = None
            pax.refund_amount = refund
            pax.cancelled_at = cancel_ts
            cancelled_count += 1
            total_refund = round(total_refund + refund, 2)
            total_fee = round(total_fee + fee, 2)

    if cancelled_count == 0:
        raise ValueError("No eligible active passengers selected for cancellation.")

    remaining_active = [p for p in all_pax if not p.is_cancelled]
    if not remaining_active:
        booking.status = "CANCELLED"
        if booking.insurance_policy:
            booking.insurance_policy.status = "CANCELLED"
    else:
        booking.status = "PARTIALLY_CANCELLED"

    wallet_credited = False
    if booking.payment_method == "EWALLET" and total_refund > 0:
        wallet = Wallet.query.filter_by(user_id=booking.user_id).first()
        if wallet:
            wallet.balance = round(wallet.balance + total_refund, 2)
            tx_ref = f"EW-RF-{booking.pnr}-{cancelled_count}-{int(cancel_ts.timestamp()) % 10000}"
            db.session.add(
                WalletTransaction(
                    wallet_id=wallet.id,
                    tx_ref=tx_ref,
                    tx_type="REFUND",
                    amount=total_refund,
                    description=f"Instant cancellation refund for PNR {booking.pnr}",
                    reference_pnr=booking.pnr,
                )
            )
            wallet_credited = True

    promotions = promote_rac_and_wl(
        booking.train_id,
        booking.journey_date,
        booking.travel_class,
        vacated_seats=vacated_seats,
    )

    db.session.commit()
    return {
        "cancelled_count": cancelled_count,
        "total_fee": total_fee,
        "total_refund": total_refund,
        "wallet_credited": wallet_credited,
        "booking_status": booking.status,
        **promotions,
    }
