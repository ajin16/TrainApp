from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timezone
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

def utcnow():
    """Return naive UTC datetime compatible with MySQL/PostgreSQL without deprecation warnings."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ==============================================================================
# 1. CORE AUTHENTICATION, RAILWAY MASTER & TICKETING MODELS
# ==============================================================================

class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    role = db.Column(db.String(20), default='user')  # 'user' or 'admin'
    preferred_language = db.Column(db.String(10), nullable=False, default='en', server_default='en')
    created_at = db.Column(db.DateTime, default=utcnow)

    bookings = db.relationship('Booking', backref='user', lazy=True)
    master_passengers = db.relationship('MasterPassenger', backref='user', lazy=True, cascade='all, delete-orphan')
    wallet = db.relationship('Wallet', backref='user', uselist=False, lazy=True, cascade='all, delete-orphan')
    autopay_mandates = db.relationship('AutopayMandate', backref='user', lazy=True, cascade='all, delete-orphan')
    loyalty_account = db.relationship('UserLoyaltyAccount', backref='user', uselist=False, lazy=True, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Station(db.Model):
    __tablename__ = 'stations'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False, index=True)  # e.g., NDLS
    name = db.Column(db.String(100), nullable=False, index=True)  # e.g., New Delhi
    city = db.Column(db.String(100), nullable=False)
    state = db.Column(db.String(100), nullable=False)

    def __repr__(self):
        return f"<Station {self.code} - {self.name}>"


class Train(db.Model):
    __tablename__ = 'trains'

    id = db.Column(db.Integer, primary_key=True)
    train_number = db.Column(db.String(20), unique=True, nullable=False, index=True)  # e.g., 12952
    name = db.Column(db.String(120), nullable=False)  # e.g., Mumbai Rajdhani Express
    source_station_id = db.Column(db.Integer, db.ForeignKey('stations.id'), nullable=False)
    destination_station_id = db.Column(db.Integer, db.ForeignKey('stations.id'), nullable=False)
    operating_days = db.Column(db.String(100), default='Mon,Tue,Wed,Thu,Fri,Sat,Sun')
    is_active = db.Column(db.Boolean, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    source_station = db.relationship('Station', foreign_keys=[source_station_id])
    destination_station = db.relationship('Station', foreign_keys=[destination_station_id])
    routes = db.relationship('RouteStation', backref='train', lazy=True, cascade='all, delete-orphan', order_by='RouteStation.stop_number')
    configs = db.relationship('CoachQuotaConfig', backref='train', lazy=True, cascade='all, delete-orphan')
    bookings = db.relationship('Booking', backref='train', lazy=True)


class RouteStation(db.Model):
    __tablename__ = 'route_stations'

    id = db.Column(db.Integer, primary_key=True)
    train_id = db.Column(db.Integer, db.ForeignKey('trains.id'), nullable=False, index=True)
    station_id = db.Column(db.Integer, db.ForeignKey('stations.id'), nullable=False, index=True)
    stop_number = db.Column(db.Integer, nullable=False)  # Sequence index: 1, 2, 3...
    distance_km = db.Column(db.Float, nullable=False, default=0.0)
    arrival_time = db.Column(db.String(10), nullable=False, default='--:--')  # e.g. 16:55
    departure_time = db.Column(db.String(10), nullable=False, default='--:--')  # e.g. 17:00
    day_number = db.Column(db.Integer, nullable=False, default=1)  # Day 1, Day 2

    station = db.relationship('Station', lazy='joined')

    __table_args__ = (
        db.Index('idx_route_train_station', 'train_id', 'station_id'),
    )


class CoachQuotaConfig(db.Model):
    __tablename__ = 'coach_quota_configs'

    id = db.Column(db.Integer, primary_key=True)
    train_id = db.Column(db.Integer, db.ForeignKey('trains.id'), nullable=False, index=True)
    travel_class = db.Column(db.String(10), nullable=False)  # 1A, 2A, 3A, SL, CC, 2S
    total_cnf_seats = db.Column(db.Integer, nullable=False, default=30)
    total_rac_seats = db.Column(db.Integer, nullable=False, default=10)
    total_wl_seats = db.Column(db.Integer, nullable=False, default=15)
    base_fare_per_km = db.Column(db.Float, nullable=False, default=1.5)

    __table_args__ = (db.UniqueConstraint('train_id', 'travel_class', name='_train_class_uc'),)


class Booking(db.Model):
    __tablename__ = 'bookings'

    id = db.Column(db.Integer, primary_key=True)
    pnr = db.Column(db.String(10), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    train_id = db.Column(db.Integer, db.ForeignKey('trains.id'), nullable=False, index=True)
    from_station_id = db.Column(db.Integer, db.ForeignKey('stations.id'), nullable=False)
    to_station_id = db.Column(db.Integer, db.ForeignKey('stations.id'), nullable=False)
    journey_date = db.Column(db.Date, nullable=False, index=True)
    travel_class = db.Column(db.String(10), nullable=False)
    quota = db.Column(db.String(10), default='GN')  # GN, TQ, PT, CB, LD, SS
    total_fare = db.Column(db.Float, nullable=False, default=0.0)
    booking_time = db.Column(db.DateTime, default=utcnow, index=True)
    status = db.Column(db.String(30), default='BOOKED', index=True)  # BOOKED, CANCELLED, PARTIALLY_CANCELLED, VIKALP_SHIFTED
    chart_prepared = db.Column(db.Boolean, default=False)
    is_archived = db.Column(db.Boolean, default=False, nullable=False, index=True)
    archived_at = db.Column(db.DateTime, nullable=True)

    # Ecosystem & Ticketing Extension Columns
    booking_channel = db.Column(db.String(20), nullable=False, default='WEB', server_default='WEB')  # WEB, RAIL_CONNECT_APP, ASK_DISHA
    payment_method = db.Column(db.String(30), nullable=False, default='UPI', server_default='UPI')  # UPI, UPI_AUTOPAY, EWALLET, CARD, LOYALTY_POINTS
    gateway_fee = db.Column(db.Float, nullable=False, default=0.0, server_default='0')
    vikalp_opted = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text('0'))
    vikalp_transferred_from_pnr = db.Column(db.String(12), nullable=True)
    travel_insurance_opted = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text('0'))
    insurance_premium = db.Column(db.Float, nullable=False, default=0.0, server_default='0')
    loyalty_points_used = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    loyalty_points_earned = db.Column(db.Integer, nullable=False, default=0, server_default='0')

    from_station = db.relationship('Station', foreign_keys=[from_station_id])
    to_station = db.relationship('Station', foreign_keys=[to_station_id])
    passengers = db.relationship('Passenger', backref='booking', lazy=True, cascade='all, delete-orphan')
    vikalp_selections = db.relationship('VikalpSelection', backref='booking', lazy=True, cascade='all, delete-orphan')
    insurance_policy = db.relationship('InsurancePolicy', backref='booking', uselist=False, lazy=True, cascade='all, delete-orphan')

    __table_args__ = (
        db.Index('idx_booking_train_date_class', 'train_id', 'journey_date', 'travel_class'),
    )


class Passenger(db.Model):
    __tablename__ = 'passengers'

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(10), nullable=False)
    berth_preference = db.Column(db.String(20), default='No Preference')

    booking_status = db.Column(db.String(20), nullable=False)  # Status at purchase: CNF, RAC, WL
    current_status = db.Column(db.String(20), nullable=False, index=True)  # Real-time status: CNF, RAC, WL, CANCELLED, VIKALP_SHIFTED

    coach_no = db.Column(db.String(10), nullable=True)  # e.g., B1, S2, A1
    seat_no = db.Column(db.Integer, nullable=True)     # e.g., 24
    berth_type = db.Column(db.String(20), nullable=True) # Lower, Middle, Upper, Side Lower, Side Upper
    rac_wl_number = db.Column(db.Integer, nullable=True) # For RAC 1 or WL 5

    is_cancelled = db.Column(db.Boolean, default=False, index=True)
    refund_amount = db.Column(db.Float, default=0.0)
    cancelled_at = db.Column(db.DateTime, nullable=True)

    __table_args__ = (
        db.Index('idx_passenger_status_cancelled', 'current_status', 'is_cancelled'),
    )


class ChartLog(db.Model):
    __tablename__ = 'chart_logs'

    id = db.Column(db.Integer, primary_key=True)
    train_id = db.Column(db.Integer, db.ForeignKey('trains.id'), nullable=False, index=True)
    journey_date = db.Column(db.Date, nullable=False, index=True)
    prepared_at = db.Column(db.DateTime, default=utcnow)
    total_passengers = db.Column(db.Integer, default=0)
    cnf_count = db.Column(db.Integer, default=0)
    rac_count = db.Column(db.Integer, default=0)
    wl_count = db.Column(db.Integer, default=0)
    auto_cancelled_wl_count = db.Column(db.Integer, default=0)

    train = db.relationship('Train')

    __table_args__ = (
        db.Index('idx_chart_train_date', 'train_id', 'journey_date'),
    )


# ==============================================================================
# 2. MULTILINGUAL I18N, VIKALP, MASTER PASSENGERS, WALLET, INSURANCE & DISHA
# ==============================================================================

class Language(db.Model):
    __tablename__ = 'languages'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False, index=True)  # en, hi, ta, te, kn, ml, bn, mr, gu, pa, or, as
    name = db.Column(db.String(60), nullable=False)
    native_name = db.Column(db.String(80), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    display_order = db.Column(db.Integer, nullable=False, default=1)


class UiTranslation(db.Model):
    __tablename__ = 'ui_translations'

    id = db.Column(db.Integer, primary_key=True)
    language_code = db.Column(db.String(10), db.ForeignKey('languages.code'), nullable=False, index=True)
    trans_key = db.Column(db.String(80), nullable=False, index=True)
    trans_value = db.Column(db.String(500), nullable=False)

    __table_args__ = (db.UniqueConstraint('language_code', 'trans_key', name='_lang_key_uc'),)


class VikalpSelection(db.Model):
    __tablename__ = 'vikalp_selections'

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False, index=True)
    alternate_train_id = db.Column(db.Integer, db.ForeignKey('trains.id'), nullable=False)
    alternate_journey_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='OPTED')  # OPTED, TRANSFERRED, REJECTED
    transferred_pnr = db.Column(db.String(12), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    alternate_train = db.relationship('Train')


class MasterPassenger(db.Model):
    __tablename__ = 'master_passengers'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(15), nullable=False)
    berth_preference = db.Column(db.String(25), nullable=False, default='No Preference')
    food_preference = db.Column(db.String(25), nullable=False, default='Veg')
    id_card_type = db.Column(db.String(30), nullable=False, default='Aadhaar')
    id_card_number = db.Column(db.String(40), nullable=True)
    is_senior_citizen = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class Wallet(db.Model):
    __tablename__ = 'wallets'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False, index=True)
    ewallet_id = db.Column(db.String(25), unique=True, nullable=False, index=True)
    balance = db.Column(db.Float, nullable=False, default=0.0)
    is_verified = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    transactions = db.relationship('WalletTransaction', backref='wallet', lazy=True, cascade='all, delete-orphan', order_by='WalletTransaction.created_at.desc()')


class WalletTransaction(db.Model):
    __tablename__ = 'wallet_transactions'

    id = db.Column(db.Integer, primary_key=True)
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallets.id'), nullable=False, index=True)
    tx_ref = db.Column(db.String(35), unique=True, nullable=False)
    tx_type = db.Column(db.String(20), nullable=False)  # CREDIT, DEBIT, REFUND
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(200), nullable=False)
    reference_pnr = db.Column(db.String(30), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)


class AutopayMandate(db.Model):
    __tablename__ = 'autopay_mandates'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    mandate_ref = db.Column(db.String(35), unique=True, nullable=False)
    upi_id = db.Column(db.String(100), nullable=False)
    bank_name = db.Column(db.String(100), nullable=False)
    max_limit = db.Column(db.Float, nullable=False, default=15000.0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class InsurancePolicy(db.Model):
    __tablename__ = 'insurance_policies'

    id = db.Column(db.Integer, primary_key=True)
    policy_number = db.Column(db.String(35), unique=True, nullable=False, index=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False, unique=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    provider_name = db.Column(db.String(120), nullable=False, default='SBI General / Liberty Travel Insurance')
    sum_insured = db.Column(db.Float, nullable=False, default=1000000.0)  # ₹10 Lakh coverage
    premium_amount = db.Column(db.Float, nullable=False, default=0.45)
    insured_passengers_count = db.Column(db.Integer, nullable=False, default=1)
    nominee_name = db.Column(db.String(100), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='ACTIVE')  # ACTIVE, CANCELLED
    issued_at = db.Column(db.DateTime, default=utcnow)


class AssistantLog(db.Model):
    __tablename__ = 'assistant_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    session_token = db.Column(db.String(80), nullable=False, index=True)
    user_message = db.Column(db.Text, nullable=False)
    bot_reply = db.Column(db.Text, nullable=False)
    detected_intent = db.Column(db.String(50), nullable=True)
    action_payload = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)


# ==============================================================================
# 3. CATERING & FOOD SERVICES (E-CATERING, PANTRY, FOOD PLAZA, JAN AHAAR, RAIL NEER)
# ==============================================================================

class CateringOutlet(db.Model):
    __tablename__ = 'catering_outlets'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(140), nullable=False)
    category = db.Column(db.String(30), nullable=False, index=True)  # E_CATERING, ONBOARD_PANTRY, FOOD_PLAZA, JAN_AHAAR, RAIL_NEER
    station_id = db.Column(db.Integer, db.ForeignKey('stations.id'), nullable=True, index=True)
    train_id = db.Column(db.Integer, db.ForeignKey('trains.id'), nullable=True, index=True)
    fssai_license = db.Column(db.String(30), nullable=False)
    cuisine_type = db.Column(db.String(100), nullable=False)
    rating = db.Column(db.Float, nullable=False, default=4.5)
    min_order_amount = db.Column(db.Float, nullable=False, default=50.0)
    delivery_fee = db.Column(db.Float, nullable=False, default=0.0)
    operating_hours = db.Column(db.String(60), nullable=False, default='06:00 - 23:00')
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)

    station = db.relationship('Station')
    train = db.relationship('Train')
    menu_items = db.relationship('MenuItem', backref='outlet', lazy=True, cascade='all, delete-orphan')


class MenuItem(db.Model):
    __tablename__ = 'menu_items'

    id = db.Column(db.Integer, primary_key=True)
    outlet_id = db.Column(db.Integer, db.ForeignKey('catering_outlets.id'), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(250), nullable=True)
    price = db.Column(db.Float, nullable=False)
    meal_type = db.Column(db.String(20), nullable=False, default='Veg')  # Veg, Non-Veg, Jain, Beverage
    category = db.Column(db.String(40), nullable=False, default='Combo')  # Thali, Combo, Breakfast, Snacks, Water
    is_available = db.Column(db.Boolean, nullable=False, default=True)


class CateringOrder(db.Model):
    __tablename__ = 'catering_orders'

    id = db.Column(db.Integer, primary_key=True)
    order_ref = db.Column(db.String(30), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=True)
    pnr = db.Column(db.String(12), nullable=True, index=True)
    outlet_id = db.Column(db.Integer, db.ForeignKey('catering_outlets.id'), nullable=False)
    delivery_station_id = db.Column(db.Integer, db.ForeignKey('stations.id'), nullable=True)
    coach_seat = db.Column(db.String(40), nullable=False, default='Station Counter')
    total_amount = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(30), nullable=False, default='EWALLET')
    status = db.Column(db.String(30), nullable=False, default='CONFIRMED')  # CONFIRMED, PREPARING, DELIVERED, CANCELLED
    created_at = db.Column(db.DateTime, default=utcnow, index=True)

    user = db.relationship('User')
    outlet = db.relationship('CateringOutlet')
    delivery_station = db.relationship('Station')
    items = db.relationship('CateringOrderItem', backref='order', lazy=True, cascade='all, delete-orphan')


class CateringOrderItem(db.Model):
    __tablename__ = 'catering_order_items'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('catering_orders.id'), nullable=False, index=True)
    menu_item_id = db.Column(db.Integer, db.ForeignKey('menu_items.id'), nullable=False)
    item_name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    unit_price = db.Column(db.Float, nullable=False)


# ==============================================================================
# 4. STATION STAYS & EXECUTIVE LOUNGES
# ==============================================================================

class StationFacility(db.Model):
    __tablename__ = 'station_facilities'

    id = db.Column(db.Integer, primary_key=True)
    station_id = db.Column(db.Integer, db.ForeignKey('stations.id'), nullable=False, index=True)
    facility_type = db.Column(db.String(30), nullable=False, index=True)  # RETIRING_ROOM, DORMITORY, EXECUTIVE_LOUNGE
    name = db.Column(db.String(140), nullable=False)
    room_category = db.Column(db.String(80), nullable=False)
    hourly_rate = db.Column(db.Float, nullable=False, default=150.0)
    daily_rate = db.Column(db.Float, nullable=False, default=900.0)
    min_hours = db.Column(db.Integer, nullable=False, default=2)
    total_units = db.Column(db.Integer, nullable=False, default=10)
    amenities = db.Column(db.String(300), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    station = db.relationship('Station')


class FacilityBooking(db.Model):
    __tablename__ = 'facility_bookings'

    id = db.Column(db.Integer, primary_key=True)
    booking_ref = db.Column(db.String(30), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    facility_id = db.Column(db.Integer, db.ForeignKey('station_facilities.id'), nullable=False)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=True)
    pnr = db.Column(db.String(12), nullable=True)
    check_in_time = db.Column(db.DateTime, nullable=False)
    duration_hours = db.Column(db.Integer, nullable=False, default=3)
    duration_type = db.Column(db.String(20), nullable=False, default='HOURLY')  # HOURLY, DAILY
    guests_count = db.Column(db.Integer, nullable=False, default=1)
    total_amount = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(30), nullable=False, default='UPI')
    status = db.Column(db.String(30), nullable=False, default='CONFIRMED')
    created_at = db.Column(db.DateTime, default=utcnow, index=True)

    user = db.relationship('User')
    facility = db.relationship('StationFacility')


# ==============================================================================
# 5. TOURISM & MULTI-MODAL TRAVEL (AIR, BUS, HOTELS, PACKAGES, LUXURY TRAINS)
# ==============================================================================

class TransportService(db.Model):
    __tablename__ = 'transport_services'

    id = db.Column(db.Integer, primary_key=True)
    mode = db.Column(db.String(30), nullable=False, index=True)  # FLIGHT_DOMESTIC, FLIGHT_INTERNATIONAL, BUS
    operator_name = db.Column(db.String(100), nullable=False)
    service_code = db.Column(db.String(30), unique=True, nullable=False)
    origin_city = db.Column(db.String(80), nullable=False, index=True)
    origin_code = db.Column(db.String(15), nullable=False)
    destination_city = db.Column(db.String(80), nullable=False, index=True)
    destination_code = db.Column(db.String(15), nullable=False)
    departure_time = db.Column(db.String(15), nullable=False)
    arrival_time = db.Column(db.String(15), nullable=False)
    duration = db.Column(db.String(30), nullable=False)
    seat_class = db.Column(db.String(50), nullable=False)
    base_fare = db.Column(db.Float, nullable=False)
    complimentary_insurance_amount = db.Column(db.Float, nullable=False, default=0.0)  # 5000000.0 for Flights
    available_seats = db.Column(db.Integer, nullable=False, default=40)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class MultimodalBooking(db.Model):
    __tablename__ = 'multimodal_bookings'

    id = db.Column(db.Integer, primary_key=True)
    booking_ref = db.Column(db.String(30), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    service_id = db.Column(db.Integer, db.ForeignKey('transport_services.id'), nullable=False)
    travel_date = db.Column(db.Date, nullable=False)
    passenger_name = db.Column(db.String(100), nullable=False)
    passenger_age = db.Column(db.Integer, nullable=False, default=30)
    passenger_gender = db.Column(db.String(15), nullable=False, default='Male')
    seats_booked = db.Column(db.Integer, nullable=False, default=1)
    total_fare = db.Column(db.Float, nullable=False)
    insurance_certificate_no = db.Column(db.String(40), nullable=True)
    payment_method = db.Column(db.String(30), nullable=False, default='UPI')
    status = db.Column(db.String(30), nullable=False, default='CONFIRMED')
    created_at = db.Column(db.DateTime, default=utcnow, index=True)

    user = db.relationship('User')
    service = db.relationship('TransportService')


class Hotel(db.Model):
    __tablename__ = 'hotels'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(140), nullable=False)
    city = db.Column(db.String(80), nullable=False, index=True)
    state = db.Column(db.String(80), nullable=False)
    near_station_code = db.Column(db.String(10), nullable=True)
    tier = db.Column(db.String(40), nullable=False)  # Budget, Business, 3-Star, 4-Star, 5-Star Luxury
    star_rating = db.Column(db.Float, nullable=False, default=4.2)
    room_type = db.Column(db.String(80), nullable=False)
    price_per_night = db.Column(db.Float, nullable=False)
    amenities = db.Column(db.String(300), nullable=False)
    available_rooms = db.Column(db.Integer, nullable=False, default=15)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class HotelBooking(db.Model):
    __tablename__ = 'hotel_bookings'

    id = db.Column(db.Integer, primary_key=True)
    booking_ref = db.Column(db.String(30), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    hotel_id = db.Column(db.Integer, db.ForeignKey('hotels.id'), nullable=False)
    check_in_date = db.Column(db.Date, nullable=False)
    check_out_date = db.Column(db.Date, nullable=False)
    nights = db.Column(db.Integer, nullable=False, default=1)
    rooms_count = db.Column(db.Integer, nullable=False, default=1)
    guests_count = db.Column(db.Integer, nullable=False, default=2)
    guest_name = db.Column(db.String(100), nullable=False)
    total_fare = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(30), nullable=False, default='UPI')
    status = db.Column(db.String(30), nullable=False, default='CONFIRMED')
    created_at = db.Column(db.DateTime, default=utcnow, index=True)

    user = db.relationship('User')
    hotel = db.relationship('Hotel')


class TourPackage(db.Model):
    __tablename__ = 'tour_packages'

    id = db.Column(db.Integer, primary_key=True)
    package_code = db.Column(db.String(30), unique=True, nullable=False)
    title = db.Column(db.String(180), nullable=False)
    category = db.Column(db.String(30), nullable=False, index=True)  # DOMESTIC_HOLIDAY, INTERNATIONAL_HOLIDAY, BHARAT_GAURAV, LUXURY_TRAIN
    theme = db.Column(db.String(100), nullable=False)
    carrier_name = db.Column(db.String(120), nullable=False)
    origin_city = db.Column(db.String(80), nullable=False)
    destinations_covered = db.Column(db.String(300), nullable=False)
    duration_days = db.Column(db.Integer, nullable=False)
    duration_nights = db.Column(db.Integer, nullable=False)
    price_per_person = db.Column(db.Float, nullable=False)
    inclusions = db.Column(db.String(350), nullable=False)
    next_departure_date = db.Column(db.Date, nullable=False)
    available_slots = db.Column(db.Integer, nullable=False, default=25)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class TourBooking(db.Model):
    __tablename__ = 'tour_bookings'

    id = db.Column(db.Integer, primary_key=True)
    booking_ref = db.Column(db.String(30), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    package_id = db.Column(db.Integer, db.ForeignKey('tour_packages.id'), nullable=False)
    departure_date = db.Column(db.Date, nullable=False)
    travelers_count = db.Column(db.Integer, nullable=False, default=1)
    lead_passenger_name = db.Column(db.String(100), nullable=False)
    cabin_or_tier = db.Column(db.String(80), nullable=False, default='Standard Comfort')
    total_fare = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(30), nullable=False, default='UPI')
    status = db.Column(db.String(30), nullable=False, default='CONFIRMED')
    created_at = db.Column(db.DateTime, default=utcnow, index=True)

    user = db.relationship('User')
    package = db.relationship('TourPackage')


# ==============================================================================
# 6. PASSENGER ASSISTANCE, CO-BRANDED CREDIT CARDS & RAIL MADAD
# ==============================================================================

class CreditCardProduct(db.Model):
    __tablename__ = 'credit_card_products'

    id = db.Column(db.Integer, primary_key=True)
    card_code = db.Column(db.String(30), unique=True, nullable=False)
    card_name = db.Column(db.String(120), nullable=False)
    bank_name = db.Column(db.String(80), nullable=False)
    network = db.Column(db.String(30), nullable=False)  # RuPay, VISA
    reward_rate_pct = db.Column(db.Float, nullable=False, default=10.0)
    annual_fee = db.Column(db.Float, nullable=False, default=500.0)
    lounge_access_quota = db.Column(db.Integer, nullable=False, default=4)
    welcome_bonus_points = db.Column(db.Integer, nullable=False, default=350)
    benefits_summary = db.Column(db.String(350), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class UserLoyaltyAccount(db.Model):
    __tablename__ = 'user_loyalty_accounts'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False, index=True)
    card_product_id = db.Column(db.Integer, db.ForeignKey('credit_card_products.id'), nullable=True)
    masked_card_number = db.Column(db.String(30), nullable=True)
    points_balance = db.Column(db.Integer, nullable=False, default=0)
    complimentary_lounge_passes = db.Column(db.Integer, nullable=False, default=0)
    tier_status = db.Column(db.String(30), nullable=False, default='Silver')
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    card_product = db.relationship('CreditCardProduct')
    transactions = db.relationship('LoyaltyTransaction', backref='account', lazy=True, cascade='all, delete-orphan', order_by='LoyaltyTransaction.created_at.desc()')


class LoyaltyTransaction(db.Model):
    __tablename__ = 'loyalty_transactions'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('user_loyalty_accounts.id'), nullable=False, index=True)
    tx_ref = db.Column(db.String(35), unique=True, nullable=False)
    tx_type = db.Column(db.String(25), nullable=False)  # EARN, REDEEM_TICKET, REDEEM_LOUNGE, WELCOME_BONUS
    points = db.Column(db.Integer, nullable=False)
    description = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)


class RailMadadComplaint(db.Model):
    __tablename__ = 'rail_madad_complaints'

    id = db.Column(db.Integer, primary_key=True)
    reference_no = db.Column(db.String(30), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    pnr = db.Column(db.String(12), nullable=True, index=True)
    train_number = db.Column(db.String(20), nullable=True)
    coach_seat = db.Column(db.String(30), nullable=True)
    incident_category = db.Column(db.String(80), nullable=False)
    priority = db.Column(db.String(20), nullable=False, default='NORMAL')  # EMERGENCY, HIGH, NORMAL
    description = db.Column(db.Text, nullable=False)
    contact_phone = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(30), nullable=False, default='OPEN', index=True)  # OPEN, ASSIGNED, IN_PROGRESS, RESOLVED
    assigned_unit = db.Column(db.String(100), nullable=True)
    admin_remarks = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    user = db.relationship('User')
