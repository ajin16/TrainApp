from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


def utcnow():
    """Return naive UTC datetime compatible with MySQL/PostgreSQL without deprecation warnings."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ==============================================================================
# 1. AUTHENTICATION, RAILWAY MASTER & TRAIN TICKETING MODELS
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

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Station(db.Model):
    __tablename__ = 'stations'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False, index=True)
    city = db.Column(db.String(100), nullable=False)
    state = db.Column(db.String(100), nullable=False)

    def __repr__(self):
        return f"<Station {self.code} - {self.name}>"


class Train(db.Model):
    __tablename__ = 'trains'

    id = db.Column(db.Integer, primary_key=True)
    train_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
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
    stop_number = db.Column(db.Integer, nullable=False)
    distance_km = db.Column(db.Float, nullable=False, default=0.0)
    arrival_time = db.Column(db.String(10), nullable=False, default='--:--')
    departure_time = db.Column(db.String(10), nullable=False, default='--:--')
    day_number = db.Column(db.Integer, nullable=False, default=1)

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

    # Train Booking Checkout Extensions
    booking_channel = db.Column(db.String(20), nullable=False, default='WEB', server_default='WEB')  # WEB, RAIL_CONNECT_APP
    payment_method = db.Column(db.String(30), nullable=False, default='UPI', server_default='UPI')  # UPI, UPI_AUTOPAY, EWALLET, CARD
    gateway_fee = db.Column(db.Float, nullable=False, default=0.0, server_default='0')
    vikalp_opted = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text('0'))
    vikalp_transferred_from_pnr = db.Column(db.String(12), nullable=True)
    travel_insurance_opted = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text('0'))
    insurance_premium = db.Column(db.Float, nullable=False, default=0.0, server_default='0')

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

    booking_status = db.Column(db.String(20), nullable=False)
    current_status = db.Column(db.String(20), nullable=False, index=True)

    coach_no = db.Column(db.String(10), nullable=True)
    seat_no = db.Column(db.Integer, nullable=True)
    berth_type = db.Column(db.String(20), nullable=True)
    rac_wl_number = db.Column(db.Integer, nullable=True)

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
# 2. TRAIN CHECKOUT HELPERS (I18N, VIKALP, MASTER PASSENGERS, WALLET, INSURANCE, ASSISTANT)
# ==============================================================================

class Language(db.Model):
    __tablename__ = 'languages'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False, index=True)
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
    food_preference = db.Column(db.String(25), nullable=False, default='No Preference')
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
    sum_insured = db.Column(db.Float, nullable=False, default=1000000.0)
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
