import os
import unittest
from datetime import date, datetime, timedelta, time
from urllib.parse import urlparse
import mysql.connector

from config import Config
from app import create_app
from models import (
    db, User, Station, Train, RouteStation, CoachQuotaConfig, Booking, Passenger, ChartLog,
    Language, UiTranslation, VikalpSelection, MasterPassenger, Wallet, WalletTransaction,
    AutopayMandate, InsurancePolicy, AssistantLog, CateringOutlet, MenuItem, CateringOrder,
    StationFacility, FacilityBooking, TransportService, MultimodalBooking, Hotel, HotelBooking,
    TourPackage, TourBooking, CreditCardProduct, UserLoyaltyAccount, RailMadadComplaint, utcnow
)
from services.booking_service import (
    search_trains, get_class_availability, calculate_fare, book_ticket,
    get_chart_vacancies, find_alternate_trains_for_route
)
from services.cancellation_service import cancel_passengers, promote_rac_and_wl
from services.chart_service import prepare_reservation_chart, opt_in_vikalp_for_booking
from services.ticket_service import get_coach_bay_matrix, get_ticket_summary
from services.i18n_service import clear_i18n_cache
from seed_ecosystem import seed_ecosystem_data


def _get_mysql_test_uri():
    """
    Build an isolated MySQL test database URI (never touching production TrainApp).
    Reads connection settings from Config / environment variables.
    """
    explicit = os.getenv('TEST_DATABASE_URL')
    if explicit:
        return explicit

    host = Config.MYSQL_HOST
    user = Config.MYSQL_USER
    password = Config.MYSQL_PASSWORD
    port = int(Config.MYSQL_PORT or 3306)
    prod_db = Config.MYSQL_DATABASE
    test_db = os.getenv('TEST_MYSQL_DATABASE', f"{prod_db or 'TrainApp'}_test")

    if test_db == prod_db:
        test_db = f"{prod_db}_test"

    conn = mysql.connector.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        ssl_disabled=Config.MYSQL_SSL_DISABLED
    )
    cursor = conn.cursor()
    cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{test_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    conn.commit()
    cursor.close()
    conn.close()

    ssl_param = 'True' if Config.MYSQL_SSL_DISABLED else 'False'
    return f"mysql+mysqlconnector://{user}:{password}@{host}:{port}/{test_db}?ssl_disabled={ssl_param}"


class TestIRCTCEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['DISABLE_AUTO_CHART'] = '1'
        os.environ['AUTO_SEED'] = '0'
        cls.test_db_uri = _get_mysql_test_uri()
        cls.app = create_app(test_config={
            'SQLALCHEMY_DATABASE_URI': cls.test_db_uri,
            'TESTING': True,
            'WTF_CSRF_ENABLED': False
        })
        cls.app_context = cls.app.app_context()
        cls.app_context.push()
        db.drop_all()
        db.create_all()

    @classmethod
    def tearDownClass(cls):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        cls.app_context.pop()

    def setUp(self):
        clear_i18n_cache()
        self.client = self.app.test_client()
        self._truncate_all_tables()
        self._seed_test_data()

    def tearDown(self):
        db.session.remove()

    def _truncate_all_tables(self):
        db.session.execute(db.text("SET FOREIGN_KEY_CHECKS = 0;"))
        for table in reversed(db.metadata.sorted_tables):
            db.session.execute(db.text(f"TRUNCATE TABLE `{table.name}`;"))
        db.session.execute(db.text("SET FOREIGN_KEY_CHECKS = 1;"))
        db.session.commit()

    def _seed_test_data(self):
        # Create User & Admin
        u = User(username='testuser', email='test@user.com', full_name='Test User', phone='9876543210', role='user')
        u.set_password('password')
        adm = User(username='admin', email='admin@irctc.gov.in', full_name='IRCTC Admin', role='admin')
        adm.set_password('qwertyuiop')
        db.session.add_all([u, adm])

        # Create Stations (MAS / NDLS / CNB / PRYJ / CBE / MDU / ERS / SBC)
        s1 = Station(code='NDLS', name='New Delhi', city='Delhi', state='Delhi')
        s2 = Station(code='CNB', name='Kanpur Central', city='Kanpur', state='UP')
        s3 = Station(code='PRYJ', name='Prayagraj', city='Prayagraj', state='UP')
        s_mas = Station(code='MAS', name='MGR Chennai Central', city='Chennai', state='Tamil Nadu')
        s_cbe = Station(code='CBE', name='Coimbatore Junction', city='Coimbatore', state='Tamil Nadu')
        s_mdu = Station(code='MDU', name='Madurai Junction', city='Madurai', state='Tamil Nadu')
        s_ers = Station(code='ERS', name='Ernakulam Junction', city='Kochi', state='Kerala')
        s_sbc = Station(code='SBC', name='KSR Bengaluru City', city='Bengaluru', state='Karnataka')
        s_ms = Station(code='MS', name='Chennai Egmore', city='Chennai', state='Tamil Nadu')
        db.session.add_all([s1, s2, s3, s_mas, s_cbe, s_mdu, s_ers, s_sbc, s_ms])
        db.session.commit()

        # Primary Train: 12345 Express Special (NDLS -> CNB -> PRYJ)
        t = Train(train_number='12345', name='Express Special', source_station_id=s1.id, destination_station_id=s3.id)
        # Alternate Vikalp Train on same corridor: 12346 Alternate Superfast (NDLS -> PRYJ)
        t2 = Train(train_number='12346', name='Alternate Superfast', source_station_id=s1.id, destination_station_id=s3.id)
        # South India Train: 12675 Kovai Express (MAS -> CBE)
        t3 = Train(train_number='12675', name='Kovai SF Express', source_station_id=s_mas.id, destination_station_id=s_cbe.id)
        db.session.add_all([t, t2, t3])
        db.session.flush()

        r1 = RouteStation(train_id=t.id, station_id=s1.id, stop_number=1, distance_km=0.0, departure_time='06:00')
        r2 = RouteStation(train_id=t.id, station_id=s2.id, stop_number=2, distance_km=440.0, arrival_time='11:00', departure_time='11:05')
        r3 = RouteStation(train_id=t.id, station_id=s3.id, stop_number=3, distance_km=630.0, arrival_time='14:00')

        r2_1 = RouteStation(train_id=t2.id, station_id=s1.id, stop_number=1, distance_km=0.0, departure_time='08:00')
        r2_2 = RouteStation(train_id=t2.id, station_id=s3.id, stop_number=2, distance_km=630.0, arrival_time='16:00')

        r3_1 = RouteStation(train_id=t3.id, station_id=s_mas.id, stop_number=1, distance_km=0.0, departure_time='06:10')
        r3_2 = RouteStation(train_id=t3.id, station_id=s_cbe.id, stop_number=2, distance_km=495.0, arrival_time='14:05')
        db.session.add_all([r1, r2, r3, r2_1, r2_2, r3_1, r3_2])

        # Capacity for 12345: 6 CNF (4 General CNF + 2 Tatkal CNF), 1 RAC, 1 WL
        q1 = CoachQuotaConfig(train_id=t.id, travel_class='3A', total_cnf_seats=6, total_rac_seats=1, total_wl_seats=1, base_fare_per_km=1.8)
        # Capacity for 12346 Alternate: plenty of CNF seats (20)
        q2 = CoachQuotaConfig(train_id=t2.id, travel_class='3A', total_cnf_seats=20, total_rac_seats=5, total_wl_seats=5, base_fare_per_km=1.8)
        q3 = CoachQuotaConfig(train_id=t3.id, travel_class='CC', total_cnf_seats=15, total_rac_seats=3, total_wl_seats=5, base_fare_per_km=1.5)
        db.session.add_all([q1, q2, q3])
        db.session.commit()

        self.train_id = t.id
        self.alt_train_id = t2.id
        self.user_id = u.id
        self.admin_id = adm.id
        self.s1_id = s1.id
        self.s3_id = s3.id
        self.s_mas_id = s_mas.id

    # ==========================================================================
    # ORIGINAL CORE RAIL ENGINE TESTS
    # ==========================================================================

    def test_search_trains(self):
        journey_date = date.today() + timedelta(days=2)
        results, from_st, to_st = search_trains('NDLS', 'PRYJ', journey_date)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]['distance_km'], 630.0)
        self.assertIn('3A', results[0]['classes'])

    def test_fare_calculation(self):
        fare_info = calculate_fare(distance_km=630.0, travel_class='3A', quota='GN')
        self.assertGreater(fare_info['base_fare'], 1000.0)
        self.assertGreater(fare_info['gst'], 0.0)
        self.assertGreater(fare_info['total_per_passenger'], fare_info['base_fare'])

    def test_seat_allocation_cnf_rac_wl_sequence(self):
        journey_date = date.today() + timedelta(days=2)
        success1, b1 = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, journey_date, '3A', 'GN',
            [{'name': 'P1', 'age': 30, 'gender': 'Male'}, {'name': 'P2', 'age': 28, 'gender': 'Female'}]
        )
        self.assertTrue(success1)
        self.assertEqual(b1.passengers[0].current_status, 'CNF')
        self.assertEqual(b1.passengers[1].current_status, 'CNF')

    def test_berth_preference_matching(self):
        journey_date = date.today() + timedelta(days=2)
        success, b = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, journey_date, '3A', 'GN',
            [{'name': 'Senior Citizen', 'age': 65, 'gender': 'Male', 'berth_preference': 'Lower'}]
        )
        self.assertTrue(success)
        self.assertEqual(b.passengers[0].berth_type, 'Lower')

    def test_visual_coach_bay_matrix(self):
        matrix = get_coach_bay_matrix('3A', 4)
        self.assertIsNotNone(matrix)
        self.assertEqual(matrix['bay_number'], 1)
        self.assertEqual(len(matrix['layout']), 8)
        allocated_seats = [s for s in matrix['layout'] if s['is_allocated']]
        self.assertEqual(len(allocated_seats), 1)
        self.assertEqual(allocated_seats[0]['seat_no'], 4)

    def test_cancellation_and_auto_promotion_cascade(self):
        journey_date = date.today() + timedelta(days=3)
        _, b1 = book_ticket(self.user_id, self.train_id, self.s1_id, self.s3_id, journey_date, '3A', 'GN',
                            [{'name': 'P1', 'age': 30, 'gender': 'Male'}, {'name': 'P2', 'age': 30, 'gender': 'Male'},
                             {'name': 'P3', 'age': 30, 'gender': 'Male'}, {'name': 'P4', 'age': 30, 'gender': 'Male'}])
        _, b5 = book_ticket(self.user_id, self.train_id, self.s1_id, self.s3_id, journey_date, '3A', 'GN',
                            [{'name': 'P5', 'age': 40, 'gender': 'Male'}])
        _, b6 = book_ticket(self.user_id, self.train_id, self.s1_id, self.s3_id, journey_date, '3A', 'GN',
                            [{'name': 'P6', 'age': 25, 'gender': 'Female'}])

        p1_id = b1.passengers[0].id
        p5 = b5.passengers[0]
        p6 = b6.passengers[0]

        self.assertEqual(p5.current_status, 'RAC')
        self.assertEqual(p6.current_status, 'WL')

        success_cancel, msg, refund = cancel_passengers(b1.id, [p1_id])
        self.assertTrue(success_cancel)
        self.assertGreater(refund, 0.0)

        db.session.refresh(p5)
        db.session.refresh(p6)
        self.assertEqual(p5.current_status, 'CNF')
        self.assertIsNotNone(p5.coach_no)
        self.assertEqual(p6.current_status, 'RAC')
        self.assertEqual(p6.rac_wl_number, 1)

    def test_train_schedule_lookup(self):
        response = self.client.get('/train-schedule/12345')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Express Special', response.data)
        self.assertIn(b'New Delhi', response.data)
        self.assertIn(b'Prayagraj', response.data)

    def test_14_day_advance_reservation_period(self):
        valid_date = date.today() + timedelta(days=7)
        success, b_valid = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, valid_date, '3A', 'GN',
            [{'name': 'Valid User', 'age': 30, 'gender': 'Male'}]
        )
        self.assertTrue(success)

        future_date = date.today() + timedelta(days=15)
        success_future, msg_future = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, future_date, '3A', 'GN',
            [{'name': 'Future User', 'age': 30, 'gender': 'Male'}]
        )
        self.assertFalse(success_future)
        self.assertIn("Advance Reservation Period", msg_future)

        past_date = date.today() - timedelta(days=1)
        success_past, msg_past = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, past_date, '3A', 'GN',
            [{'name': 'Past User', 'age': 30, 'gender': 'Male'}]
        )
        self.assertFalse(success_past)
        self.assertIn("cannot be in the past", msg_past)

    def test_tatkal_quota_rules(self):
        tomorrow = date.today() + timedelta(days=1)
        day_after = date.today() + timedelta(days=2)

        success_wrong_date, msg_wrong_date = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, day_after, '3A', 'TQ',
            [{'name': 'Tatkal User', 'age': 28, 'gender': 'Female'}],
            server_now=datetime.combine(date.today(), time(10, 15, 0))
        )
        self.assertFalse(success_wrong_date)
        self.assertIn("strictly permitted ONLY for tomorrow's travel", msg_wrong_date)

        before_10am = datetime.combine(date.today(), time(9, 45, 0))
        success_early, msg_early = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, tomorrow, '3A', 'TQ',
            [{'name': 'Early User', 'age': 28, 'gender': 'Female'}],
            server_now=before_10am
        )
        self.assertFalse(success_early)
        self.assertIn("Tatkal booking opens daily at exactly 10:00 AM", msg_early)

        after_10am = datetime.combine(date.today(), time(10, 5, 0))
        success_tatkal, b_tatkal = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, tomorrow, '3A', 'TQ',
            [{'name': 'Confirmed Tatkal', 'age': 28, 'gender': 'Female'}],
            server_now=after_10am
        )
        self.assertTrue(success_tatkal)
        self.assertEqual(b_tatkal.quota, 'TQ')

    def test_5_day_transaction_retention_and_archiving(self):
        from services.booking_service import archive_or_purge_old_transactions

        b_recent = Booking(
            pnr='9999999991', user_id=self.user_id, train_id=self.train_id,
            from_station_id=self.s1_id, to_station_id=self.s3_id,
            journey_date=date.today() + timedelta(days=3), travel_class='3A', quota='GN',
            total_fare=1500.0, status='BOOKED', booking_time=utcnow() - timedelta(days=2), is_archived=False
        )
        b_old = Booking(
            pnr='9999999992', user_id=self.user_id, train_id=self.train_id,
            from_station_id=self.s1_id, to_station_id=self.s3_id,
            journey_date=date.today() + timedelta(days=3), travel_class='3A', quota='GN',
            total_fare=1500.0, status='BOOKED', booking_time=utcnow() - timedelta(days=7), is_archived=False
        )
        db.session.add_all([b_recent, b_old])
        db.session.commit()

        archived_count = archive_or_purge_old_transactions(retention_days=5, purge=False)
        self.assertGreaterEqual(archived_count, 1)
        db.session.refresh(b_old)
        self.assertTrue(b_old.is_archived)

        purged_count = archive_or_purge_old_transactions(retention_days=5, purge=True)
        self.assertGreaterEqual(purged_count, 1)
        self.assertIsNone(Booking.query.filter_by(pnr='9999999992').first())

    def test_auto_chart_creation_8_hours_before_departure(self):
        from services.chart_service import check_and_auto_prepare_charts
        target_date = date.today() + timedelta(days=1)
        success, b = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, target_date, '3A', 'GN',
            [{'name': 'AutoChart Pax', 'age': 35, 'gender': 'Male'}]
        )
        self.assertTrue(success)

        time_12h_before = datetime.combine(target_date - timedelta(days=1), time(18, 0, 0))
        res_early = check_and_auto_prepare_charts(hours_before=8, now=time_12h_before)
        target_str = target_date.strftime('%Y-%m-%d')
        self.assertEqual(len([c for c in res_early['charts_created'] if c['train_id'] == self.train_id and c['journey_date'] == target_str]), 0)

        time_6h_before = datetime.combine(target_date, time(0, 0, 0))
        res_due = check_and_auto_prepare_charts(hours_before=8, now=time_6h_before)
        self.assertGreaterEqual(len([c for c in res_due['charts_created'] if c['train_id'] == self.train_id and c['journey_date'] == target_str]), 1)
        db.session.refresh(b)
        self.assertTrue(b.chart_prepared)

    def test_get_full_passenger_chart_and_admin_views(self):
        from services.chart_service import prepare_reservation_chart, get_full_passenger_chart
        chart_date = date.today() + timedelta(days=2)
        book_ticket(self.user_id, self.train_id, self.s1_id, self.s3_id, chart_date, '3A', 'GN',
                    [{'name': 'C1', 'age': 30, 'gender': 'Male'}, {'name': 'C2', 'age': 30, 'gender': 'Male'},
                     {'name': 'C3', 'age': 30, 'gender': 'Male'}, {'name': 'C4', 'age': 30, 'gender': 'Male'}])
        book_ticket(self.user_id, self.train_id, self.s1_id, self.s3_id, chart_date, '3A', 'GN', [{'name': 'R1', 'age': 30, 'gender': 'Male'}])
        book_ticket(self.user_id, self.train_id, self.s1_id, self.s3_id, chart_date, '3A', 'GN', [{'name': 'W1', 'age': 30, 'gender': 'Male'}])

        success, msg, report = prepare_reservation_chart(self.train_id, chart_date)
        self.assertTrue(success)
        chart_log = ChartLog.query.filter_by(train_id=self.train_id, journey_date=chart_date).first()
        data = get_full_passenger_chart(chart_log.id)
        self.assertEqual(data['total_confirmed'], 4)
        self.assertEqual(data['total_rac'], 1)
        self.assertEqual(data['total_auto_refunded'], 1)

        with self.client.session_transaction() as sess:
            sess['user_id'] = self.admin_id
            sess['role'] = 'admin'
            sess['username'] = 'admin'

        resp_dash = self.client.get('/admin/dashboard')
        self.assertEqual(resp_dash.status_code, 200)
        self.assertIn(b'Control Center', resp_dash.data)

    def test_tatkal_30_percent_quota_reservation(self):
        journey_date = date.today() + timedelta(days=2)
        avail_gn = get_class_availability(self.train_id, journey_date, '3A', quota='GN')
        avail_tq = get_class_availability(self.train_id, journey_date, '3A', quota='TQ')
        self.assertEqual(avail_tq['total_cnf'], 2)
        self.assertEqual(avail_gn['total_cnf'], 4)

    def test_delete_old_booking_history(self):
        from services.booking_service import delete_old_booking_history
        old_b = Booking(
            user_id=self.user_id, train_id=self.train_id, from_station_id=self.s1_id, to_station_id=self.s3_id,
            journey_date=date.today() - timedelta(days=7), travel_class='3A', quota='GN',
            pnr='1112223334', booking_time=utcnow() - timedelta(days=6), total_fare=500.0, status='CONFIRMED'
        )
        recent_b = Booking(
            user_id=self.user_id, train_id=self.train_id, from_station_id=self.s1_id, to_station_id=self.s3_id,
            journey_date=date.today() + timedelta(days=2), travel_class='3A', quota='GN',
            pnr='1112223335', booking_time=utcnow() - timedelta(days=2), total_fare=500.0, status='CONFIRMED'
        )
        db.session.add_all([old_b, recent_b])
        db.session.commit()

        purged = delete_old_booking_history(days=5)
        self.assertGreaterEqual(purged, 1)
        self.assertIsNone(Booking.query.filter_by(pnr='1112223334').first())
        self.assertIsNotNone(Booking.query.filter_by(pnr='1112223335').first())

    def test_5_minute_inactivity_timeout_policy(self):
        import time as pytime
        with self.client.session_transaction() as sess:
            sess['user_id'] = self.user_id
            sess['username'] = 'testuser'
            sess['role'] = 'user'
            sess['last_activity'] = pytime.time() - 305

        resp = self.client.get('/my-bookings', follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login?reason=timeout', resp.location)

    def test_seat_collision_prevention(self):
        journey_date = date.today() + timedelta(days=2)
        success, b = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, journey_date, '3A', 'GN',
            [
                {'name': 'Pax 1', 'age': 30, 'gender': 'Male', 'berth_preference': 'Upper'},
                {'name': 'Pax 2', 'age': 25, 'gender': 'Female', 'berth_preference': 'No Preference'},
                {'name': 'Pax 3', 'age': 40, 'gender': 'Male', 'berth_preference': 'Upper'},
            ]
        )
        self.assertTrue(success)
        seat_numbers = [p.seat_no for p in b.passengers]
        self.assertEqual(len(seat_numbers), len(set(seat_numbers)))

    def test_intermediate_station_train_search(self):
        journey_date = date.today() + timedelta(days=2)
        results, from_st, to_st = search_trains('CNB', 'PRYJ', journey_date)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['distance_km'], 190.0)
        self.assertTrue(results[0]['is_intermediate'])

    def test_admin_portal_routes_and_no_user_privileges(self):
        with self.client.session_transaction() as sess:
            sess['user_id'] = self.admin_id
            sess['role'] = 'admin'
            sess['username'] = 'admin'

        resp_stations = self.client.get('/admin/stations')
        self.assertEqual(resp_stations.status_code, 200)
        self.assertIn(b'Railway Station Master', resp_stations.data)

        resp_book = self.client.get(f'/book/{self.train_id}', follow_redirects=False)
        self.assertEqual(resp_book.status_code, 302)
        self.assertIn('/admin/dashboard', resp_book.location)

        resp_my_bookings = self.client.get('/my-bookings', follow_redirects=False)
        self.assertEqual(resp_my_bookings.status_code, 302)
        self.assertIn('/admin/bookings', resp_my_bookings.location)

    def test_production_health_check_and_security_headers(self):
        resp_health = self.client.get('/health')
        self.assertEqual(resp_health.status_code, 200)
        json_data = resp_health.get_json()
        self.assertEqual(json_data['status'], 'healthy')
        self.assertEqual(json_data['database'], 'connected')
        self.assertEqual(resp_health.headers.get('X-Content-Type-Options'), 'nosniff')
        self.assertEqual(resp_health.headers.get('X-Frame-Options'), 'SAMEORIGIN')

    # ==========================================================================
    # NEW IRCTC COMPREHENSIVE ECOSYSTEM TESTS (ALL MYSQL BACKED)
    # ==========================================================================

    def test_multilingual_11_languages_and_rail_connect(self):
        """Verify 11 Indian languages + English in DB, switching updates DB preference & UI, plus Rail Connect mobile portal."""
        seed_ecosystem_data()
        self.assertGreaterEqual(Language.query.count(), 12)

        with self.client.session_transaction() as sess:
            sess['user_id'] = self.user_id
            sess['username'] = 'testuser'
            sess['role'] = 'user'

        # Switch to Tamil ('ta')
        resp_lang = self.client.get('/set-language/ta', follow_redirects=True)
        self.assertEqual(resp_lang.status_code, 200)
        u = db.session.get(User, self.user_id)
        self.assertEqual(u.preferred_language, 'ta')

        # Switch to Hindi ('hi')
        self.client.get('/set-language/hi', follow_redirects=False)
        clear_i18n_cache()
        resp_home = self.client.get('/')
        self.assertIn('भारतीय रेल'.encode('utf-8'), resp_home.data)

        # Rail Connect mobile companion portal
        resp_rc = self.client.get('/rail-connect')
        self.assertEqual(resp_rc.status_code, 200)
        self.assertIn(b'IRCTC Rail Connect', resp_rc.data)

    def test_premium_tatkal_and_current_booking_quotas(self):
        """Verify PT dynamic pricing & CNF-only enforcement, plus CB opening strictly after charting."""
        tomorrow = date.today() + timedelta(days=1)
        after_10am = datetime.combine(date.today(), time(10, 15, 0))

        # 1. Premium Tatkal succeeds at 10:15 AM for tomorrow with dynamic surge fare
        ok_pt, b_pt = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, tomorrow, '3A', 'PT',
            [{'name': 'PT Pax', 'age': 29, 'gender': 'Male'}],
            server_now=after_10am
        )
        self.assertTrue(ok_pt)
        self.assertEqual(b_pt.quota, 'PT')
        fare_tq = calculate_fare(630.0, '3A', quota='TQ')
        self.assertGreater(b_pt.total_fare, fare_tq['total_per_passenger'])

        # 2. Current Booking (CB) rejected before chart is prepared
        ok_cb_before, err_cb = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, tomorrow, '3A', 'CB',
            [{'name': 'Early CB', 'age': 30, 'gender': 'Male'}]
        )
        self.assertFalse(ok_cb_before)
        self.assertIn("strictly AFTER final reservation chart", err_cb)

        # 3. Prepare chart and book Current Booking (CB)
        prepare_reservation_chart(self.train_id, tomorrow)
        ok_cb_after, b_cb = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, tomorrow, '3A', 'CB',
            [{'name': 'Last Minute Pax', 'age': 35, 'gender': 'Female'}]
        )
        self.assertTrue(ok_cb_after)
        self.assertTrue(b_cb.chart_prepared)
        self.assertEqual(b_cb.passengers[0].current_status, 'CNF')

    def test_chart_vacancy_and_exact_seat_selection(self):
        """Verify live chart vacancy calculation and explicit berth number allocation."""
        j_date = date.today() + timedelta(days=2)
        vac = get_chart_vacancies(self.train_id, j_date)
        self.assertEqual(vac['total_vacant'], 6)

        # Pick explicit seat #4 (Lower berth) via booking engine
        ok, b = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, j_date, '3A', 'GN',
            [{'name': 'Specific Seat Pax', 'age': 62, 'gender': 'Male', 'preferred_seat_no': 4}]
        )
        self.assertTrue(ok)
        self.assertEqual(b.passengers[0].seat_no, 4)

        resp_cv = self.client.get(f'/chart-vacancy?train_id={self.train_id}&journey_date={j_date}&only_lower=1')
        self.assertEqual(resp_cv.status_code, 200)
        self.assertIn(b'Chart Vacancy', resp_cv.data)

    def test_vikalp_alternate_train_automatic_shift(self):
        """Verify WL passengers with Vikalp opt-in automatically shift to alternate route train CNF at Rs 0 cost."""
        j_date = date.today() + timedelta(days=2)
        # Fill 4 CNF + 1 RAC on Train 12345
        book_ticket(self.user_id, self.train_id, self.s1_id, self.s3_id, j_date, '3A', 'GN',
                    [{'name': f'C{i}', 'age': 30, 'gender': 'Male'} for i in range(4)])
        book_ticket(self.user_id, self.train_id, self.s1_id, self.s3_id, j_date, '3A', 'GN',
                    [{'name': 'R1', 'age': 31, 'gender': 'Female'}])

        # Book WL passenger opting into Vikalp targeting Alternate Superfast (12346)
        ok_wl, b_wl = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, j_date, '3A', 'GN',
            [{'name': 'Vikalp Traveler', 'age': 28, 'gender': 'Female'}],
            vikalp_opted=True, vikalp_train_ids=[self.alt_train_id]
        )
        self.assertTrue(ok_wl)
        self.assertEqual(b_wl.passengers[0].current_status, 'WL')

        # Prepare chart on 12345 -> triggers Vikalp auto-transfer!
        ok_chart, _, report = prepare_reservation_chart(self.train_id, j_date)
        self.assertTrue(ok_chart)
        self.assertEqual(report['vikalp_shifted'], 1)

        db.session.refresh(b_wl)
        self.assertEqual(b_wl.status, 'VIKALP_SHIFTED')
        self.assertEqual(b_wl.passengers[0].current_status, 'VIKALP_SHIFTED')

        # Verify zero-cost alternate CNF booking exists in MySQL
        transferred_b = Booking.query.filter_by(vikalp_transferred_from_pnr=b_wl.pnr).first()
        self.assertIsNotNone(transferred_b)
        self.assertEqual(transferred_b.train_id, self.alt_train_id)
        self.assertEqual(transferred_b.total_fare, 0.0)
        self.assertEqual(transferred_b.passengers[0].current_status, 'CNF')

    def test_master_passengers_ewallet_autopay_and_insurance(self):
        """Verify Master List, Wallet zero-fee debit & refund, UPI AutoPay, and ₹10L Travel Insurance."""
        from services.ecosystem_service import add_master_passenger, topup_wallet, create_autopay_mandate
        mp = add_master_passenger(self.user_id, 'Saved Frequent Pax', 63, 'Female', 'Lower', 'Veg', 'Aadhaar', 'XXXX-1111')
        self.assertTrue(mp.is_senior_citizen)

        topup_wallet(self.user_id, 5000.0)
        ok_m, _, mandate = create_autopay_mandate(self.user_id, 'pax@okicici', 'ICICI Bank', 15000.0)
        self.assertTrue(ok_m)

        j_date = date.today() + timedelta(days=3)
        ok_b, booking = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, j_date, '3A', 'GN',
            [{'name': mp.name, 'age': mp.age, 'gender': mp.gender, 'berth_preference': mp.berth_preference}],
            booking_channel='RAIL_CONNECT_APP',
            payment_method='EWALLET',
            travel_insurance_opted=True,
            nominee_name='Family Nominee'
        )
        self.assertTrue(ok_b)
        self.assertEqual(booking.gateway_fee, 0.0)
        self.assertEqual(booking.booking_channel, 'RAIL_CONNECT_APP')
        self.assertIsNotNone(booking.insurance_policy)
        self.assertEqual(booking.insurance_policy.sum_insured, 1000000.0)
        self.assertEqual(booking.insurance_policy.status, 'ACTIVE')

        wallet = Wallet.query.filter_by(user_id=self.user_id).first()
        bal_after_book = wallet.balance
        self.assertLess(bal_after_book, 5000.0)

        # Cancel and verify instant e-Wallet refund credit & Insurance cancellation
        ok_c, _, refund = cancel_passengers(booking.id, [booking.passengers[0].id])
        self.assertTrue(ok_c)
        db.session.refresh(wallet)
        self.assertAlmostEqual(wallet.balance, bal_after_book + refund, places=2)
        db.session.refresh(booking.insurance_policy)
        self.assertEqual(booking.insurance_policy.status, 'CANCELLED')

    def test_catering_food_on_track_and_pantry(self):
        """Verify E-Catering PNR validation, outlet lookup, and persisted meal ordering."""
        seed_ecosystem_data()
        from services.ecosystem_service import verify_pnr_for_catering, place_catering_order, topup_wallet

        topup_wallet(self.user_id, 2000.0)
        j_date = date.today() + timedelta(days=2)
        ok, booking = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, j_date, '3A', 'GN',
            [{'name': 'Food Lover', 'age': 30, 'gender': 'Male'}]
        )
        self.assertTrue(ok)

        b_ver, outlets, err = verify_pnr_for_catering(booking.pnr)
        self.assertIsNotNone(b_ver)
        self.assertGreater(len(outlets), 0)

        outlet = outlets[0]
        menu_item = outlet.menu_items[0]
        ok_ord, msg, order = place_catering_order(
            self.user_id, outlet.id, {menu_item.id: 2}, pnr=booking.pnr, payment_method='EWALLET'
        )
        self.assertTrue(ok_ord)
        self.assertEqual(order.pnr, booking.pnr)
        self.assertGreater(order.total_amount, 0.0)

    def test_retiring_rooms_lounge_and_loyalty_card_perks(self):
        """Verify PNR-gated Retiring Room, Co-Branded Card Loyalty points & Complimentary Lounge Pass redemption."""
        seed_ecosystem_data()
        from services.ecosystem_service import book_station_facility, apply_cobranded_card

        j_date = date.today() + timedelta(days=2)
        _, booking = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, j_date, '3A', 'GN',
            [{'name': 'Lounge Guest', 'age': 32, 'gender': 'Female'}]
        )

        room = StationFacility.query.filter_by(facility_type='RETIRING_ROOM').first()
        # Reject invalid PNR on Retiring Room
        ok_bad, msg_bad, _ = book_station_facility(
            self.user_id, room.id, '0000000000', 'HOURLY', 3, datetime.now() + timedelta(hours=2)
        )
        self.assertFalse(ok_bad)

        # Accept valid PNR on Retiring Room
        ok_good, _, fb = book_station_facility(
            self.user_id, room.id, booking.pnr, 'HOURLY', 3, datetime.now() + timedelta(hours=2)
        )
        self.assertTrue(ok_good)
        self.assertEqual(fb.pnr, booking.pnr)

        # Apply Co-Branded Credit Card -> receive bonus points & lounge passes
        card = CreditCardProduct.query.first()
        ok_card, _, acc = apply_cobranded_card(self.user_id, card.id)
        self.assertTrue(ok_card)
        self.assertGreater(acc.points_balance, 0)
        self.assertGreater(acc.complimentary_lounge_passes, 0)
        initial_passes = acc.complimentary_lounge_passes

        # Redeem complimentary Executive Lounge pass (₹0)
        lounge = StationFacility.query.filter_by(facility_type='EXECUTIVE_LOUNGE').first()
        ok_lng, _, lb = book_station_facility(
            self.user_id, lounge.id, booking.pnr, 'HOURLY', 2, datetime.now() + timedelta(hours=2),
            payment_method='LOUNGE_PASS'
        )
        self.assertTrue(ok_lng)
        self.assertEqual(lb.total_amount, 0.0)
        db.session.refresh(acc)
        self.assertEqual(acc.complimentary_lounge_passes, initial_passes - 1)

        # Book train redeeming Loyalty Points for discounted / free ticket
        pts_before = acc.points_balance
        ok_pt_bk, bk_redeemed = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, j_date + timedelta(days=1), '3A', 'GN',
            [{'name': 'Loyalty Pax', 'age': 30, 'gender': 'Male'}],
            loyalty_points_to_redeem=200
        )
        self.assertTrue(ok_pt_bk)
        self.assertEqual(bk_redeemed.loyalty_points_used, 200)
        self.assertGreater(bk_redeemed.loyalty_points_earned, 0)
        db.session.refresh(acc)
        self.assertNotEqual(acc.points_balance, pts_before)

    def test_multimodal_air_bus_hotels_bharat_gaurav_luxury_trains(self):
        """Verify Air (₹50L Insurance), Bus, Hotels, Bharat Gaurav & Luxury Trains persisted in MySQL."""
        seed_ecosystem_data()
        from services.ecosystem_service import book_transport_service, book_hotel, book_tour_package

        flight = TransportService.query.filter_by(mode='FLIGHT_DOMESTIC').first()
        ok_f, _, mb = book_transport_service(self.user_id, flight.id, date.today() + timedelta(days=3), 'Flyer Name', 30, 'Male', 1)
        self.assertTrue(ok_f)
        self.assertIsNotNone(mb.insurance_certificate_no)
        self.assertTrue(mb.insurance_certificate_no.startswith('AIR50L'))

        hotel = Hotel.query.first()
        ok_h, _, hb = book_hotel(self.user_id, hotel.id, date.today() + timedelta(days=2), date.today() + timedelta(days=4), 1, 2, 'Hotel Guest')
        self.assertTrue(ok_h)
        self.assertEqual(hb.nights, 2)

        lux = TourPackage.query.filter_by(category='LUXURY_TRAIN').first()
        ok_t, _, tb = book_tour_package(self.user_id, lux.id, 2, 'Royal Traveler', 'Presidential Royal Suite')
        self.assertTrue(ok_t)
        self.assertGreater(tb.total_fare, lux.price_per_person * 2)

    def test_rail_madad_and_ask_disha_2_assistant(self):
        """Verify Rail Madad complaint routing + Admin resolution, and Ask Disha 2.0 live DB queries."""
        j_date = date.today() + timedelta(days=2)
        _, b = book_ticket(
            self.user_id, self.train_id, self.s1_id, self.s3_id, j_date, '3A', 'GN',
            [{'name': 'Disha User', 'age': 30, 'gender': 'Male'}]
        )

        # 1. Submit emergency Rail Madad ticket via route
        resp_rm = self.client.post('/rail-madad', data={
            'incident_category': 'Medical Emergency',
            'priority': 'EMERGENCY',
            'pnr': b.pnr,
            'description': 'High fever assistance needed immediately',
            'contact_phone': '9840123456'
        }, follow_redirects=True)
        self.assertEqual(resp_rm.status_code, 200)
        comp = RailMadadComplaint.query.filter_by(pnr=b.pnr).first()
        self.assertIsNotNone(comp)
        self.assertEqual(comp.priority, 'EMERGENCY')

        # 2. Ask Disha 2.0 Chat API: PNR Check + Train Search
        resp_pnr = self.client.post('/api/ask-disha/chat', json={'message': f'Check PNR {b.pnr}'})
        self.assertEqual(resp_pnr.status_code, 200)
        data_pnr = resp_pnr.get_json()
        self.assertEqual(data_pnr['intent'], 'PNR_CHECK')
        self.assertIn(b.pnr, data_pnr['reply'])

        resp_srch = self.client.post('/api/ask-disha/chat', json={'message': 'Trains from New Delhi to Prayagraj tomorrow'})
        self.assertEqual(resp_srch.status_code, 200)
        data_srch = resp_srch.get_json()
        self.assertEqual(data_srch['intent'], 'TRAIN_SEARCH')
        self.assertGreater(len(data_srch['cards']), 0)
        self.assertGreaterEqual(AssistantLog.query.count(), 2)

        # 3. Admin Ecosystem Operations Console resolution
        with self.client.session_transaction() as sess:
            sess['user_id'] = self.admin_id
            sess['role'] = 'admin'
            sess['username'] = 'admin'

        resp_eco_admin = self.client.post('/admin/ecosystem', data={
            'action': 'update_complaint',
            'complaint_id': comp.id,
            'status': 'RESOLVED',
            'admin_remarks': 'Doctor attended at next station.'
        }, follow_redirects=True)
        self.assertEqual(resp_eco_admin.status_code, 200)
        db.session.refresh(comp)
        self.assertEqual(comp.status, 'RESOLVED')

    def test_all_ecosystem_routes_render_cleanly(self):
        """Render smoke test verifying every UI template loads cleanly with live MySQL data."""
        seed_ecosystem_data()
        with self.client.session_transaction() as sess:
            sess['user_id'] = self.user_id
            sess['username'] = 'testuser'
            sess['role'] = 'user'

        for path in [
            '/', '/rail-connect', '/chart-vacancy', '/master-passengers',
            '/wallet', '/catering', '/stays', '/air-bus', '/hotels',
            '/tourism', '/loyalty', '/rail-madad'
        ]:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"Failed rendering {path}")

        with self.client.session_transaction() as sess:
            sess['user_id'] = self.admin_id
            sess['username'] = 'admin'
            sess['role'] = 'admin'

        resp_admin_eco = self.client.get('/admin/ecosystem')
        self.assertEqual(resp_admin_eco.status_code, 200)

    def test_aiven_runtime_mysql_uri_normalization(self):
        """Verify Aiven Runtime injected MySQL credential URI (?ssl-mode=REQUIRED & /defaultdb) normalizes safely."""
        from config import resolve_database_uri
        uri = resolve_database_uri({
            'DATABASE_URL': 'mysql://avnadmin:pass123@mysql-demo.h.aivencloud.com:26919/defaultdb?ssl-mode=REQUIRED',
            'MYSQL_DATABASE': 'TrainApp',
        })
        self.assertEqual(
            uri,
            'mysql+mysqlconnector://avnadmin:pass123@mysql-demo.h.aivencloud.com:26919/TrainApp?ssl_disabled=False'
        )
        uri_disabled = resolve_database_uri({
            'AIVEN_MYSQL_URI': 'mysql://avnadmin:pass123@mysql-demo.h.aivencloud.com:26919/TrainApp?ssl-mode=DISABLED',
        })
        self.assertEqual(
            uri_disabled,
            'mysql+mysqlconnector://avnadmin:pass123@mysql-demo.h.aivencloud.com:26919/TrainApp?ssl_disabled=True'
        )


if __name__ == '__main__':
    unittest.main()
