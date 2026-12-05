"""
Ecosystem Service Layer: Master Passenger List, IRCTC e-Wallet & UPI AutoPay,
E-Catering / Pantry / Rail Neer, Station Stays & Lounges, Air/Bus/Hotels/Packages,
Co-Branded Credit Cards & Loyalty, and Rail Madad Grievance Integration.
All operations strictly read from and persist to MySQL.
"""
import random
import string
from datetime import datetime, date
from models import (
    db, User, Station, Booking, MasterPassenger, Wallet, WalletTransaction,
    AutopayMandate, CateringOutlet, MenuItem, CateringOrder, CateringOrderItem,
    StationFacility, FacilityBooking, TransportService, MultimodalBooking,
    Hotel, HotelBooking, TourPackage, TourBooking, CreditCardProduct,
    UserLoyaltyAccount, LoyaltyTransaction, RailMadadComplaint, utcnow
)


def _gen_ref(prefix):
    suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=7))
    return f"{prefix}-{datetime.now().strftime('%y%m%d')}-{suffix}"


# ==============================================================================
# 1. MASTER PASSENGER LIST
# ==============================================================================

def get_master_passengers(user_id):
    return MasterPassenger.query.filter_by(user_id=user_id).order_by(MasterPassenger.name).all()


def add_master_passenger(user_id, name, age, gender, berth_preference, food_preference, id_card_type, id_card_number):
    age_int = max(1, min(120, int(age)))
    mp = MasterPassenger(
        user_id=user_id,
        name=name.strip(),
        age=age_int,
        gender=gender,
        berth_preference=berth_preference or 'No Preference',
        food_preference=food_preference or 'Veg',
        id_card_type=id_card_type or 'Aadhaar',
        id_card_number=(id_card_number or '').strip(),
        is_senior_citizen=(age_int >= 60)
    )
    db.session.add(mp)
    db.session.commit()
    return mp


def delete_master_passenger(user_id, mp_id):
    mp = MasterPassenger.query.filter_by(id=mp_id, user_id=user_id).first()
    if not mp:
        return False
    db.session.delete(mp)
    db.session.commit()
    return True


# ==============================================================================
# 2. IRCTC e-WALLET & UPI AUTOPAY
# ==============================================================================

def get_or_create_wallet(user_id, initial_balance=0.0):
    wallet = Wallet.query.filter_by(user_id=user_id).first()
    if not wallet:
        ew_id = f"IRW{1000000 + user_id}"
        wallet = Wallet(
            user_id=user_id,
            ewallet_id=ew_id,
            balance=round(float(initial_balance), 2),
            is_verified=True
        )
        db.session.add(wallet)
        db.session.flush()
        if initial_balance > 0:
            db.session.add(WalletTransaction(
                wallet_id=wallet.id,
                tx_ref=_gen_ref('INI'),
                tx_type='CREDIT',
                amount=round(float(initial_balance), 2),
                description="Initial IRCTC e-Wallet Activation Deposit"
            ))
        db.session.commit()
    return wallet


def topup_wallet(user_id, amount, description="Wallet Top-up via UPI/NetBanking"):
    amt = round(float(amount), 2)
    if amt <= 0 or amt > 50000:
        return False, "Top-up amount must be between ₹1 and ₹50,000.", None
    wallet = get_or_create_wallet(user_id)
    wallet.balance = round(wallet.balance + amt, 2)
    tx = WalletTransaction(
        wallet_id=wallet.id,
        tx_ref=_gen_ref('TOP'),
        tx_type='CREDIT',
        amount=amt,
        description=description
    )
    db.session.add(tx)
    db.session.commit()
    return True, f"₹{amt:.2f} added to IRCTC e-Wallet! Current balance: ₹{wallet.balance:.2f}", wallet


def debit_wallet(user_id, amount, description, reference_pnr=None):
    amt = round(float(amount), 2)
    wallet = Wallet.query.filter_by(user_id=user_id).first()
    if not wallet or wallet.balance < amt:
        bal = wallet.balance if wallet else 0.0
        return False, f"Insufficient e-Wallet balance (Available: ₹{bal:.2f}, Required: ₹{amt:.2f})."
    wallet.balance = round(wallet.balance - amt, 2)
    db.session.add(WalletTransaction(
        wallet_id=wallet.id,
        tx_ref=_gen_ref('DEB'),
        tx_type='DEBIT',
        amount=amt,
        description=description,
        reference_pnr=reference_pnr
    ))
    return True, "Debited cleanly."


def create_autopay_mandate(user_id, upi_id, bank_name, max_limit=15000.0):
    upi_id = (upi_id or '').strip()
    if '@' not in upi_id:
        return False, "Please enter a valid UPI VPA (e.g., name@okaxis).", None
    mandate = AutopayMandate(
        user_id=user_id,
        mandate_ref=_gen_ref('UPIAP'),
        upi_id=upi_id,
        bank_name=(bank_name or 'NPCI UPI AutoPay').strip(),
        max_limit=max(500.0, float(max_limit)),
        is_active=True
    )
    db.session.add(mandate)
    db.session.commit()
    return True, f"UPI AutoPay Mandate {mandate.mandate_ref} activated for {upi_id}!", mandate


def toggle_autopay_mandate(user_id, mandate_id):
    mandate = AutopayMandate.query.filter_by(id=mandate_id, user_id=user_id).first()
    if not mandate:
        return False
    mandate.is_active = not mandate.is_active
    db.session.commit()
    return True


# ==============================================================================
# 3. CATERING & FOOD SERVICES (E-CATERING, ONBOARD PANTRY, JAN AHAAR, RAIL NEER)
# ==============================================================================

def verify_pnr_for_catering(pnr):
    booking = Booking.query.filter_by(pnr=pnr.strip()).first()
    if not booking:
        return None, [], "No active booking found for this PNR."
    if booking.status == 'CANCELLED':
        return None, [], "Catering cannot be ordered on a cancelled PNR."

    # Determine stations along this passenger's route segment
    route_stops = sorted(booking.train.routes, key=lambda r: r.stop_number)
    from_stop = next((r.stop_number for r in route_stops if r.station_id == booking.from_station_id), 1)
    to_stop = next((r.stop_number for r in route_stops if r.station_id == booking.to_station_id), len(route_stops))
    route_station_ids = [r.station_id for r in route_stops if from_stop <= r.stop_number <= to_stop]

    # Fetch E-Catering outlets at those route stations AND Onboard Pantry outlets for this train
    outlets = CateringOutlet.query.filter(
        CateringOutlet.is_active == True,
        (
            (CateringOutlet.station_id.in_(route_station_ids)) |
            (CateringOutlet.train_id == booking.train_id)
        )
    ).all()
    if not outlets:
        # Also include national partner E-Catering outlets / Rail Neer at hub stations
        outlets = CateringOutlet.query.filter_by(is_active=True).limit(6).all()
    return booking, outlets, None


def get_catering_catalog(category=None, station_id=None, search_q=None):
    query = CateringOutlet.query.filter_by(is_active=True).options(
        db.selectinload(CateringOutlet.menu_items),
        db.joinedload(CateringOutlet.station),
        db.joinedload(CateringOutlet.train)
    )
    if category:
        query = query.filter_by(category=category)
    if station_id:
        query = query.filter_by(station_id=int(station_id))
    if search_q:
        query = query.filter(
            (CateringOutlet.name.ilike(f"%{search_q}%")) |
            (CateringOutlet.cuisine_type.ilike(f"%{search_q}%"))
        )
    return query.order_by(CateringOutlet.id.asc()).limit(40).all()


def place_catering_order(user_id, outlet_id, item_quantities, pnr=None, delivery_station_id=None, coach_seat=None, payment_method='EWALLET'):
    outlet = db.session.get(CateringOutlet, int(outlet_id))
    if not outlet:
        return False, "Catering outlet not found.", None

    booking = None
    if pnr:
        booking = Booking.query.filter_by(pnr=pnr.strip()).first()
        if booking and not coach_seat:
            first_pax = next((p for p in booking.passengers if not p.is_cancelled), None)
            if first_pax and first_pax.coach_no:
                coach_seat = f"{first_pax.coach_no} / {first_pax.seat_no or ''}".strip(' /')

    selected_items = []
    subtotal = 0.0
    for item_id, qty in item_quantities.items():
        if int(qty) <= 0:
            continue
        menu_item = MenuItem.query.filter_by(id=int(item_id), outlet_id=outlet.id, is_available=True).first()
        if menu_item:
            line_total = menu_item.price * int(qty)
            subtotal += line_total
            selected_items.append((menu_item, int(qty)))

    if not selected_items:
        return False, "Please select at least one valid meal item.", None

    total_amount = round(subtotal + outlet.delivery_fee, 2)
    if total_amount < outlet.min_order_amount:
        return False, f"Minimum order amount for {outlet.name} is ₹{outlet.min_order_amount:.2f}.", None

    if payment_method == 'EWALLET':
        ok, msg = debit_wallet(user_id, total_amount, f"Food on Track ({outlet.name})", reference_pnr=pnr)
        if not ok:
            return False, msg, None

    order = CateringOrder(
        order_ref=_gen_ref('EAT'),
        user_id=user_id,
        booking_id=booking.id if booking else None,
        pnr=(pnr or '').strip() or None,
        outlet_id=outlet.id,
        delivery_station_id=int(delivery_station_id) if delivery_station_id else outlet.station_id,
        coach_seat=(coach_seat or 'Station Counter').strip(),
        total_amount=total_amount,
        payment_method=payment_method,
        status='CONFIRMED'
    )
    db.session.add(order)
    db.session.flush()

    for m_item, q in selected_items:
        db.session.add(CateringOrderItem(
            order_id=order.id,
            menu_item_id=m_item.id,
            item_name=m_item.name,
            quantity=q,
            unit_price=m_item.price
        ))

    db.session.commit()
    return True, f"Order {order.order_ref} confirmed! Fresh meal from {outlet.name} queued for {order.coach_seat}.", order


# ==============================================================================
# 4. STATION STAYS & EXECUTIVE LOUNGES
# ==============================================================================

def get_station_facilities(station_id=None, facility_type=None):
    query = StationFacility.query.filter_by(is_active=True).options(db.joinedload(StationFacility.station))
    if station_id:
        query = query.filter_by(station_id=int(station_id))
    if facility_type:
        query = query.filter_by(facility_type=facility_type)
    return query.order_by(StationFacility.id.asc()).limit(40).all()


def book_station_facility(user_id, facility_id, pnr, duration_type, duration_hours, check_in_dt, guests_count=1, payment_method='UPI'):
    facility = db.session.get(StationFacility, int(facility_id))
    if not facility or not facility.is_active:
        return False, "Requested facility not available.", None

    # Validate PNR strictly for Retiring Rooms & Dormitories
    pnr_clean = (pnr or '').strip()
    linked_booking = None
    if facility.facility_type in ('RETIRING_ROOM', 'DORMITORY'):
        if not pnr_clean:
            return False, "Valid 10-digit PNR number is mandatory to book Railway Retiring Rooms & Dormitories.", None
        linked_booking = Booking.query.filter_by(pnr=pnr_clean).first()
        if not linked_booking or linked_booking.status == 'CANCELLED':
            return False, f"PNR '{pnr_clean}' is either invalid or cancelled. Valid journey PNR required.", None
    elif pnr_clean:
        linked_booking = Booking.query.filter_by(pnr=pnr_clean).first()

    # Check active unit occupancy
    active_count = FacilityBooking.query.filter_by(facility_id=facility.id, status='CONFIRMED').count()
    if active_count >= facility.total_units:
        return False, f"No vacant units currently left in {facility.name}.", None

    dur_hrs = max(facility.min_hours, int(duration_hours))
    guests = max(1, int(guests_count))

    if duration_type == 'DAILY':
        days = max(1, dur_hrs // 24 or 1)
        dur_hrs = days * 24
        total_amount = round(facility.daily_rate * days * (guests if facility.facility_type == 'DORMITORY' else 1), 2)
    else:
        total_amount = round(facility.hourly_rate * dur_hrs * (guests if facility.facility_type == 'EXECUTIVE_LOUNGE' else 1), 2)

    if payment_method == 'LOUNGE_PASS':
        if facility.facility_type != 'EXECUTIVE_LOUNGE':
            return False, "Complimentary lounge passes can only be redeemed at Executive Lounges.", None
        ok_pass, pass_msg = redeem_lounge_pass(user_id, facility.name)
        if not ok_pass:
            return False, pass_msg, None
        total_amount = 0.0
    elif payment_method == 'EWALLET':
        ok, msg = debit_wallet(user_id, total_amount, f"Station Stay: {facility.name}", reference_pnr=pnr_clean or None)
        if not ok:
            return False, msg, None

    fb = FacilityBooking(
        booking_ref=_gen_ref('STY'),
        user_id=user_id,
        facility_id=facility.id,
        booking_id=linked_booking.id if linked_booking else None,
        pnr=pnr_clean or None,
        check_in_time=check_in_dt,
        duration_hours=dur_hrs,
        duration_type=duration_type,
        guests_count=guests,
        total_amount=total_amount,
        payment_method=payment_method,
        status='CONFIRMED'
    )
    db.session.add(fb)
    db.session.commit()
    return True, f"Reservation {fb.booking_ref} confirmed for {facility.name}!", fb


# ==============================================================================
# 5. TOURISM & MULTI-MODAL TRAVEL (AIR, BUS, HOTELS, PACKAGES & LUXURY TRAINS)
# ==============================================================================

def search_transport_services(mode=None, origin=None, destination=None):
    query = TransportService.query.filter_by(is_active=True)
    if mode:
        query = query.filter_by(mode=mode)
    if origin:
        query = query.filter(
            (TransportService.origin_city.ilike(f"%{origin}%")) |
            (TransportService.origin_code.ilike(f"%{origin}%"))
        )
    if destination:
        query = query.filter(
            (TransportService.destination_city.ilike(f"%{destination}%")) |
            (TransportService.destination_code.ilike(f"%{destination}%"))
        )
    return query.order_by(TransportService.id.asc()).limit(40).all()


def book_transport_service(user_id, service_id, travel_date, passenger_name, passenger_age, passenger_gender, seats_booked=1, payment_method='UPI'):
    svc = db.session.get(TransportService, int(service_id))
    if not svc or not svc.is_active:
        return False, "Selected flight/bus service not found.", None

    seats = max(1, int(seats_booked))
    if svc.available_seats < seats:
        return False, f"Only {svc.available_seats} seat(s) remaining on {svc.operator_name} {svc.service_code}.", None

    total_fare = round(svc.base_fare * seats, 2)
    if payment_method == 'EWALLET':
        ok, msg = debit_wallet(user_id, total_fare, f"IRCTC Multi-Modal ({svc.service_code})")
        if not ok:
            return False, msg, None

    svc.available_seats -= seats
    ins_cert = _gen_ref('AIR50L') if svc.complimentary_insurance_amount >= 5000000 else None

    mb = MultimodalBooking(
        booking_ref=_gen_ref('MMB'),
        user_id=user_id,
        service_id=svc.id,
        travel_date=travel_date,
        passenger_name=passenger_name.strip(),
        passenger_age=int(passenger_age),
        passenger_gender=passenger_gender,
        seats_booked=seats,
        total_fare=total_fare,
        insurance_certificate_no=ins_cert,
        payment_method=payment_method,
        status='CONFIRMED'
    )
    db.session.add(mb)
    db.session.commit()
    ins_note = f" Includes ₹50 Lakh Free Travel Insurance ({ins_cert})." if ins_cert else ""
    return True, f"Ticket {mb.booking_ref} confirmed on {svc.operator_name} {svc.service_code}!{ins_note}", mb


def search_hotels(city=None, tier=None):
    query = Hotel.query.filter_by(is_active=True)
    if city:
        query = query.filter(Hotel.city.ilike(f"%{city}%"))
    if tier:
        query = query.filter_by(tier=tier)
    return query.order_by(Hotel.id.asc()).limit(40).all()


def book_hotel(user_id, hotel_id, check_in_date, check_out_date, rooms_count, guests_count, guest_name, payment_method='UPI'):
    hotel = db.session.get(Hotel, int(hotel_id))
    if not hotel or not hotel.is_active:
        return False, "Hotel not available.", None

    nights = max(1, (check_out_date - check_in_date).days)
    rooms = max(1, int(rooms_count))
    if hotel.available_rooms < rooms:
        return False, f"Only {hotel.available_rooms} room(s) available at {hotel.name}.", None

    total_fare = round(hotel.price_per_night * nights * rooms, 2)
    if payment_method == 'EWALLET':
        ok, msg = debit_wallet(user_id, total_fare, f"Hotel Stay: {hotel.name}")
        if not ok:
            return False, msg, None

    hotel.available_rooms -= rooms
    hb = HotelBooking(
        booking_ref=_gen_ref('HTL'),
        user_id=user_id,
        hotel_id=hotel.id,
        check_in_date=check_in_date,
        check_out_date=check_out_date,
        nights=nights,
        rooms_count=rooms,
        guests_count=int(guests_count),
        guest_name=guest_name.strip(),
        total_fare=total_fare,
        payment_method=payment_method,
        status='CONFIRMED'
    )
    db.session.add(hb)
    db.session.commit()
    return True, f"Hotel Voucher {hb.booking_ref} confirmed at {hotel.name} ({nights} night(s))!", hb


def get_tour_packages(category=None):
    query = TourPackage.query.filter_by(is_active=True)
    if category:
        query = query.filter_by(category=category)
    return query.order_by(TourPackage.id.asc()).limit(40).all()


def book_tour_package(user_id, package_id, travelers_count, lead_passenger_name, cabin_or_tier='Deluxe Comfort', payment_method='UPI'):
    pkg = db.session.get(TourPackage, int(package_id))
    if not pkg or not pkg.is_active:
        return False, "Tour package unavailable.", None

    pax = max(1, int(travelers_count))
    if pkg.available_slots < pax:
        return False, f"Only {pkg.available_slots} slot(s) left for {pkg.title}.", None

    tier_multiplier = 1.4 if 'Presidential' in cabin_or_tier else (1.2 if 'Executive' in cabin_or_tier else 1.0)
    total_fare = round(pkg.price_per_person * pax * tier_multiplier, 2)

    if payment_method == 'EWALLET':
        ok, msg = debit_wallet(user_id, total_fare, f"IRCTC Tourism: {pkg.title}")
        if not ok:
            return False, msg, None

    pkg.available_slots -= pax
    tb = TourBooking(
        booking_ref=_gen_ref('PKG'),
        user_id=user_id,
        package_id=pkg.id,
        departure_date=pkg.next_departure_date,
        travelers_count=pax,
        lead_passenger_name=lead_passenger_name.strip(),
        cabin_or_tier=cabin_or_tier,
        total_fare=total_fare,
        payment_method=payment_method,
        status='CONFIRMED'
    )
    db.session.add(tb)
    db.session.commit()
    return True, f"Tour Package Booking {tb.booking_ref} confirmed for {pkg.title}!", tb


# ==============================================================================
# 6. CO-BRANDED CREDIT CARDS, LOYALTY REWARDS & RAIL MADAD INTEGRATION
# ==============================================================================

def get_or_create_loyalty_account(user_id):
    acc = UserLoyaltyAccount.query.filter_by(user_id=user_id).first()
    if not acc:
        acc = UserLoyaltyAccount(
            user_id=user_id,
            points_balance=0,
            complimentary_lounge_passes=0,
            tier_status='Standard'
        )
        db.session.add(acc)
        db.session.commit()
    return acc


def apply_cobranded_card(user_id, card_product_id):
    card = db.session.get(CreditCardProduct, int(card_product_id))
    if not card or not card.is_active:
        return False, "Credit card product not found.", None

    acc = get_or_create_loyalty_account(user_id)
    last4 = ''.join(random.choices(string.digits, k=4))
    acc.card_product_id = card.id
    acc.masked_card_number = f"6521 •••• •••• {last4}"
    acc.points_balance += card.welcome_bonus_points
    acc.complimentary_lounge_passes += card.lounge_access_quota
    acc.tier_status = f"{card.bank_name} Platinum"

    db.session.add(LoyaltyTransaction(
        account_id=acc.id,
        tx_ref=_gen_ref('WLC'),
        tx_type='WELCOME_BONUS',
        points=card.welcome_bonus_points,
        description=f"Activated {card.card_name} (+{card.lounge_access_quota} Lounge Passes)"
    ))
    db.session.commit()
    return True, f"{card.card_name} linked! Credited {card.welcome_bonus_points} Bonus Points & {card.lounge_access_quota} Complimentary Lounge Passes.", acc


def redeem_lounge_pass(user_id, lounge_name="IRCTC Executive Lounge"):
    acc = UserLoyaltyAccount.query.filter_by(user_id=user_id).first()
    if not acc or acc.complimentary_lounge_passes <= 0:
        return False, "No complimentary railway lounge passes remaining. Link an IRCTC Co-branded Credit Card to unlock complimentary access!"
    acc.complimentary_lounge_passes -= 1
    db.session.add(LoyaltyTransaction(
        account_id=acc.id,
        tx_ref=_gen_ref('LNG'),
        tx_type='REDEEM_LOUNGE',
        points=0,
        description=f"Redeemed 1 Complimentary Railway Lounge Pass at {lounge_name}"
    ))
    return True, f"Redeemed complimentary pass for {lounge_name}."


def submit_rail_madad_complaint(user_id, incident_category, description, contact_phone, pnr=None, train_number=None, coach_seat=None, priority='NORMAL'):
    pnr_clean = (pnr or '').strip()
    t_num = (train_number or '').strip()
    if pnr_clean and not t_num:
        b = Booking.query.filter_by(pnr=pnr_clean).first()
        if b:
            t_num = b.train.train_number

    # Auto-assign Indian Railways emergency response division based on category
    unit_map = {
        'Medical Emergency': 'Railway Medical Emergency Team (139)',
        'Security / RPF Assistance': 'RPF Control Room (Helpline 182)',
        'Women Safety': 'RPF Meri Saheli Quick Response Squad',
        'Divyangjan Assistance': 'Station Master & Accessibility Team',
        'Coach Cleanliness': 'On-Board Housekeeping Service (OBHS)',
        'Catering / Food Quality': 'IRCTC Zonal Catering Supervisor',
        'Electrical / AC Not Working': 'Train Escorting Electrical Technician',
        'Water Availability': 'Commercial Carriage & Wagon Control'
    }
    assigned_unit = unit_map.get(incident_category, 'IRCTC Central Grievance Cell (139)')
    final_priority = 'EMERGENCY' if ('Emergency' in incident_category or 'Security' in incident_category or 'Safety' in incident_category or priority == 'EMERGENCY') else priority

    comp = RailMadadComplaint(
        reference_no=_gen_ref('RM'),
        user_id=user_id,
        pnr=pnr_clean or None,
        train_number=t_num or None,
        coach_seat=(coach_seat or '').strip() or None,
        incident_category=incident_category,
        priority=final_priority,
        description=description.strip(),
        contact_phone=contact_phone.strip(),
        status='ASSIGNED',
        assigned_unit=assigned_unit,
        admin_remarks=f"Ticket auto-routed to {assigned_unit} for 24x7 resolution."
    )
    db.session.add(comp)
    db.session.commit()
    return comp


def update_rail_madad_complaint(complaint_id, status, admin_remarks=None, assigned_unit=None):
    comp = db.session.get(RailMadadComplaint, int(complaint_id))
    if not comp:
        return False, "Complaint not found."
    comp.status = status
    if admin_remarks:
        comp.admin_remarks = admin_remarks.strip()
    if assigned_unit:
        comp.assigned_unit = assigned_unit.strip()
    db.session.commit()
    return True, f"Rail Madad Grievance {comp.reference_no} updated to {status}."
