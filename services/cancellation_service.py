from models import db, Booking, Passenger, CoachQuotaConfig, Wallet, WalletTransaction, InsurancePolicy, utcnow
from services.booking_service import COACH_PREFIXES, assign_berth_type, find_available_seat_number, _generate_ref


def calculate_cancellation_refund(travel_class, status, original_passenger_fare):
    """
    Calculate cancellation charges and net refund amount according to IRCTC rules.
    - Confirmed AC Class (1A, 2A, 3A, CC): flat ₹240 / ₹180 fee.
    - Confirmed Sleeper (SL) / 2S: flat ₹120 / ₹60 fee.
    - RAC / Waiting List: flat clerkage fee ₹60.
    """
    if status == 'CNF':
        if travel_class == '1A':
            fee = 240.0
        elif travel_class in ['2A', '3A', 'CC']:
            fee = 180.0
        elif travel_class == 'SL':
            fee = 120.0
        else:
            fee = 60.0
    else:  # RAC or WL
        fee = 60.0

    refund = max(0.0, original_passenger_fare - fee)
    return round(fee, 2), round(refund, 2)


def promote_rac_and_wl(train_id, journey_date, travel_class):
    """
    Core IRCTC Promotion Engine:
    1. Upgrades RAC 1 -> CNF when a CNF berth becomes vacant, allocating vacated seat without collision.
    2. Upgrades WL 1 -> RAC when an RAC berth becomes vacant.
    3. Re-indexes remaining RAC & WL position numbers.
    """
    config = CoachQuotaConfig.query.filter_by(train_id=train_id, travel_class=travel_class).first()
    if not config:
        return

    all_passengers = Passenger.query.join(Booking).filter(
        Booking.train_id == train_id,
        Booking.journey_date == journey_date,
        Booking.travel_class == travel_class,
        Passenger.is_cancelled == False
    ).all()

    cnf_passengers = [p for p in all_passengers if p.current_status == 'CNF']
    rac_passengers = sorted([p for p in all_passengers if p.current_status == 'RAC'], key=lambda x: x.rac_wl_number or 9999)
    wl_passengers = sorted([p for p in all_passengers if p.current_status == 'WL'], key=lambda x: x.rac_wl_number or 9999)

    coach_prefix = COACH_PREFIXES.get(travel_class, 'B')
    occupied_seats = {p.seat_no for p in cnf_passengers if p.seat_no is not None}

    while len(cnf_passengers) < config.total_cnf_seats and rac_passengers:
        promoted = rac_passengers.pop(0)
        promoted.current_status = 'CNF'
        seat_no, berth_type = find_available_seat_number(
            travel_class, occupied_seats, 1, config.total_cnf_seats,
            promoted.berth_preference, promoted.age
        )
        occupied_seats.add(seat_no)
        promoted.seat_no = seat_no
        promoted.berth_type = berth_type
        coach_num = ((seat_no - 1) // 72) + 1
        promoted.coach_no = f"{coach_prefix}{coach_num}"
        promoted.rac_wl_number = None
        cnf_passengers.append(promoted)

    while len(rac_passengers) < config.total_rac_seats and wl_passengers:
        promoted = wl_passengers.pop(0)
        promoted.current_status = 'RAC'
        promoted.coach_no = 'RAC'
        promoted.berth_type = 'Side Lower (Shared)'
        promoted.seat_no = None
        rac_passengers.append(promoted)

    for idx, p in enumerate(rac_passengers, start=1):
        p.rac_wl_number = idx
        p.coach_no = 'RAC'
        p.berth_type = 'Side Lower (Shared)'
        p.seat_no = (idx + 1) // 2

    for idx, p in enumerate(wl_passengers, start=1):
        p.rac_wl_number = idx


def cancel_passengers(booking_id, passenger_ids_to_cancel):
    """
    Cancel specified passengers for a booking, calculate refunds, credit e-Wallet if used,
    update linked Insurance Policy if fully cancelled, and trigger RAC -> CNF & WL -> RAC cascading promotions.
    """
    booking = db.session.get(Booking, booking_id)
    if not booking:
        return False, "Booking not found", 0.0

    if booking.chart_prepared:
        return False, "Cannot cancel ticket after Reservation Chart has been prepared.", 0.0

    total_refund = 0.0
    passengers = Passenger.query.filter(
        Passenger.booking_id == booking_id,
        Passenger.id.in_(passenger_ids_to_cancel),
        Passenger.is_cancelled == False
    ).all()

    if not passengers:
        return False, "No valid active passengers selected for cancellation.", 0.0

    fare_per_passenger = booking.total_fare / max(1, len(booking.passengers))

    for p in passengers:
        fee, refund = calculate_cancellation_refund(booking.travel_class, p.current_status, fare_per_passenger)
        p.is_cancelled = True
        p.current_status = 'CANCELLED'
        p.refund_amount = refund
        p.cancelled_at = utcnow()
        p.coach_no = None
        p.seat_no = None
        p.rac_wl_number = None
        total_refund += refund

    active_remaining = Passenger.query.filter_by(booking_id=booking_id, is_cancelled=False).count()
    if active_remaining == 0:
        booking.status = 'CANCELLED'
        if booking.insurance_policy:
            booking.insurance_policy.status = 'CANCELLED'
    else:
        booking.status = 'PARTIALLY_CANCELLED'

    # Instant zero-delay e-Wallet refund credit when original payment was via e-Wallet
    if total_refund > 0 and booking.payment_method == 'EWALLET':
        wallet = Wallet.query.filter_by(user_id=booking.user_id).first()
        if wallet:
            wallet.balance = round(wallet.balance + total_refund, 2)
            db.session.add(WalletTransaction(
                wallet_id=wallet.id,
                tx_ref=_generate_ref('RFD'),
                tx_type='REFUND',
                amount=round(total_refund, 2),
                description=f"Instant cancellation refund for PNR {booking.pnr}",
                reference_pnr=booking.pnr
            ))

    db.session.flush()
    promote_rac_and_wl(booking.train_id, booking.journey_date, booking.travel_class)
    db.session.commit()

    refund_note = " (credited to IRCTC e-Wallet)" if booking.payment_method == 'EWALLET' else ""
    return True, f"Successfully cancelled {len(passengers)} passenger(s). Total Refund: ₹{total_refund:.2f}{refund_note}", total_refund
