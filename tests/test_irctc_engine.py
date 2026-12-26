import os
import time
import unittest
from datetime import datetime, time as dt_time, timedelta
from urllib.parse import urlparse, urlunparse

# Ensure test module never accidentally mutates defaultdb during import
os.environ["DISABLE_AUTO_CHART"] = "1"
os.environ["DB_NAME"] = "trainapp_test"

from config import (
    build_engine_options,
    ensure_database_exists,
    load_environment,
    normalize_postgres_uri,
    resolve_database_uri,
)

load_environment()
_base_uri = resolve_database_uri()
_parsed = urlparse(_base_uri)
TEST_DB_URI = urlunparse(_parsed._replace(path="/trainapp_test"))
os.environ["DATABASE_URL"] = TEST_DB_URI
os.environ["DB_NAME"] = "trainapp_test"

from app import create_app
from models import (
    AssistantLog,
    AutopayMandate,
    Booking,
    ChartLog,
    CoachQuotaConfig,
    Language,
    MasterPassenger,
    RouteStation,
    Station,
    Train,
    User,
    VikalpSelection,
    Wallet,
    db,
    utcnow_naive,
)
from seed_data import seed_all
from services.booking_service import (
    archive_or_purge_old_transactions,
    book_ticket,
    calculate_fare,
    get_chart_vacancies,
    get_class_availability,
    get_ist_now,
    search_trains,
    validate_advance_reservation_period,
    validate_quota_rules,
)
from services.cancellation_service import cancel_passengers
from services.chart_service import (
    check_and_auto_prepare_charts,
    prepare_reservation_chart,
)
from services.ticket_service import get_coach_bay_matrix


class TestIRCTCEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_database_exists(TEST_DB_URI)
        cls.app = create_app(
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": TEST_DB_URI,
                "SQLALCHEMY_ENGINE_OPTIONS": build_engine_options(),
                "SECRET_KEY": "test-irctc-secret",
            }
        )
        with cls.app.app_context():
            assert db.engine.url.database == "trainapp_test", (
                f"Expected trainapp_test, got {db.engine.url.database}"
            )
            db.drop_all()
            db.create_all()
            seed_all(reset=False)

    def setUp(self):
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        self.ctx.pop()

    def _login(self, username, password):
        return self.client.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )

    def test_01_render_config_and_postgres_uri_normalization(self):
        norm = normalize_postgres_uri("postgres://user:pass@host.example.com:26919/defaultdb")
        self.assertTrue(norm.startswith("postgresql://"))
        self.assertIn("sslmode=require", norm)

        norm_verify = normalize_postgres_uri(
            "postgres://user:pass@db.neon.tech/neondb?sslmode=verify-full&channel_binding=require"
        )
        self.assertTrue(norm_verify.startswith("postgresql://"))
        self.assertIn("sslmode=verify-full", norm_verify)
        self.assertIn("channel_binding=require", norm_verify)

        opts = build_engine_options({})
        self.assertTrue(opts["pool_use_lifo"])
        self.assertTrue(opts["pool_pre_ping"])
        self.assertEqual(opts["pool_size"], 4)
        self.assertEqual(opts["connect_args"]["sslmode"], "require")

        opts_url_ssl = build_engine_options(
            {"DATABASE_URL": "postgresql://u:p@host.example.com:5432/appdb?sslmode=disable"}
        )
        self.assertEqual(opts_url_ssl["connect_args"]["sslmode"], "disable")

        opts_env_ssl = build_engine_options(
            {
                "DATABASE_URL": "postgresql://u:p@host.example.com:5432/appdb",
                "DB_SSLMODE": "verify-ca",
            }
        )
        self.assertEqual(opts_env_ssl["connect_args"]["sslmode"], "verify-ca")

        resolved_env_ssl = resolve_database_uri(
            {
                "DATABASE_URL": "postgres://u:p@host.example.com:5432/appdb",
                "DB_SSLMODE": "verify-ca",
            }
        )
        self.assertIn("sslmode=verify-ca", resolved_env_ssl)

        with self.assertRaises(RuntimeError):
            resolve_database_uri({"DATABASE_URL": "sqlite:///local.db"})
        with self.assertRaises(RuntimeError):
            resolve_database_uri({"DATABASE_URL": "mysql://user:pass@host/db"})

    def test_02_health_endpoint_returns_connected_postgres(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["database"], "connected")
        self.assertEqual(data["version"], "2.12.2")

    def test_03_intermediate_station_search_ndls_to_cnb_and_cnb_to_pryj(self):
        # Verify South Corridor intermediate search (QLN -> ERS, ERS -> CBE)
        tomorrow = get_ist_now().date() + timedelta(days=1)
        res_kerala = search_trains("QLN", "ERS", tomorrow, "GN")
        self.assertGreaterEqual(len(res_kerala["results"]), 2)
        for item in res_kerala["results"]:
            self.assertGreater(item["distance_km"], 0)
            self.assertTrue(item["duration_str"])

        # Also test NDLS -> CNB -> PRYJ intermediate segment matching
        ndls = Station(code="NDLS", name="New Delhi", city="New Delhi", state="Delhi")
        cnb = Station(code="CNB", name="Kanpur Central", city="Kanpur", state="Uttar Pradesh")
        pryj = Station(code="PRYJ", name="Prayagraj Junction", city="Prayagraj", state="Uttar Pradesh")
        db.session.add_all([ndls, cnb, pryj])
        db.session.flush()

        tr = Train(
            train_number="12418",
            name="Prayagraj Express",
            source_station_id=ndls.id,
            destination_station_id=pryj.id,
            operating_days="Daily",
            is_active=True,
        )
        db.session.add(tr)
        db.session.flush()
        db.session.add_all(
            [
                RouteStation(train_id=tr.id, station_id=ndls.id, stop_number=1, distance_km=0.0, arrival_time="--:--", departure_time="22:10", day_number=1),
                RouteStation(train_id=tr.id, station_id=cnb.id, stop_number=2, distance_km=440.0, arrival_time="04:10", departure_time="04:15", day_number=2),
                RouteStation(train_id=tr.id, station_id=pryj.id, stop_number=3, distance_km=634.0, arrival_time="07:00", departure_time="--:--", day_number=2),
            ]
        )
        db.session.add(CoachQuotaConfig(train_id=tr.id, travel_class="3A", total_cnf_seats=48, total_rac_seats=8, total_wl_seats=12, base_fare_per_km=1.8))
        db.session.commit()

        s1 = search_trains("NDLS", "CNB", tomorrow, "GN")
        self.assertEqual(len(s1["results"]), 1)
        self.assertEqual(s1["results"][0]["distance_km"], 440.0)

        s2 = search_trains("CNB", "PRYJ", tomorrow, "GN")
        self.assertEqual(len(s2["results"]), 1)
        self.assertEqual(s2["results"][0]["distance_km"], 194.0)

    def test_04_five_south_corridor_search_pairs(self):
        tomorrow = get_ist_now().date() + timedelta(days=1)
        pairs = [
            ("TVC", "MAS", "12624"),
            ("TVC", "SBC", "16316"),
            ("MAQ", "TVC", "16603"),
            ("ERS", "MAS", "12624"),
            ("CBE", "SBC", "16316"),
        ]
        for src, dst, expected_train in pairs:
            res = search_trains(src, dst, tomorrow, "GN")
            nums = [r["train"].train_number for r in res["results"]]
            self.assertIn(expected_train, nums, f"Missing {expected_train} for {src}->{dst}")

    def test_05_booking_arp_max_30_days_allowed_and_day_31_blocked(self):
        today = get_ist_now().date()
        ok0, _ = validate_advance_reservation_period(today, today=today)
        ok30, _ = validate_advance_reservation_period(today + timedelta(days=30), today=today)
        bad31, msg31 = validate_advance_reservation_period(today + timedelta(days=31), today=today)
        bad_past, msg_past = validate_advance_reservation_period(today - timedelta(days=1), today=today)

        self.assertTrue(ok0)
        self.assertTrue(ok30)
        self.assertFalse(bad31)
        self.assertIn("30 days", msg31)
        self.assertFalse(bad_past)
        self.assertIn("past", msg_past.lower())

    def test_06_tatkal_10am_and_tomorrow_enforcement(self):
        tr = Train.query.filter_by(train_number="12624").first()
        today = get_ist_now().date()
        tomorrow = today + timedelta(days=1)

        early_now = datetime.combine(today, dt_time(9, 45))
        ok_early, msg_early = validate_quota_rules(tr.id, tomorrow, "TQ", now=early_now)
        self.assertFalse(ok_early)
        self.assertIn("10:00 AM", msg_early)

        open_now = datetime.combine(today, dt_time(10, 5))
        ok_open, _ = validate_quota_rules(tr.id, tomorrow, "TQ", now=open_now)
        self.assertTrue(ok_open)

        ok_day3, msg_day3 = validate_quota_rules(tr.id, today + timedelta(days=3), "TQ", now=open_now)
        self.assertFalse(ok_day3)
        self.assertIn("tomorrow", msg_day3.lower())

    def test_07_quota_70_general_30_tatkal_split(self):
        tr = Train.query.filter_by(train_number="12624").first()
        cfg = CoachQuotaConfig.query.filter_by(train_id=tr.id, travel_class="1A").first()
        tomorrow = get_ist_now().date() + timedelta(days=1)
        gn_avail = get_class_availability(tr.id, tomorrow, cfg, quota="GN")
        tq_avail = get_class_availability(tr.id, tomorrow, cfg, quota="TQ")

        self.assertEqual(gn_avail["total_cnf"], 12)
        self.assertEqual(tq_avail["tatkal_cnf"], 4)  # round(12 * 0.30) = 4
        self.assertEqual(gn_avail["general_cnf"], 8)  # 12 - 4 = 8

    def test_08_premium_tatkal_dynamic_fare_multiplier(self):
        gn_fare = calculate_fare(500.0, "3A", quota="GN")
        pt_fare = calculate_fare(500.0, "3A", quota="PT", cnf_count=5, total_cnf=10)
        self.assertGreater(pt_fare["per_passenger"], gn_fare["per_passenger"])
        self.assertEqual(pt_fare["surge_factor"], 1.75)
        self.assertEqual(pt_fare["gst"], round(pt_fare["subtotal"] * 0.05, 2))

    def test_09_current_booking_post_chart_enforcement(self):
        tr = Train.query.filter_by(train_number="16316").first()
        future_day = get_ist_now().date() + timedelta(days=12)

        ok_pre, msg_pre = validate_quota_rules(tr.id, future_day, "CB")
        self.assertFalse(ok_pre)
        self.assertIn("chart", msg_pre.lower())

        prepare_reservation_chart(tr.id, future_day)
        ok_post, _ = validate_quota_rules(tr.id, future_day, "CB")
        self.assertTrue(ok_post)

    def test_10_cnf_to_rac_to_wl_waterfall_progression(self):
        tr = Train.query.filter_by(train_number="16603").first()
        tvc = Station.query.filter_by(code="TVC").first()
        maq = Station.query.filter_by(code="MAQ").first()
        user = User.query.filter_by(username="passenger").first()

        # Configure small class 2S for crisp waterfall verification
        cfg = CoachQuotaConfig(
            train_id=tr.id,
            travel_class="2S",
            total_cnf_seats=3,  # round(3*0.30)=1 TQ, 2 GN
            total_rac_seats=1,
            total_wl_seats=2,
            base_fare_per_km=0.6,
        )
        db.session.add(cfg)
        db.session.commit()

        jdate = get_ist_now().date() + timedelta(days=14)
        b = book_ticket(
            user_id=user.id,
            train_id=tr.id,
            from_station_id=maq.id,
            to_station_id=tvc.id,
            journey_date=jdate,
            travel_class="2S",
            quota="GN",
            passengers_data=[
                {"name": "P1", "age": 25, "gender": "Male"},
                {"name": "P2", "age": 26, "gender": "Female"},
                {"name": "P3", "age": 27, "gender": "Male"},
                {"name": "P4", "age": 28, "gender": "Female"},
            ],
            payment_method="UPI",
        )
        statuses = [p.current_status for p in b.passengers]
        self.assertEqual(statuses, ["CNF", "CNF", "RAC", "WL"])

    def test_11_senior_citizen_auto_lower_berth_priority(self):
        tr = Train.query.filter_by(train_number="12624").first()
        tvc = Station.query.filter_by(code="TVC").first()
        mas = Station.query.filter_by(code="MAS").first()
        user = User.query.filter_by(username="anand").first()
        jdate = get_ist_now().date() + timedelta(days=15)

        b = book_ticket(
            user_id=user.id,
            train_id=tr.id,
            from_station_id=tvc.id,
            to_station_id=mas.id,
            journey_date=jdate,
            travel_class="3A",
            quota="GN",
            passengers_data=[
                {"name": "Senior Citizen Test", "age": 68, "gender": "Male", "berth_preference": "No Preference"}
            ],
            payment_method="UPI",
        )
        self.assertEqual(b.passengers[0].berth_type, "Lower")

    def test_12_partial_cancellation_refund_and_rac_wl_cascade_promotion(self):
        tr = Train.query.filter_by(train_number="16316").first()
        tvc = Station.query.filter_by(code="TVC").first()
        sbc = Station.query.filter_by(code="SBC").first()
        user = User.query.filter_by(username="karthik").first()

        cfg = CoachQuotaConfig(
            train_id=tr.id,
            travel_class="CC",
            total_cnf_seats=3,  # 2 GN, 1 TQ
            total_rac_seats=1,
            total_wl_seats=2,
            base_fare_per_km=1.5,
        )
        db.session.add(cfg)
        db.session.commit()

        jdate = get_ist_now().date() + timedelta(days=16)
        b_cnf = book_ticket(
            user_id=user.id,
            train_id=tr.id,
            from_station_id=tvc.id,
            to_station_id=sbc.id,
            journey_date=jdate,
            travel_class="CC",
            quota="GN",
            passengers_data=[
                {"name": "C1", "age": 30, "gender": "Male"},
                {"name": "C2", "age": 31, "gender": "Female"},
            ],
            payment_method="EWALLET",
        )
        b_wait = book_ticket(
            user_id=user.id,
            train_id=tr.id,
            from_station_id=tvc.id,
            to_station_id=sbc.id,
            journey_date=jdate,
            travel_class="CC",
            quota="GN",
            passengers_data=[
                {"name": "R1", "age": 32, "gender": "Male"},
                {"name": "W1", "age": 33, "gender": "Female"},
            ],
            payment_method="UPI",
        )

        wallet_before = Wallet.query.filter_by(user_id=user.id).first().balance
        res = cancel_passengers(b_cnf.id, [b_cnf.passengers[0].id])
        self.assertEqual(res["booking_status"], "PARTIALLY_CANCELLED")
        self.assertGreater(res["total_refund"], 0)
        self.assertEqual(res["promoted_rac_to_cnf"], 1)
        self.assertEqual(res["promoted_wl_to_rac"], 1)

        wallet_after = Wallet.query.filter_by(user_id=user.id).first().balance
        self.assertGreater(wallet_after, wallet_before)

        db.session.refresh(b_wait)
        self.assertEqual(b_wait.passengers[0].current_status, "CNF")
        self.assertEqual(b_wait.passengers[1].current_status, "RAC")

    def test_13_vikalp_alternate_train_auto_shift_on_chart_preparation(self):
        b49 = Booking.query.filter_by(pnr="4599000001").first()
        self.assertIsNotNone(b49)
        self.assertEqual(b49.passengers[0].current_status, "WL")

        prepare_reservation_chart(b49.train_id, b49.journey_date)
        db.session.refresh(b49)
        self.assertEqual(b49.status, "VIKALP_SHIFTED")
        self.assertEqual(b49.passengers[0].current_status, "VIKALP_SHIFTED")

        sel = VikalpSelection.query.filter_by(booking_id=b49.id).first()
        self.assertEqual(sel.status, "TRANSFERRED")
        shifted_booking = Booking.query.filter_by(pnr=sel.transferred_pnr).first()
        self.assertIsNotNone(shifted_booking)
        self.assertEqual(shifted_booking.total_fare, 0.0)
        self.assertEqual(shifted_booking.passengers[0].current_status, "CNF")

    def test_14_manual_chart_preparation_auto_refunds_unshifted_wl(self):
        tr = Train.query.filter_by(train_number="12624").first()
        tvc = Station.query.filter_by(code="TVC").first()
        mas = Station.query.filter_by(code="MAS").first()
        user = User.query.filter_by(username="priya").first()

        cfg = CoachQuotaConfig(
            train_id=tr.id,
            travel_class="CC",
            total_cnf_seats=2,  # 1 GN, 1 TQ
            total_rac_seats=0,
            total_wl_seats=2,
            base_fare_per_km=1.5,
        )
        db.session.add(cfg)
        db.session.commit()

        jdate = get_ist_now().date() + timedelta(days=17)
        b = book_ticket(
            user_id=user.id,
            train_id=tr.id,
            from_station_id=tvc.id,
            to_station_id=mas.id,
            journey_date=jdate,
            travel_class="CC",
            quota="GN",
            passengers_data=[
                {"name": "Confirmed Pax", "age": 30, "gender": "Male"},
                {"name": "Waitlist Pax", "age": 29, "gender": "Female"},
            ],
            payment_method="EWALLET",
        )
        bal_before = Wallet.query.filter_by(user_id=user.id).first().balance
        cl = prepare_reservation_chart(tr.id, jdate)
        self.assertEqual(cl.auto_cancelled_wl_count, 1)

        db.session.refresh(b)
        self.assertEqual(b.passengers[1].current_status, "AUTO_CANCELLED_WL")
        bal_after = Wallet.query.filter_by(user_id=user.id).first().balance
        self.assertGreater(bal_after, bal_before)

    def test_15_auto_chart_8_hours_before_departure(self):
        tr1 = Train.query.filter_by(train_number="12624").first()  # 15:00
        tr2 = Train.query.filter_by(train_number="16603").first()  # 17:40
        target_day = get_ist_now().date() + timedelta(days=20)
        sim_now = datetime.combine(target_day, dt_time(8, 0))  # 15:00 is +7h (inside 8h), 17:40 is +9.67h (outside 8h)

        # Ensure neither charted yet
        ChartLog.query.filter_by(journey_date=target_day).delete()
        db.session.commit()

        # Check check_and_auto_prepare_charts at sim_now for target_day
        prepared = check_and_auto_prepare_charts(hours_before=8, now=sim_now)
        prepared_on_target = {
            cl.train.train_number for cl in prepared if cl.journey_date == target_day
        }
        self.assertIn(tr1.train_number, prepared_on_target)
        self.assertNotIn(tr2.train_number, prepared_on_target)

    def test_16_chart_vacancy_seat_selection_and_lower_berth_filter(self):
        tr = Train.query.filter_by(train_number="12624").first()
        tvc = Station.query.filter_by(code="TVC").first()
        mas = Station.query.filter_by(code="MAS").first()
        user = User.query.filter_by(username="suresh").first()
        jdate = get_ist_now().date() + timedelta(days=19)

        vac_all = get_chart_vacancies(tr.id, jdate, "3A", only_lower=False)
        vac_low = get_chart_vacancies(tr.id, jdate, "3A", only_lower=True)
        self.assertGreater(vac_all["total_vacant"], vac_low["total_vacant"])
        self.assertTrue(
            all(s["berth_type"] in ("Lower", "Side Lower", "Window") for s in vac_low["vacant_seats"])
        )

        chosen_seat = 4
        b = book_ticket(
            user_id=user.id,
            train_id=tr.id,
            from_station_id=tvc.id,
            to_station_id=mas.id,
            journey_date=jdate,
            travel_class="3A",
            quota="GN",
            passengers_data=[
                {"name": "Exact Seat Pax", "age": 28, "gender": "Male", "preferred_seat_no": chosen_seat}
            ],
            payment_method="UPI",
        )
        self.assertEqual(b.passengers[0].seat_no, chosen_seat)

    def test_17_optional_travel_insurance_10l_policy(self):
        tr = Train.query.filter_by(train_number="12624").first()
        tvc = Station.query.filter_by(code="TVC").first()
        mas = Station.query.filter_by(code="MAS").first()
        user = User.query.filter_by(username="divya").first()
        jdate = get_ist_now().date() + timedelta(days=21)

        b = book_ticket(
            user_id=user.id,
            train_id=tr.id,
            from_station_id=tvc.id,
            to_station_id=mas.id,
            journey_date=jdate,
            travel_class="3A",
            quota="GN",
            passengers_data=[
                {"name": "Insured 1", "age": 29, "gender": "Female"},
                {"name": "Insured 2", "age": 32, "gender": "Male"},
            ],
            travel_insurance_opted=True,
            nominee_name="Ramesh K",
            payment_method="UPI",
        )
        self.assertEqual(b.insurance_premium, 0.90)
        self.assertIsNotNone(b.insurance_policy)
        self.assertEqual(b.insurance_policy.sum_insured, 1000000.0)
        self.assertEqual(b.insurance_policy.status, "ACTIVE")

        cancel_passengers(b.id, [p.id for p in b.passengers])
        db.session.refresh(b.insurance_policy)
        self.assertEqual(b.insurance_policy.status, "CANCELLED")

    def test_18_ewallet_topup_zero_gateway_fee_and_debit_refund(self):
        self._login("venkat", "user123")
        user = User.query.filter_by(username="venkat").first()
        bal_start = user.wallet.balance
        resp = self.client.post(
            "/wallet",
            data={"action": "topup", "amount": "1500"},
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        db.session.refresh(user.wallet)
        self.assertEqual(user.wallet.balance, bal_start + 1500.0)

        tr = Train.query.filter_by(train_number="16603").first()
        maq = Station.query.filter_by(code="MAQ").first()
        tvc = Station.query.filter_by(code="TVC").first()
        jdate = get_ist_now().date() + timedelta(days=22)

        b_ew = book_ticket(
            user_id=user.id,
            train_id=tr.id,
            from_station_id=maq.id,
            to_station_id=tvc.id,
            journey_date=jdate,
            travel_class="SL",
            quota="GN",
            passengers_data=[{"name": "Wallet Pax", "age": 35, "gender": "Male"}],
            payment_method="EWALLET",
        )
        b_card = book_ticket(
            user_id=user.id,
            train_id=tr.id,
            from_station_id=maq.id,
            to_station_id=tvc.id,
            journey_date=jdate,
            travel_class="SL",
            quota="GN",
            passengers_data=[{"name": "Card Pax", "age": 36, "gender": "Female"}],
            payment_method="CARD",
        )
        self.assertEqual(b_ew.gateway_fee, 0.0)
        self.assertEqual(b_card.gateway_fee, 17.70)

    def test_19_upi_autopay_mandate_limit_and_toggle(self):
        self._login("meena", "user123")
        user = User.query.filter_by(username="meena").first()
        self.client.post(
            "/wallet",
            data={
                "action": "add_mandate",
                "upi_id": "meena.test@okicici",
                "bank_name": "ICICI Bank",
                "max_limit": "500",
            },
            follow_redirects=True,
        )
        mandate = AutopayMandate.query.filter_by(
            user_id=user.id, upi_id="meena.test@okicici"
        ).first()
        self.assertIsNotNone(mandate)
        self.assertTrue(mandate.is_active)

        tr = Train.query.filter_by(train_number="12624").first()
        tvc = Station.query.filter_by(code="TVC").first()
        mas = Station.query.filter_by(code="MAS").first()
        with self.assertRaises(ValueError):
            book_ticket(
                user_id=user.id,
                train_id=tr.id,
                from_station_id=tvc.id,
                to_station_id=mas.id,
                journey_date=get_ist_now().date() + timedelta(days=23),
                travel_class="2A",
                quota="GN",
                passengers_data=[{"name": "Meena", "age": 30, "gender": "Female"}],
                payment_method="UPI_AUTOPAY",
                mandate_id=mandate.id,
            )

        self.client.post(
            "/wallet",
            data={"action": "toggle_mandate", "mandate_id": str(mandate.id)},
        )
        db.session.refresh(mandate)
        self.assertFalse(mandate.is_active)

    def test_20_master_passenger_list_crud_and_senior_flag(self):
        self._login("lakshmi", "user123")
        user = User.query.filter_by(username="lakshmi").first()
        self.client.post(
            "/master-passengers",
            data={
                "action": "add",
                "name": "Grandfather Nair",
                "age": "72",
                "gender": "Male",
                "berth_preference": "Lower",
            },
            follow_redirects=True,
        )
        mp = MasterPassenger.query.filter_by(
            user_id=user.id, name="Grandfather Nair"
        ).first()
        self.assertIsNotNone(mp)
        self.assertTrue(mp.is_senior_citizen)

        self.client.post(
            "/master-passengers",
            data={"action": "delete", "mp_id": str(mp.id)},
        )
        self.assertIsNone(db.session.get(MasterPassenger, mp.id))

    def test_21_multilingual_12_languages_and_rail_connect_ui(self):
        self.assertEqual(Language.query.filter_by(is_active=True).count(), 12)
        self._login("passenger", "user123")
        resp_lang = self.client.get("/set-language/hi", follow_redirects=False)
        self.assertEqual(resp_lang.status_code, 302)

        user = User.query.filter_by(username="passenger").first()
        self.assertEqual(user.preferred_language, "hi")

        resp_rc = self.client.get("/rail-connect")
        self.assertEqual(resp_rc.status_code, 200)
        self.assertIn("IRCTC Rail Connect", resp_rc.get_data(as_text=True))

    def test_22_ask_disha_2_0_nlp_pnr_train_wallet_refund_intents(self):
        self._login("anand", "user123")
        for msg, expected_intent in [
            ("Check status of PNR 4510000001", "PNR_CHECK"),
            ("trains from TVC to MAS", "TRAIN_SEARCH"),
            ("what is my wallet balance", "WALLET_CHECK"),
            ("track my cancellation refund", "REFUND_TRACK"),
        ]:
            resp = self.client.post(
                "/api/ask-disha/chat", json={"message": msg}
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertEqual(data["intent"], expected_intent)

        self.assertGreaterEqual(AssistantLog.query.count(), 4)

    def test_23_five_day_retention_archive_and_purge_lifecycle(self):
        user = User.query.filter_by(username="passenger").first()
        tr = Train.query.filter_by(train_number="16316").first()
        tvc = Station.query.filter_by(code="TVC").first()
        sbc = Station.query.filter_by(code="SBC").first()

        old_booking = Booking(
            pnr="2999888777",
            user_id=user.id,
            train_id=tr.id,
            from_station_id=tvc.id,
            to_station_id=sbc.id,
            journey_date=get_ist_now().date() + timedelta(days=1),
            travel_class="SL",
            quota="GN",
            total_fare=845.0,
            booking_time=utcnow_naive() - timedelta(days=7),
            status="BOOKED",
            is_archived=False,
        )
        db.session.add(old_booking)
        db.session.commit()
        old_id = old_booking.id

        res_arch = archive_or_purge_old_transactions(retention_days=5, purge=False)
        self.assertGreaterEqual(res_arch["archived"], 1)
        db.session.refresh(old_booking)
        self.assertTrue(old_booking.is_archived)

        res_purge = archive_or_purge_old_transactions(retention_days=5, purge=True)
        self.assertGreaterEqual(res_purge["purged"], 1)
        self.assertIsNone(db.session.get(Booking, old_id))

    def test_24_five_minute_inactivity_session_timeout(self):
        self._login("passenger", "user123")
        with self.client.session_transaction() as sess:
            sess["last_activity"] = time.time() - 310.0

        resp = self.client.get("/my-bookings", follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("reason=timeout", resp.headers["Location"])
        with self.client.session_transaction() as sess:
            self.assertIsNone(sess.get("user_id"))

    def test_25_admin_operations_only_rbac_no_booking(self):
        # Passenger cannot access admin routes
        self._login("passenger", "user123")
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.client.get("/logout")

        # Admin can access /admin/* and is blocked from passenger booking/wallet routes
        self._login("Admin", "admin@123")
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/admin/policies").status_code, 200)

        tr = Train.query.first()
        for blocked_path in (f"/book/{tr.id}", "/payment", "/wallet", "/master-passengers"):
            r = self.client.get(blocked_path, follow_redirects=False)
            self.assertEqual(r.status_code, 302)
            self.assertIn("/admin/dashboard", r.headers["Location"])

    def test_26_removed_non_train_routes_return_404(self):
        legacy_routes = [
            "/catering",
            "/retiring-room",
            "/hotels",
            "/flights",
            "/bus",
            "/tour-packages",
            "/rail-madad",
            "/loyalty",
        ]
        for path in legacy_routes:
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_27_flask_cli_commands_and_coach_bay_matrix(self):
        bay_3a = get_coach_bay_matrix("3A", 1, "B1")
        self.assertEqual(bay_3a["bay_size"], 8)
        self.assertTrue(bay_3a["seats"][0]["is_passenger"])

        bay_2a = get_coach_bay_matrix("2A", 2, "A1")
        self.assertEqual(bay_2a["bay_size"], 6)
        self.assertTrue(bay_2a["seats"][1]["is_passenger"])

        bay_cc = get_coach_bay_matrix("CC", 5, "C1")
        self.assertEqual(bay_cc["bay_size"], 5)
        self.assertTrue(bay_cc["seats"][4]["is_passenger"])

        runner = self.app.test_cli_runner()
        r1 = runner.invoke(args=["auto-chart", "--hours", "8"])
        self.assertEqual(r1.exit_code, 0)
        r2 = runner.invoke(args=["archive-transactions", "--days", "5"])
        self.assertEqual(r2.exit_code, 0)
        r3 = runner.invoke(args=["delete-old-history", "--days", "5"])
        self.assertEqual(r3.exit_code, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
