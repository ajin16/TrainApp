from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def utcnow_naive() -> datetime:
    """Return current UTC time as a naive datetime (Python 3.12+ safe)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    role = db.Column(db.String(20), nullable=False, default="user")
    preferred_language = db.Column(db.String(10), nullable=False, default="en")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)

    bookings = db.relationship("Booking", backref="user", lazy=True)
    master_passengers = db.relationship(
        "MasterPassenger", backref="user", cascade="all, delete-orphan", lazy=True
    )
    wallet = db.relationship(
        "Wallet", backref="user", uselist=False, cascade="all, delete-orphan"
    )
    autopay_mandates = db.relationship(
        "AutopayMandate", backref="user", cascade="all, delete-orphan", lazy=True
    )
    insurance_policies = db.relationship("InsurancePolicy", backref="user", lazy=True)
    assistant_logs = db.relationship("AssistantLog", backref="user", lazy=True)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class Station(db.Model):
    __tablename__ = "stations"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    city = db.Column(db.String(100), nullable=False)
    state = db.Column(db.String(100), nullable=False)


class Train(db.Model):
    __tablename__ = "trains"

    id = db.Column(db.Integer, primary_key=True)
    train_number = db.Column(db.String(10), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    source_station_id = db.Column(
        db.Integer, db.ForeignKey("stations.id"), nullable=False
    )
    destination_station_id = db.Column(
        db.Integer, db.ForeignKey("stations.id"), nullable=False
    )
    operating_days = db.Column(db.String(60), nullable=False, default="Daily")
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)

    source_station = db.relationship("Station", foreign_keys=[source_station_id])
    destination_station = db.relationship(
        "Station", foreign_keys=[destination_station_id]
    )
    routes = db.relationship(
        "RouteStation",
        backref="train",
        cascade="all, delete-orphan",
        order_by="RouteStation.stop_number",
    )
    configs = db.relationship(
        "CoachQuotaConfig", backref="train", cascade="all, delete-orphan"
    )
    bookings = db.relationship("Booking", backref="train", lazy=True)
    chart_logs = db.relationship("ChartLog", backref="train", lazy=True)


class RouteStation(db.Model):
    __tablename__ = "route_stations"
    __table_args__ = (
        db.Index("idx_route_train_station", "train_id", "station_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    train_id = db.Column(db.Integer, db.ForeignKey("trains.id"), nullable=False)
    station_id = db.Column(db.Integer, db.ForeignKey("stations.id"), nullable=False)
    stop_number = db.Column(db.Integer, nullable=False)
    distance_km = db.Column(db.Float, nullable=False, default=0.0)
    arrival_time = db.Column(db.String(10), nullable=False, default="--:--")
    departure_time = db.Column(db.String(10), nullable=False, default="--:--")
    day_number = db.Column(db.Integer, nullable=False, default=1)

    station = db.relationship("Station")


class CoachQuotaConfig(db.Model):
    __tablename__ = "coach_quota_configs"
    __table_args__ = (
        db.UniqueConstraint("train_id", "travel_class", name="_train_class_uc"),
    )

    id = db.Column(db.Integer, primary_key=True)
    train_id = db.Column(db.Integer, db.ForeignKey("trains.id"), nullable=False)
    travel_class = db.Column(db.String(10), nullable=False)
    total_cnf_seats = db.Column(db.Integer, nullable=False, default=72)
    total_rac_seats = db.Column(db.Integer, nullable=False, default=16)
    total_wl_seats = db.Column(db.Integer, nullable=False, default=40)
    base_fare_per_km = db.Column(db.Float, nullable=False, default=1.0)


class Booking(db.Model):
    __tablename__ = "bookings"
    __table_args__ = (
        db.Index(
            "idx_booking_train_date_class", "train_id", "journey_date", "travel_class"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    pnr = db.Column(db.String(15), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    train_id = db.Column(db.Integer, db.ForeignKey("trains.id"), nullable=False)
    from_station_id = db.Column(
        db.Integer, db.ForeignKey("stations.id"), nullable=False
    )
    to_station_id = db.Column(
        db.Integer, db.ForeignKey("stations.id"), nullable=False
    )
    journey_date = db.Column(db.Date, nullable=False)
    travel_class = db.Column(db.String(10), nullable=False)
    quota = db.Column(db.String(10), nullable=False, default="GN")
    total_fare = db.Column(db.Float, nullable=False, default=0.0)
    booking_time = db.Column(db.DateTime, nullable=False, default=utcnow_naive)
    status = db.Column(db.String(30), nullable=False, default="BOOKED")
    chart_prepared = db.Column(db.Boolean, nullable=False, default=False)
    is_archived = db.Column(db.Boolean, nullable=False, default=False)
    archived_at = db.Column(db.DateTime, nullable=True)
    booking_channel = db.Column(db.String(30), nullable=False, default="WEB")
    payment_method = db.Column(db.String(30), nullable=False, default="UPI")
    gateway_fee = db.Column(db.Float, nullable=False, default=0.0)
    vikalp_opted = db.Column(db.Boolean, nullable=False, default=False)
    vikalp_transferred_from_pnr = db.Column(db.String(15), nullable=True)
    travel_insurance_opted = db.Column(db.Boolean, nullable=False, default=False)
    insurance_premium = db.Column(db.Float, nullable=False, default=0.0)

    from_station = db.relationship("Station", foreign_keys=[from_station_id])
    to_station = db.relationship("Station", foreign_keys=[to_station_id])
    passengers = db.relationship(
        "Passenger",
        backref="booking",
        cascade="all, delete-orphan",
        order_by="Passenger.id",
    )
    vikalp_selections = db.relationship(
        "VikalpSelection", backref="booking", cascade="all, delete-orphan"
    )
    insurance_policy = db.relationship(
        "InsurancePolicy",
        backref="booking",
        uselist=False,
        cascade="all, delete-orphan",
    )


class Passenger(db.Model):
    __tablename__ = "passengers"
    __table_args__ = (
        db.Index("idx_passenger_status_cancelled", "current_status", "is_cancelled"),
    )

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(15), nullable=False)
    berth_preference = db.Column(db.String(30), nullable=False, default="No Preference")
    booking_status = db.Column(db.String(30), nullable=False)
    current_status = db.Column(db.String(30), nullable=False)
    coach_no = db.Column(db.String(10), nullable=True)
    seat_no = db.Column(db.Integer, nullable=True)
    berth_type = db.Column(db.String(30), nullable=True)
    rac_wl_number = db.Column(db.Integer, nullable=True)
    is_cancelled = db.Column(db.Boolean, nullable=False, default=False)
    refund_amount = db.Column(db.Float, nullable=False, default=0.0)
    cancelled_at = db.Column(db.DateTime, nullable=True)


class ChartLog(db.Model):
    __tablename__ = "chart_logs"
    __table_args__ = (
        db.Index("idx_chart_train_date", "train_id", "journey_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    train_id = db.Column(db.Integer, db.ForeignKey("trains.id"), nullable=False)
    journey_date = db.Column(db.Date, nullable=False)
    prepared_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)
    total_passengers = db.Column(db.Integer, nullable=False, default=0)
    cnf_count = db.Column(db.Integer, nullable=False, default=0)
    rac_count = db.Column(db.Integer, nullable=False, default=0)
    wl_count = db.Column(db.Integer, nullable=False, default=0)
    auto_cancelled_wl_count = db.Column(db.Integer, nullable=False, default=0)


class Language(db.Model):
    __tablename__ = "languages"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False)
    name = db.Column(db.String(60), nullable=False)
    native_name = db.Column(db.String(80), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)

    translations = db.relationship(
        "UiTranslation", backref="language", cascade="all, delete-orphan"
    )


class UiTranslation(db.Model):
    __tablename__ = "ui_translations"
    __table_args__ = (
        db.UniqueConstraint("language_code", "trans_key", name="_lang_key_uc"),
    )

    id = db.Column(db.Integer, primary_key=True)
    language_code = db.Column(
        db.String(10), db.ForeignKey("languages.code"), nullable=False
    )
    trans_key = db.Column(db.String(120), nullable=False)
    trans_value = db.Column(db.Text, nullable=False)


class VikalpSelection(db.Model):
    __tablename__ = "vikalp_selections"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=False)
    alternate_train_id = db.Column(
        db.Integer, db.ForeignKey("trains.id"), nullable=False
    )
    alternate_journey_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="OPTED")
    transferred_pnr = db.Column(db.String(15), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)

    alternate_train = db.relationship("Train", foreign_keys=[alternate_train_id])


class MasterPassenger(db.Model):
    __tablename__ = "master_passengers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(15), nullable=False)
    berth_preference = db.Column(db.String(30), nullable=False, default="No Preference")
    food_preference = db.Column(db.String(30), nullable=True, default="Veg")
    id_card_type = db.Column(db.String(40), nullable=True)
    id_card_number = db.Column(db.String(60), nullable=True)
    is_senior_citizen = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)


class Wallet(db.Model):
    __tablename__ = "wallets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False
    )
    ewallet_id = db.Column(db.String(30), unique=True, nullable=False)
    balance = db.Column(db.Float, nullable=False, default=0.0)
    is_verified = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive
    )

    transactions = db.relationship(
        "WalletTransaction",
        backref="wallet",
        cascade="all, delete-orphan",
        order_by="WalletTransaction.created_at.desc()",
    )


class WalletTransaction(db.Model):
    __tablename__ = "wallet_transactions"

    id = db.Column(db.Integer, primary_key=True)
    wallet_id = db.Column(db.Integer, db.ForeignKey("wallets.id"), nullable=False)
    tx_ref = db.Column(db.String(40), unique=True, nullable=False)
    tx_type = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(255), nullable=False)
    reference_pnr = db.Column(db.String(15), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)


class AutopayMandate(db.Model):
    __tablename__ = "autopay_mandates"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    mandate_ref = db.Column(db.String(40), unique=True, nullable=False)
    upi_id = db.Column(db.String(100), nullable=False)
    bank_name = db.Column(db.String(100), nullable=False)
    max_limit = db.Column(db.Float, nullable=False, default=15000.0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)


class InsurancePolicy(db.Model):
    __tablename__ = "insurance_policies"

    id = db.Column(db.Integer, primary_key=True)
    policy_number = db.Column(db.String(40), unique=True, nullable=False)
    booking_id = db.Column(
        db.Integer, db.ForeignKey("bookings.id"), unique=True, nullable=False
    )
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    provider_name = db.Column(
        db.String(120), nullable=False, default="Liberty / SBI General Travel Guard"
    )
    sum_insured = db.Column(db.Float, nullable=False, default=1000000.0)
    premium_amount = db.Column(db.Float, nullable=False, default=0.45)
    insured_passengers_count = db.Column(db.Integer, nullable=False, default=1)
    nominee_name = db.Column(db.String(120), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="ACTIVE")
    issued_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)


class AssistantLog(db.Model):
    __tablename__ = "assistant_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    session_token = db.Column(db.String(64), nullable=False, index=True)
    user_message = db.Column(db.Text, nullable=False)
    bot_reply = db.Column(db.Text, nullable=False)
    detected_intent = db.Column(db.String(40), nullable=False)
    action_payload = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)
