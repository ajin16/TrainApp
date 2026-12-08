import os
import sys
import random
from datetime import datetime, date, timedelta, time
from werkzeug.security import generate_password_hash
from models import (
    db, User, Station, Train, RouteStation, CoachQuotaConfig,
    Booking, Passenger, ChartLog, VikalpSelection, InsurancePolicy
)

NON_USER_TABLES = [
    'chart_logs',
    'vikalp_selections',
    'insurance_policies',
    'passengers',
    'catering_order_items',
    'catering_orders',
    'facility_bookings',
    'multimodal_bookings',
    'hotel_bookings',
    'tour_bookings',
    'loyalty_transactions',
    'user_loyalty_accounts',
    'wallet_transactions',
    'wallets',
    'autopay_mandates',
    'master_passengers',
    'assistant_logs',
    'rail_madad_complaints',
    'bookings',
    'coach_quota_configs',
    'route_stations',
    'menu_items',
    'catering_outlets',
    'station_facilities',
    'transport_services',
    'hotels',
    'tour_packages',
    'credit_card_products',
    'ui_translations',
    'languages',
    'trains',
    'stations',
]


def is_database_seeded():
    """Return True if core KL/TN/KA railway master data and bookings exist."""
    try:
        has_stations = Station.query.first() is not None
        has_trains = Train.query.first() is not None
        has_admin = User.query.filter_by(role='admin').first() is not None
        has_bookings = Booking.query.first() is not None
        return has_stations and has_trains and has_admin and has_bookings
    except Exception:
        return False


def reset_non_user_data():
    """
    Truncate every railway, booking, and ecosystem table while preserving
    `users` and `alembic_version` intact.
    """
    print("--> Wiping all non-user tables in MySQL (preserving `users` and `alembic_version`)...")
    db.session.execute(db.text("SET FOREIGN_KEY_CHECKS = 0;"))
    for table in NON_USER_TABLES:
        db.session.execute(db.text(f"TRUNCATE TABLE `{table}`;"))
    db.session.execute(db.text("SET FOREIGN_KEY_CHECKS = 1;"))
    db.session.commit()
    print("--> Non-user tables truncated cleanly.")


def seed_if_empty(app=None):
    """Safe startup initializer: seeds only if core database is unpopulated."""
    if not is_database_seeded():
        print("[Database Init] Unpopulated railway tables detected. Running KL/TN/KA IRCTC seed...")
        return seed(app=app, force=False)
    print("[Database Init] Core database already initialized. Checking ecosystem tables...")
    try:
        from seed_ecosystem import seed_ecosystem_if_empty
        seed_ecosystem_if_empty()
    except Exception as e:
        print(f"[Ecosystem Init] Skipped ecosystem check: {e}")
    return False


def seed(app=None, force=False):
    if not force and is_database_seeded():
        print("[Database Init] Database already seeded. Skipping redundant seed.")
        return True
    return build_data(app=app, force=force)


def _get_berth_type(t_class, seat_no):
    if t_class in ['SL', '3A']:
        types = ['Lower', 'Middle', 'Upper', 'Lower', 'Middle', 'Upper', 'Side Lower', 'Side Upper']
        return types[(seat_no - 1) % 8]
    if t_class == '2A':
        types = ['Lower', 'Upper', 'Lower', 'Upper', 'Side Lower', 'Side Upper']
        return types[(seat_no - 1) % 6]
    if t_class in ['CC', '2S']:
        types = ['Window', 'Middle', 'Aisle', 'Aisle', 'Window']
        return types[(seat_no - 1) % 5]
    if t_class == '1A':
        return 'Cabin' if seat_no % 2 == 1 else 'Coupe'
    return 'Lower'


def _get_coach_prefix(t_class):
    return {'1A': 'H', '2A': 'A', '3A': 'B', 'SL': 'S', 'CC': 'C', '2S': 'D'}.get(t_class, 'S')


def build_data(app=None, force=False):
    if app is None:
        try:
            from flask import current_app
            if current_app:
                app = current_app._get_current_object()
        except Exception:
            pass

    if app is None:
        from app import create_app
        app = create_app()

    with app.app_context():
        random.seed(2121)

        if force:
            reset_non_user_data()

        # 1. Ensure default Admin & Passenger users exist WITHOUT altering existing user accounts
        admin_hash = generate_password_hash('qwertyuiop')
        user_hash = generate_password_hash('user123')

        default_users = [
            ('admin', 'admin@irctc.gov.in', admin_hash, 'IRCTC Chief Administrator', '9811001122', 'admin'),
            ('south_admin', 'admin.sr@indianrail.gov.in', admin_hash, 'Southern Railway Principal Chief Operations Manager', '044-25353142', 'admin'),
            ('anand', 'anand.s@gmail.com', user_hash, 'Anand Subramanian', '9840123456', 'user'),
            ('karthik', 'karthik.r@gmail.com', user_hash, 'Karthik Ramanathan', '9443123456', 'user'),
            ('lakshmi', 'lakshmi.nair@gmail.com', user_hash, 'Lakshmi Nair', '9847123456', 'user'),
            ('passenger', 'user@gmail.com', user_hash, 'Rahul Sharma', '9876543210', 'user'),
            ('priya', 'priya.v@gmail.com', user_hash, 'Priya Verma', '9876500112', 'user'),
            ('suresh', 'suresh.m@gmail.com', user_hash, 'Suresh Menon', '9846100223', 'user'),
            ('divya', 'divya.k@gmail.com', user_hash, 'Divya Krishnan', '9444200334', 'user'),
            ('venkat', 'venkat.r@gmail.com', user_hash, 'Venkatesh Rao', '9880300445', 'user'),
            ('meena', 'meena.b@gmail.com', user_hash, 'Meenakshi Sundaram', '9842400556', 'user'),
        ]
        existing_usernames = {u.username for u in User.query.all()}
        new_users = []
        for uname, email, phash, fname, phone, role in default_users:
            if uname not in existing_usernames:
                new_users.append(User(
                    username=uname, email=email, password_hash=phash,
                    full_name=fname, phone=phone, role=role
                ))
        if new_users:
            db.session.add_all(new_users)
            db.session.commit()

        preferred_passenger_names = ['anand', 'karthik', 'lakshmi', 'passenger', 'priya', 'suresh', 'divya', 'venkat', 'meena']
        all_regular_users = User.query.filter_by(role='user').order_by(User.id.asc()).all()
        user_by_name = {u.username: u for u in all_regular_users}
        active_booking_users = [user_by_name[n] for n in preferred_passenger_names if n in user_by_name]
        if not active_booking_users:
            active_booking_users = all_regular_users[:10]
        print(f"--> Preserved {User.query.count()} total users ({len(active_booking_users)} primary active passenger profiles).")

        # 2. Seed Authentic IRCTC Stations across Kerala, Tamil Nadu & Karnataka
        stations_data = [
            # Tamil Nadu (Southern Railway)
            ('MAS', 'Puratchi Thalaivar Dr. MGR Chennai Central', 'Chennai', 'Tamil Nadu'),
            ('MS', 'Chennai Egmore', 'Chennai', 'Tamil Nadu'),
            ('TBM', 'Tambaram', 'Chennai', 'Tamil Nadu'),
            ('MBM', 'Mambalam', 'Chennai', 'Tamil Nadu'),
            ('AJJ', 'Arakkonam Junction', 'Arakkonam', 'Tamil Nadu'),
            ('CGL', 'Chengalpattu Junction', 'Chengalpattu', 'Tamil Nadu'),
            ('MLMR', 'Melmaruvathur', 'Melmaruvathur', 'Tamil Nadu'),
            ('KPD', 'Katpadi Junction (Vellore)', 'Vellore', 'Tamil Nadu'),
            ('JTJ', 'Jolarpettai Junction', 'Tirupattur', 'Tamil Nadu'),
            ('VM', 'Villupuram Junction', 'Villupuram', 'Tamil Nadu'),
            ('VRI', 'Vriddhachalam Junction', 'Vriddhachalam', 'Tamil Nadu'),
            ('ALU', 'Ariyalur', 'Ariyalur', 'Tamil Nadu'),
            ('SA', 'Salem Junction', 'Salem', 'Tamil Nadu'),
            ('SGE', 'Sankaridurg', 'Sankari', 'Tamil Nadu'),
            ('DPJ', 'Dharmapuri', 'Dharmapuri', 'Tamil Nadu'),
            ('HSRA', 'Hosur', 'Hosur', 'Tamil Nadu'),
            ('ED', 'Erode Junction', 'Erode', 'Tamil Nadu'),
            ('TUP', 'Tiruppur', 'Tiruppur', 'Tamil Nadu'),
            ('CBE', 'Coimbatore Junction', 'Coimbatore', 'Tamil Nadu'),
            ('MTP', 'Mettupalayam', 'Mettupalayam', 'Tamil Nadu'),
            ('TPJ', 'Tiruchchirappalli Junction', 'Tiruchchirappalli', 'Tamil Nadu'),
            ('SRGM', 'Srirangam', 'Tiruchchirappalli', 'Tamil Nadu'),
            ('TJ', 'Thanjavur Junction', 'Thanjavur', 'Tamil Nadu'),
            ('KMU', 'Kumbakonam', 'Kumbakonam', 'Tamil Nadu'),
            ('MV', 'Mayiladuthurai Junction', 'Mayiladuthurai', 'Tamil Nadu'),
            ('PDKT', 'Pudukkottai', 'Pudukkottai', 'Tamil Nadu'),
            ('KKDI', 'Karaikkudi Junction', 'Karaikkudi', 'Tamil Nadu'),
            ('DG', 'Dindigul Junction', 'Dindigul', 'Tamil Nadu'),
            ('MDU', 'Madurai Junction', 'Madurai', 'Tamil Nadu'),
            ('VPT', 'Virudhunagar Junction', 'Virudhunagar', 'Tamil Nadu'),
            ('RJPM', 'Rajapalayam', 'Rajapalayam', 'Tamil Nadu'),
            ('CVP', 'Kovilpatti', 'Kovilpatti', 'Tamil Nadu'),
            ('TEN', 'Tirunelveli Junction', 'Tirunelveli', 'Tamil Nadu'),
            ('TSI', 'Tenkasi Junction', 'Tenkasi', 'Tamil Nadu'),
            ('SCT', 'Sengottai', 'Sengottai', 'Tamil Nadu'),
            ('NCJ', 'Nagercoil Junction', 'Nagercoil', 'Tamil Nadu'),
            ('CAPE', 'Kanniyakumari', 'Kanniyakumari', 'Tamil Nadu'),
            ('TN', 'Thoothukudi', 'Thoothukudi', 'Tamil Nadu'),
            ('MNM', 'Manamadurai Junction', 'Manamadurai', 'Tamil Nadu'),
            ('RMD', 'Ramanathapuram', 'Ramanathapuram', 'Tamil Nadu'),
            ('RMM', 'Rameswaram', 'Rameswaram', 'Tamil Nadu'),

            # Kerala (Southern Railway)
            ('TVC', 'Thiruvananthapuram Central', 'Thiruvananthapuram', 'Kerala'),
            ('TVCN', 'Thiruvananthapuram North (Kochuveli)', 'Thiruvananthapuram', 'Kerala'),
            ('VAK', 'Varkala Sivagiri', 'Varkala', 'Kerala'),
            ('QLN', 'Kollam Junction (Quilon)', 'Kollam', 'Kerala'),
            ('KKZ', 'Kottarakkara', 'Kottarakkara', 'Kerala'),
            ('PUU', 'Punalur', 'Punalur', 'Kerala'),
            ('KYJ', 'Kayamkulam Junction', 'Kayamkulam', 'Kerala'),
            ('CNGR', 'Chengannur', 'Chengannur', 'Kerala'),
            ('TRVL', 'Thiruvalla', 'Thiruvalla', 'Kerala'),
            ('KTYM', 'Kottayam', 'Kottayam', 'Kerala'),
            ('ALLP', 'Alappuzha (Alleppey)', 'Alappuzha', 'Kerala'),
            ('SRTL', 'Cherthala', 'Cherthala', 'Kerala'),
            ('ERS', 'Ernakulam Junction (South)', 'Kochi', 'Kerala'),
            ('ERN', 'Ernakulam Town (North)', 'Kochi', 'Kerala'),
            ('AWY', 'Aluva', 'Aluva', 'Kerala'),
            ('CKI', 'Chalakudy', 'Chalakudy', 'Kerala'),
            ('IJK', 'Irinjalakuda', 'Irinjalakuda', 'Kerala'),
            ('TCR', 'Thrissur', 'Thrissur', 'Kerala'),
            ('GUV', 'Guruvayur', 'Guruvayur', 'Kerala'),
            ('SRR', 'Shoranur Junction', 'Shoranur', 'Kerala'),
            ('PGT', 'Palakkad Junction', 'Palakkad', 'Kerala'),
            ('TIR', 'Tirur', 'Tirur', 'Kerala'),
            ('CLT', 'Kozhikode Main (Calicut)', 'Kozhikode', 'Kerala'),
            ('BDJ', 'Vadakara', 'Vadakara', 'Kerala'),
            ('TLY', 'Thalassery', 'Thalassery', 'Kerala'),
            ('CAN', 'Kannur', 'Kannur', 'Kerala'),
            ('PAY', 'Payyanur', 'Payyanur', 'Kerala'),
            ('KZE', 'Kanhangad', 'Kanhangad', 'Kerala'),
            ('KGQ', 'Kasaragod', 'Kasaragod', 'Kerala'),

            # Karnataka (South Western Railway / Konkan Railway)
            ('SBC', 'KSR Bengaluru City Junction', 'Bengaluru', 'Karnataka'),
            ('YPR', 'Yesvantpur Junction', 'Bengaluru', 'Karnataka'),
            ('SMVB', 'SMVT Bengaluru', 'Bengaluru', 'Karnataka'),
            ('BNC', 'Bengaluru Cantonment', 'Bengaluru', 'Karnataka'),
            ('CRLM', 'Carmelaram', 'Bengaluru', 'Karnataka'),
            ('KJM', 'Krishnarajapuram', 'Bengaluru', 'Karnataka'),
            ('BWT', 'Bangarapet Junction', 'Bangarapet', 'Karnataka'),
            ('MYA', 'Mandya', 'Mandya', 'Karnataka'),
            ('MYS', 'Mysuru Junction', 'Mysuru', 'Karnataka'),
            ('TK', 'Tumakuru', 'Tumakuru', 'Karnataka'),
            ('HAS', 'Hassan Junction', 'Hassan', 'Karnataka'),
            ('SKLR', 'Sakleshpur', 'Sakleshpur', 'Karnataka'),
            ('SBHR', 'Subrahmanya Road', 'Subrahmanya', 'Karnataka'),
            ('ASK', 'Arsikere Junction', 'Arsikere', 'Karnataka'),
            ('DVG', 'Davangere', 'Davangere', 'Karnataka'),
            ('SMET', 'Shivamogga Town', 'Shivamogga', 'Karnataka'),
            ('TLGP', 'Talguppa', 'Sagara', 'Karnataka'),
            ('UBL', 'SSS Hubballi Junction', 'Hubballi', 'Karnataka'),
            ('DWR', 'Dharwad', 'Dharwad', 'Karnataka'),
            ('BGM', 'Belagavi (Belgaum)', 'Belagavi', 'Karnataka'),
            ('MAQ', 'Mangaluru Central', 'Mangaluru', 'Karnataka'),
            ('MAJN', 'Mangaluru Junction', 'Mangaluru', 'Karnataka'),
            ('UD', 'Udupi', 'Udupi', 'Karnataka'),
            ('KUDA', 'Kundapura', 'Kundapura', 'Karnataka'),
            ('BYNR', 'Byndoor Mookambika Road', 'Byndoor', 'Karnataka'),
            ('KT', 'Kumta', 'Kumta', 'Karnataka'),
            ('KAWR', 'Karwar', 'Karwar', 'Karnataka'),
        ]

        existing_codes = {s.code for s in Station.query.all()}
        new_stations = [
            Station(code=code, name=name, city=city, state=state)
            for code, name, city, state in stations_data
            if code not in existing_codes
        ]
        if new_stations:
            db.session.add_all(new_stations)
            db.session.commit()
        st_map = {s.code: s for s in Station.query.all()}
        print(f"--> Verified {len(st_map)} real stations across Kerala, Tamil Nadu & Karnataka.")

        # Class quota presets
        q_vb = [('CC', 15, 4, 8, 2.0), ('1A', 8, 2, 4, 3.6)]
        q_ic = [('CC', 15, 4, 8, 1.55), ('2S', 20, 4, 10, 0.65)]
        q_mail = [('1A', 8, 2, 4, 3.5), ('2A', 12, 4, 6, 2.5), ('3A', 16, 4, 8, 1.8), ('SL', 24, 6, 10, 1.0)]
        q_mail_2s = [('2A', 12, 4, 6, 2.5), ('3A', 16, 4, 8, 1.8), ('SL', 24, 6, 10, 1.0), ('2S', 20, 4, 10, 0.65)]

        # 3. 106 Authentic IRCTC Express Trains across Kerala, Tamil Nadu & Karnataka (53 pairs)
        trains_def = [
            # --- Vande Bharat, Shatabdi & Tejas Express ---
            ('20607', 'MGR Chennai Central - Mysuru Vande Bharat Express', 'MAS', 'MYS', 'Mon,Tue,Thu,Fri,Sat,Sun', [
                ('MAS', 1, 0.0, '--:--', '05:50', 1),
                ('KPD', 2, 130.0, '07:13', '07:15', 1),
                ('SBC', 3, 360.0, '10:15', '10:20', 1),
                ('MYS', 4, 500.0, '12:20', '--:--', 1),
            ], q_vb),
            ('20608', 'Mysuru - MGR Chennai Central Vande Bharat Express', 'MYS', 'MAS', 'Mon,Tue,Thu,Fri,Sat,Sun', [
                ('MYS', 1, 0.0, '--:--', '13:05', 1),
                ('SBC', 2, 140.0, '14:50', '14:55', 1),
                ('KPD', 3, 370.0, '17:58', '18:00', 1),
                ('MAS', 4, 500.0, '19:20', '--:--', 1),
            ], q_vb),

            ('20643', 'MGR Chennai Central - Coimbatore Vande Bharat Express', 'MAS', 'CBE', 'Mon,Tue,Thu,Fri,Sat,Sun', [
                ('MAS', 1, 0.0, '--:--', '14:15', 1),
                ('SA', 2, 335.0, '17:48', '17:50', 1),
                ('ED', 3, 395.0, '18:32', '18:35', 1),
                ('TUP', 4, 445.0, '19:13', '19:15', 1),
                ('CBE', 5, 495.0, '20:15', '--:--', 1),
            ], q_vb),
            ('20644', 'Coimbatore - MGR Chennai Central Vande Bharat Express', 'CBE', 'MAS', 'Mon,Tue,Thu,Fri,Sat,Sun', [
                ('CBE', 1, 0.0, '--:--', '06:00', 1),
                ('TUP', 2, 50.0, '06:35', '06:37', 1),
                ('ED', 3, 100.0, '07:12', '07:15', 1),
                ('SA', 4, 160.0, '07:58', '08:00', 1),
                ('MAS', 5, 495.0, '11:50', '--:--', 1),
            ], q_vb),

            ('20641', 'Bengaluru Cantt - Coimbatore Vande Bharat Express', 'BNC', 'CBE', 'Mon,Tue,Wed,Fri,Sat,Sun', [
                ('BNC', 1, 0.0, '--:--', '14:20', 1),
                ('HSRA', 2, 54.0, '15:02', '15:04', 1),
                ('DPJ', 3, 146.0, '16:23', '16:25', 1),
                ('SA', 4, 214.0, '17:32', '17:35', 1),
                ('ED', 5, 274.0, '18:22', '18:25', 1),
                ('TUP', 6, 324.0, '19:03', '19:05', 1),
                ('CBE', 7, 374.0, '20:40', '--:--', 1),
            ], q_vb),
            ('20642', 'Coimbatore - Bengaluru Cantt Vande Bharat Express', 'CBE', 'BNC', 'Mon,Tue,Wed,Fri,Sat,Sun', [
                ('CBE', 1, 0.0, '--:--', '07:25', 1),
                ('TUP', 2, 50.0, '08:03', '08:05', 1),
                ('ED', 3, 100.0, '08:42', '08:45', 1),
                ('SA', 4, 160.0, '09:32', '09:35', 1),
                ('DPJ', 5, 228.0, '10:53', '10:55', 1),
                ('HSRA', 6, 320.0, '12:08', '12:10', 1),
                ('BNC', 7, 374.0, '13:45', '--:--', 1),
            ], q_vb),

            ('20631', 'Kasaragod - Thiruvananthapuram Vande Bharat Express (via Alappuzha)', 'KGQ', 'TVC', 'Mon,Tue,Wed,Fri,Sat,Sun', [
                ('KGQ', 1, 0.0, '--:--', '07:00', 1),
                ('CAN', 2, 86.0, '07:55', '07:57', 1),
                ('CLT', 3, 175.0, '08:57', '08:59', 1),
                ('SRR', 4, 261.0, '09:58', '10:00', 1),
                ('TCR', 5, 294.0, '10:38', '10:40', 1),
                ('ERN', 6, 365.0, '11:45', '11:48', 1),
                ('ALLP', 7, 422.0, '12:38', '12:40', 1),
                ('QLN', 8, 507.0, '13:40', '13:42', 1),
                ('TVC', 9, 572.0, '15:05', '--:--', 1),
            ], q_vb),
            ('20632', 'Thiruvananthapuram - Kasaragod Vande Bharat Express (via Alappuzha)', 'TVC', 'KGQ', 'Mon,Tue,Wed,Fri,Sat,Sun', [
                ('TVC', 1, 0.0, '--:--', '16:05', 1),
                ('QLN', 2, 65.0, '16:53', '16:55', 1),
                ('ALLP', 3, 150.0, '17:55', '17:57', 1),
                ('ERN', 4, 207.0, '18:35', '18:38', 1),
                ('TCR', 5, 278.0, '19:40', '19:42', 1),
                ('SRR', 6, 311.0, '20:15', '20:17', 1),
                ('CLT', 7, 397.0, '21:14', '21:16', 1),
                ('CAN', 8, 486.0, '22:12', '22:14', 1),
                ('KGQ', 9, 572.0, '23:58', '--:--', 1),
            ], q_vb),

            ('20633', 'Kasaragod - Thiruvananthapuram Vande Bharat Express (via Kottayam)', 'KGQ', 'TVC', 'Mon,Tue,Wed,Fri,Sat,Sun', [
                ('KGQ', 1, 0.0, '--:--', '14:30', 1),
                ('CAN', 2, 86.0, '15:28', '15:30', 1),
                ('CLT', 3, 175.0, '16:28', '16:30', 1),
                ('SRR', 4, 261.0, '17:28', '17:30', 1),
                ('TCR', 5, 294.0, '18:10', '18:13', 1),
                ('ERN', 6, 365.0, '19:17', '19:20', 1),
                ('KTYM', 7, 425.0, '20:10', '20:13', 1),
                ('CNGR', 8, 461.0, '20:46', '20:48', 1),
                ('QLN', 9, 521.0, '21:34', '21:36', 1),
                ('TVC', 10, 586.0, '22:40', '--:--', 1),
            ], q_vb),
            ('20634', 'Thiruvananthapuram - Kasaragod Vande Bharat Express (via Kottayam)', 'TVC', 'KGQ', 'Mon,Tue,Wed,Fri,Sat,Sun', [
                ('TVC', 1, 0.0, '--:--', '05:15', 1),
                ('QLN', 2, 65.0, '06:06', '06:08', 1),
                ('CNGR', 3, 125.0, '06:51', '06:53', 1),
                ('KTYM', 4, 161.0, '07:24', '07:27', 1),
                ('ERN', 5, 221.0, '08:17', '08:20', 1),
                ('TCR', 6, 292.0, '09:22', '09:25', 1),
                ('SRR', 7, 325.0, '10:02', '10:04', 1),
                ('CLT', 8, 411.0, '11:03', '11:05', 1),
                ('CAN', 9, 500.0, '12:03', '12:05', 1),
                ('KGQ', 10, 586.0, '13:20', '--:--', 1),
            ], q_vb),

            ('20661', 'KSR Bengaluru - Dharwad Vande Bharat Express', 'SBC', 'DWR', 'Mon,Wed,Thu,Fri,Sat,Sun', [
                ('SBC', 1, 0.0, '--:--', '05:45', 1),
                ('YPR', 2, 6.0, '05:55', '05:57', 1),
                ('TK', 3, 70.0, '06:40', '06:42', 1),
                ('DVG', 4, 326.0, '09:15', '09:17', 1),
                ('UBL', 5, 470.0, '11:00', '11:05', 1),
                ('DWR', 6, 490.0, '11:35', '--:--', 1),
            ], q_vb),
            ('20662', 'Dharwad - KSR Bengaluru Vande Bharat Express', 'DWR', 'SBC', 'Mon,Wed,Thu,Fri,Sat,Sun', [
                ('DWR', 1, 0.0, '--:--', '13:15', 1),
                ('UBL', 2, 20.0, '13:35', '13:40', 1),
                ('DVG', 3, 164.0, '14:58', '15:00', 1),
                ('TK', 4, 420.0, '17:58', '18:00', 1),
                ('YPR', 5, 484.0, '18:50', '18:52', 1),
                ('SBC', 6, 490.0, '19:10', '--:--', 1),
            ], q_vb),

            ('12007', 'MGR Chennai Central - Mysuru Shatabdi Express', 'MAS', 'MYS', 'Mon,Tue,Thu,Fri,Sat,Sun', [
                ('MAS', 1, 0.0, '--:--', '06:00', 1),
                ('KPD', 2, 130.0, '07:38', '07:40', 1),
                ('SBC', 3, 360.0, '10:55', '11:00', 1),
                ('MYS', 4, 500.0, '13:00', '--:--', 1),
            ], q_vb),
            ('12008', 'Mysuru - MGR Chennai Central Shatabdi Express', 'MYS', 'MAS', 'Mon,Tue,Thu,Fri,Sat,Sun', [
                ('MYS', 1, 0.0, '--:--', '14:15', 1),
                ('SBC', 2, 140.0, '16:15', '16:20', 1),
                ('KPD', 3, 370.0, '19:33', '19:35', 1),
                ('MAS', 4, 500.0, '21:30', '--:--', 1),
            ], q_vb),

            ('22671', 'Chennai Egmore - Madurai Tejas Express', 'MS', 'MDU', 'Mon,Tue,Wed,Fri,Sat,Sun', [
                ('MS', 1, 0.0, '--:--', '06:00', 1),
                ('TBM', 2, 25.0, '06:23', '06:25', 1),
                ('TPJ', 3, 336.0, '09:50', '09:55', 1),
                ('DG', 4, 431.0, '11:00', '11:02', 1),
                ('MDU', 5, 497.0, '12:10', '--:--', 1),
            ], q_vb),
            ('22672', 'Madurai - Chennai Egmore Tejas Express', 'MDU', 'MS', 'Mon,Tue,Wed,Fri,Sat,Sun', [
                ('MDU', 1, 0.0, '--:--', '15:30', 1),
                ('DG', 2, 66.0, '16:18', '16:20', 1),
                ('TPJ', 3, 161.0, '17:30', '17:35', 1),
                ('TBM', 4, 472.0, '21:03', '21:05', 1),
                ('MS', 5, 497.0, '21:45', '--:--', 1),
            ], q_vb),

            # --- Kerala Intra-State Express & Jan Shatabdi ---
            ('12075', 'Kozhikode - Thiruvananthapuram Jan Shatabdi Express', 'CLT', 'TVC', 'Daily', [
                ('CLT', 1, 0.0, '--:--', '13:45', 1),
                ('TIR', 2, 41.0, '14:19', '14:20', 1),
                ('SRR', 3, 86.0, '14:57', '15:00', 1),
                ('TCR', 4, 119.0, '15:38', '15:40', 1),
                ('AWY', 5, 174.0, '16:39', '16:40', 1),
                ('ERS', 6, 193.0, '17:20', '17:25', 1),
                ('SRTL', 7, 226.0, '17:57', '17:58', 1),
                ('ALLP', 8, 250.0, '18:33', '18:35', 1),
                ('KYJ', 9, 294.0, '19:13', '19:15', 1),
                ('QLN', 10, 335.0, '19:50', '19:52', 1),
                ('VAK', 11, 358.0, '20:13', '20:14', 1),
                ('TVC', 12, 415.0, '21:25', '--:--', 1),
            ], q_ic),
            ('12076', 'Thiruvananthapuram - Kozhikode Jan Shatabdi Express', 'TVC', 'CLT', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '05:55', 1),
                ('VAK', 2, 57.0, '06:28', '06:29', 1),
                ('QLN', 3, 80.0, '06:55', '06:57', 1),
                ('KYJ', 4, 121.0, '07:33', '07:35', 1),
                ('ALLP', 5, 165.0, '08:13', '08:15', 1),
                ('SRTL', 6, 189.0, '08:37', '08:38', 1),
                ('ERS', 7, 222.0, '09:15', '09:20', 1),
                ('AWY', 8, 241.0, '09:42', '09:44', 1),
                ('TCR', 9, 296.0, '10:33', '10:35', 1),
                ('SRR', 10, 329.0, '11:25', '11:28', 1),
                ('TIR', 11, 374.0, '12:04', '12:05', 1),
                ('CLT', 12, 415.0, '12:55', '--:--', 1),
            ], q_ic),

            ('12081', 'Kannur - Thiruvananthapuram Jan Shatabdi Express', 'CAN', 'TVC', 'Mon,Tue,Thu,Fri,Sat', [
                ('CAN', 1, 0.0, '--:--', '04:50', 1),
                ('TLY', 2, 21.0, '05:09', '05:10', 1),
                ('CLT', 3, 90.0, '06:12', '06:15', 1),
                ('TIR', 4, 131.0, '06:49', '06:50', 1),
                ('SRR', 5, 176.0, '07:30', '07:35', 1),
                ('TCR', 6, 209.0, '08:08', '08:10', 1),
                ('ERN', 7, 281.0, '09:15', '09:18', 1),
                ('KTYM', 8, 341.0, '10:15', '10:18', 1),
                ('TRVL', 9, 367.0, '10:42', '10:43', 1),
                ('CNGR', 10, 376.0, '10:53', '10:55', 1),
                ('KYJ', 11, 396.0, '11:20', '11:22', 1),
                ('QLN', 12, 434.0, '12:02', '12:05', 1),
                ('TVC', 13, 499.0, '14:10', '--:--', 1),
            ], q_ic),
            ('12082', 'Thiruvananthapuram - Kannur Jan Shatabdi Express', 'TVC', 'CAN', 'Sun,Mon,Wed,Thu,Fri', [
                ('TVC', 1, 0.0, '--:--', '14:50', 1),
                ('QLN', 2, 65.0, '15:42', '15:45', 1),
                ('KYJ', 3, 103.0, '16:22', '16:24', 1),
                ('CNGR', 4, 123.0, '16:45', '16:47', 1),
                ('TRVL', 5, 132.0, '16:57', '16:58', 1),
                ('KTYM', 6, 158.0, '17:22', '17:25', 1),
                ('ERN', 7, 218.0, '18:35', '18:38', 1),
                ('TCR', 8, 290.0, '19:45', '19:47', 1),
                ('SRR', 9, 323.0, '20:30', '20:35', 1),
                ('TIR', 10, 368.0, '21:14', '21:15', 1),
                ('CLT', 11, 409.0, '22:02', '22:05', 1),
                ('TLY', 12, 478.0, '23:04', '23:05', 1),
                ('CAN', 13, 499.0, '00:50', '--:--', 2),
            ], q_ic),

            ('16301', 'Shoranur - Thiruvananthapuram Venad Express', 'SRR', 'TVC', 'Daily', [
                ('SRR', 1, 0.0, '--:--', '14:35', 1),
                ('TCR', 2, 33.0, '15:11', '15:13', 1),
                ('AWY', 3, 88.0, '16:08', '16:10', 1),
                ('ERN', 4, 105.0, '16:43', '16:45', 1),
                ('KTYM', 5, 165.0, '17:58', '18:01', 1),
                ('CNGR', 6, 200.0, '18:40', '18:42', 1),
                ('KYJ', 7, 220.0, '19:03', '19:05', 1),
                ('QLN', 8, 258.0, '19:45', '19:48', 1),
                ('TVC', 9, 323.0, '22:15', '--:--', 1),
            ], q_ic),
            ('16302', 'Thiruvananthapuram - Shoranur Venad Express', 'TVC', 'SRR', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '05:25', 1),
                ('QLN', 2, 65.0, '06:30', '06:33', 1),
                ('KYJ', 3, 103.0, '07:13', '07:15', 1),
                ('CNGR', 4, 123.0, '07:38', '07:40', 1),
                ('KTYM', 5, 158.0, '08:15', '08:18', 1),
                ('ERN', 6, 218.0, '09:30', '09:35', 1),
                ('AWY', 7, 235.0, '09:58', '10:00', 1),
                ('TCR', 8, 290.0, '10:53', '10:55', 1),
                ('SRR', 9, 323.0, '12:45', '--:--', 1),
            ], q_ic),

            ('16303', 'Ernakulam - Thiruvananthapuram Vanchinad Express', 'ERS', 'TVC', 'Daily', [
                ('ERS', 1, 0.0, '--:--', '05:10', 1),
                ('KTYM', 2, 60.0, '06:22', '06:25', 1),
                ('TRVL', 3, 86.0, '06:51', '06:52', 1),
                ('CNGR', 4, 95.0, '07:03', '07:05', 1),
                ('KYJ', 5, 115.0, '07:30', '07:32', 1),
                ('QLN', 6, 155.0, '08:15', '08:18', 1),
                ('VAK', 7, 178.0, '08:45', '08:46', 1),
                ('TVC', 8, 220.0, '10:00', '--:--', 1),
            ], q_ic),
            ('16304', 'Thiruvananthapuram - Ernakulam Vanchinad Express', 'TVC', 'ERS', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '17:50', 1),
                ('VAK', 2, 42.0, '18:24', '18:25', 1),
                ('QLN', 3, 65.0, '18:52', '18:55', 1),
                ('KYJ', 4, 105.0, '19:33', '19:35', 1),
                ('CNGR', 5, 125.0, '19:58', '20:00', 1),
                ('TRVL', 6, 134.0, '20:10', '20:11', 1),
                ('KTYM', 7, 160.0, '20:42', '20:45', 1),
                ('ERS', 8, 220.0, '22:15', '--:--', 1),
            ], q_ic),

            ('16305', 'Ernakulam - Kannur Intercity Express', 'ERS', 'CAN', 'Daily', [
                ('ERS', 1, 0.0, '--:--', '06:00', 1),
                ('AWY', 2, 19.0, '06:20', '06:22', 1),
                ('CKI', 3, 45.0, '06:44', '06:45', 1),
                ('IJK', 4, 51.0, '06:52', '06:53', 1),
                ('TCR', 5, 74.0, '07:14', '07:16', 1),
                ('SRR', 6, 107.0, '08:07', '08:12', 1),
                ('TIR', 7, 152.0, '08:52', '08:53', 1),
                ('CLT', 8, 193.0, '09:42', '09:45', 1),
                ('BDJ', 9, 240.0, '10:29', '10:30', 1),
                ('TLY', 10, 262.0, '10:54', '10:55', 1),
                ('CAN', 11, 284.0, '11:50', '--:--', 1),
            ], q_ic),
            ('16306', 'Kannur - Ernakulam Intercity Express', 'CAN', 'ERS', 'Daily', [
                ('CAN', 1, 0.0, '--:--', '14:50', 1),
                ('TLY', 2, 22.0, '15:11', '15:12', 1),
                ('BDJ', 3, 44.0, '15:34', '15:35', 1),
                ('CLT', 4, 91.0, '16:22', '16:25', 1),
                ('TIR', 5, 132.0, '17:04', '17:05', 1),
                ('SRR', 6, 177.0, '17:55', '18:00', 1),
                ('TCR', 7, 210.0, '18:43', '18:45', 1),
                ('IJK', 8, 233.0, '19:07', '19:08', 1),
                ('CKI', 9, 239.0, '19:15', '19:16', 1),
                ('AWY', 10, 265.0, '19:45', '19:47', 1),
                ('ERS', 11, 284.0, '20:50', '--:--', 1),
            ], q_ic),

            ('16341', 'Guruvayur - Thiruvananthapuram Intercity Express', 'GUV', 'TVC', 'Daily', [
                ('GUV', 1, 0.0, '--:--', '03:25', 1),
                ('TCR', 2, 23.0, '03:50', '03:52', 1),
                ('AWY', 3, 78.0, '04:51', '04:53', 1),
                ('ERS', 4, 97.0, '05:15', '05:20', 1),
                ('ALLP', 5, 154.0, '06:27', '06:30', 1),
                ('KYJ', 6, 198.0, '07:13', '07:15', 1),
                ('QLN', 7, 239.0, '07:55', '07:58', 1),
                ('VAK', 8, 262.0, '08:21', '08:22', 1),
                ('TVC', 9, 308.0, '09:40', '--:--', 1),
            ], q_ic),
            ('16342', 'Thiruvananthapuram - Guruvayur Intercity Express', 'TVC', 'GUV', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '17:30', 1),
                ('VAK', 2, 46.0, '18:04', '18:05', 1),
                ('QLN', 3, 69.0, '18:35', '18:38', 1),
                ('KYJ', 4, 110.0, '19:20', '19:22', 1),
                ('ALLP', 5, 154.0, '20:07', '20:10', 1),
                ('ERS', 6, 211.0, '21:35', '21:40', 1),
                ('AWY', 7, 230.0, '22:05', '22:07', 1),
                ('TCR', 8, 285.0, '23:12', '23:15', 1),
                ('GUV', 9, 308.0, '00:20', '--:--', 2),
            ], q_ic),

            ('16603', 'Mangaluru Central - Thiruvananthapuram Maveli Express', 'MAQ', 'TVC', 'Daily', [
                ('MAQ', 1, 0.0, '--:--', '17:40', 1),
                ('KGQ', 2, 47.0, '18:19', '18:20', 1),
                ('KZE', 3, 70.0, '18:40', '18:41', 1),
                ('PAY', 4, 99.0, '19:04', '19:05', 1),
                ('CAN', 5, 132.0, '19:42', '19:45', 1),
                ('TLY', 6, 153.0, '20:04', '20:05', 1),
                ('CLT', 7, 222.0, '21:12', '21:15', 1),
                ('TIR', 8, 263.0, '21:54', '21:55', 1),
                ('TCR', 9, 341.0, '23:32', '23:35', 1),
                ('ERS', 10, 415.0, '01:25', '01:30', 2),
                ('ALLP', 11, 472.0, '02:37', '02:40', 2),
                ('KYJ', 12, 516.0, '03:28', '03:30', 2),
                ('QLN', 13, 557.0, '04:17', '04:20', 2),
                ('TVC', 14, 622.0, '06:20', '--:--', 2),
            ], q_mail),
            ('16604', 'Thiruvananthapuram - Mangaluru Central Maveli Express', 'TVC', 'MAQ', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '19:25', 1),
                ('QLN', 2, 65.0, '20:27', '20:30', 1),
                ('KYJ', 3, 106.0, '21:13', '21:15', 1),
                ('ALLP', 4, 150.0, '22:00', '22:03', 1),
                ('ERS', 5, 207.0, '23:25', '23:30', 1),
                ('TCR', 6, 281.0, '00:47', '00:50', 2),
                ('TIR', 7, 359.0, '02:09', '02:10', 2),
                ('CLT', 8, 400.0, '03:05', '03:10', 2),
                ('TLY', 9, 469.0, '04:19', '04:20', 2),
                ('CAN', 10, 490.0, '05:55', '05:58', 2),
                ('PAY', 11, 523.0, '06:34', '06:35', 2),
                ('KZE', 12, 552.0, '07:04', '07:05', 2),
                ('KGQ', 13, 575.0, '07:38', '07:40', 2),
                ('MAQ', 14, 622.0, '08:15', '--:--', 2),
            ], q_mail),

            ('16605', 'Mangaluru Central - Thiruvananthapuram Ernad Express', 'MAQ', 'TVC', 'Daily', [
                ('MAQ', 1, 0.0, '--:--', '07:20', 1),
                ('KGQ', 2, 47.0, '07:59', '08:00', 1),
                ('CAN', 3, 132.0, '09:07', '09:10', 1),
                ('CLT', 4, 222.0, '10:27', '10:30', 1),
                ('TIR', 5, 263.0, '11:14', '11:15', 1),
                ('SRR', 6, 308.0, '13:25', '13:30', 1),
                ('TCR', 7, 341.0, '14:03', '14:05', 1),
                ('ERS', 8, 415.0, '16:00', '16:05', 1),
                ('ALLP', 9, 472.0, '17:12', '17:15', 1),
                ('KYJ', 10, 516.0, '18:28', '18:30', 1),
                ('QLN', 11, 557.0, '19:42', '19:45', 1),
                ('TVC', 12, 622.0, '21:15', '--:--', 1),
            ], q_ic),
            ('16606', 'Thiruvananthapuram - Mangaluru Central Ernad Express', 'TVC', 'MAQ', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '03:40', 1),
                ('QLN', 2, 65.0, '04:37', '04:40', 1),
                ('KYJ', 3, 106.0, '05:18', '05:20', 1),
                ('ALLP', 4, 150.0, '06:07', '06:10', 1),
                ('ERS', 5, 207.0, '07:25', '07:30', 1),
                ('TCR', 6, 281.0, '09:02', '09:05', 1),
                ('SRR', 7, 314.0, '10:05', '10:10', 1),
                ('TIR', 8, 359.0, '10:59', '11:00', 1),
                ('CLT', 9, 400.0, '12:00', '12:05', 1),
                ('CAN', 10, 490.0, '13:52', '13:55', 1),
                ('KGQ', 11, 575.0, '15:19', '15:20', 1),
                ('MAQ', 12, 622.0, '17:40', '--:--', 1),
            ], q_ic),

            ('16629', 'Thiruvananthapuram - Mangaluru Central Malabar Express', 'TVC', 'MAQ', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '18:40', 1),
                ('VAK', 2, 42.0, '19:19', '19:20', 1),
                ('QLN', 3, 65.0, '20:00', '20:03', 1),
                ('KYJ', 4, 106.0, '20:58', '21:00', 1),
                ('CNGR', 5, 126.0, '21:28', '21:30', 1),
                ('KTYM', 6, 161.0, '22:12', '22:15', 1),
                ('ERN', 7, 221.0, '23:50', '23:55', 1),
                ('TCR', 8, 293.0, '01:32', '01:35', 2),
                ('SRR', 9, 326.0, '02:40', '02:50', 2),
                ('CLT', 10, 412.0, '04:37', '04:40', 2),
                ('CAN', 11, 501.0, '06:12', '06:15', 2),
                ('KGQ', 12, 587.0, '07:54', '07:55', 2),
                ('MAQ', 13, 634.0, '10:15', '--:--', 2),
            ], q_mail_2s),
            ('16630', 'Mangaluru Central - Thiruvananthapuram Malabar Express', 'MAQ', 'TVC', 'Daily', [
                ('MAQ', 1, 0.0, '--:--', '18:15', 1),
                ('KGQ', 2, 47.0, '18:54', '18:55', 1),
                ('CAN', 3, 133.0, '20:12', '20:15', 1),
                ('CLT', 4, 222.0, '22:25', '22:30', 1),
                ('SRR', 5, 308.0, '00:05', '00:15', 2),
                ('TCR', 6, 341.0, '00:52', '00:55', 2),
                ('ERN', 7, 413.0, '02:15', '02:20', 2),
                ('KTYM', 8, 473.0, '03:37', '03:40', 2),
                ('CNGR', 9, 508.0, '04:15', '04:17', 2),
                ('KYJ', 10, 528.0, '04:43', '04:45', 2),
                ('QLN', 11, 569.0, '05:27', '05:30', 2),
                ('VAK', 12, 592.0, '06:04', '06:05', 2),
                ('TVC', 13, 634.0, '08:30', '--:--', 2),
            ], q_mail_2s),

            ('16347', 'Thiruvananthapuram - Mangaluru Central Express', 'TVC', 'MAQ', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '20:55', 1),
                ('QLN', 2, 65.0, '21:57', '22:00', 1),
                ('KYJ', 3, 106.0, '22:40', '22:42', 1),
                ('KTYM', 4, 161.0, '23:42', '23:45', 1),
                ('ERN', 5, 221.0, '01:05', '01:10', 2),
                ('TCR', 6, 293.0, '02:40', '02:43', 2),
                ('SRR', 7, 326.0, '03:50', '03:55', 2),
                ('CLT', 8, 412.0, '05:22', '05:25', 2),
                ('CAN', 9, 501.0, '06:57', '07:00', 2),
                ('KGQ', 10, 587.0, '08:29', '08:30', 2),
                ('MAQ', 11, 634.0, '11:20', '--:--', 2),
            ], q_mail),
            ('16348', 'Mangaluru Central - Thiruvananthapuram Express', 'MAQ', 'TVC', 'Daily', [
                ('MAQ', 1, 0.0, '--:--', '14:25', 1),
                ('KGQ', 2, 47.0, '15:04', '15:05', 1),
                ('CAN', 3, 133.0, '16:27', '16:30', 1),
                ('CLT', 4, 222.0, '18:02', '18:05', 1),
                ('SRR', 5, 308.0, '19:45', '19:50', 1),
                ('TCR', 6, 341.0, '20:27', '20:30', 1),
                ('ERN', 7, 413.0, '21:50', '21:55', 1),
                ('KTYM', 8, 473.0, '23:02', '23:05', 1),
                ('KYJ', 9, 528.0, '00:18', '00:20', 2),
                ('QLN', 10, 569.0, '01:02', '01:05', 2),
                ('TVC', 11, 634.0, '04:15', '--:--', 2),
            ], q_mail),

            ('16649', 'Mangaluru Central - Nagercoil Parasuram Express', 'MAQ', 'NCJ', 'Daily', [
                ('MAQ', 1, 0.0, '--:--', '05:05', 1),
                ('KGQ', 2, 47.0, '05:44', '05:45', 1),
                ('CAN', 3, 132.0, '07:08', '07:10', 1),
                ('CLT', 4, 221.0, '08:37', '08:40', 1),
                ('SRR', 5, 307.0, '10:55', '11:00', 1),
                ('TCR', 6, 340.0, '11:40', '11:42', 1),
                ('ERN', 7, 412.0, '13:00', '13:05', 1),
                ('KTYM', 8, 472.0, '14:20', '14:23', 1),
                ('QLN', 9, 568.0, '16:42', '16:45', 1),
                ('TVC', 10, 633.0, '18:40', '18:45', 1),
                ('NCJ', 11, 704.0, '20:55', '--:--', 1),
            ], q_ic),
            ('16650', 'Nagercoil - Mangaluru Central Parasuram Express', 'NCJ', 'MAQ', 'Daily', [
                ('NCJ', 1, 0.0, '--:--', '04:15', 1),
                ('TVC', 2, 71.0, '06:05', '06:10', 1),
                ('QLN', 3, 136.0, '07:22', '07:25', 1),
                ('KTYM', 4, 232.0, '09:20', '09:23', 1),
                ('ERN', 5, 292.0, '10:55', '11:00', 1),
                ('TCR', 6, 364.0, '12:15', '12:17', 1),
                ('SRR', 7, 397.0, '13:30', '13:35', 1),
                ('CLT', 8, 483.0, '14:57', '15:00', 1),
                ('CAN', 9, 572.0, '16:55', '17:00', 1),
                ('KGQ', 10, 657.0, '18:29', '18:30', 1),
                ('MAQ', 11, 704.0, '20:40', '--:--', 1),
            ], q_ic),

            # --- Tamil Nadu Superfast & Express Network ---
            ('12675', 'Kovai Superfast Express', 'MAS', 'CBE', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '06:10', 1),
                ('AJJ', 2, 69.0, '07:03', '07:05', 1),
                ('KPD', 3, 130.0, '07:53', '07:55', 1),
                ('JTJ', 4, 214.0, '09:03', '09:05', 1),
                ('SA', 5, 335.0, '10:52', '10:55', 1),
                ('ED', 6, 395.0, '11:50', '11:55', 1),
                ('TUP', 7, 445.0, '12:38', '12:40', 1),
                ('CBE', 8, 495.0, '14:05', '--:--', 1),
            ], q_ic),
            ('12676', 'Coimbatore - MGR Chennai Central Kovai Superfast Express', 'CBE', 'MAS', 'Daily', [
                ('CBE', 1, 0.0, '--:--', '15:15', 1),
                ('TUP', 2, 50.0, '15:53', '15:55', 1),
                ('ED', 3, 100.0, '16:40', '16:45', 1),
                ('SA', 4, 160.0, '17:37', '17:40', 1),
                ('JTJ', 5, 281.0, '19:18', '19:20', 1),
                ('KPD', 6, 365.0, '20:38', '20:40', 1),
                ('AJJ', 7, 426.0, '21:28', '21:30', 1),
                ('MAS', 8, 495.0, '22:50', '--:--', 1),
            ], q_ic),

            ('12679', 'MGR Chennai Central - Coimbatore Intercity SF Express', 'MAS', 'CBE', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '14:30', 1),
                ('AJJ', 2, 69.0, '15:23', '15:25', 1),
                ('KPD', 3, 130.0, '16:13', '16:15', 1),
                ('JTJ', 4, 214.0, '17:28', '17:30', 1),
                ('SA', 5, 335.0, '19:07', '19:10', 1),
                ('ED', 6, 395.0, '20:05', '20:10', 1),
                ('TUP', 7, 445.0, '20:53', '20:55', 1),
                ('CBE', 8, 495.0, '22:20', '--:--', 1),
            ], q_ic),
            ('12680', 'Coimbatore - MGR Chennai Central Intercity SF Express', 'CBE', 'MAS', 'Daily', [
                ('CBE', 1, 0.0, '--:--', '06:20', 1),
                ('TUP', 2, 50.0, '06:58', '07:00', 1),
                ('ED', 3, 100.0, '07:45', '07:50', 1),
                ('SA', 4, 160.0, '08:42', '08:45', 1),
                ('JTJ', 5, 281.0, '10:28', '10:30', 1),
                ('KPD', 6, 365.0, '11:43', '11:45', 1),
                ('AJJ', 7, 426.0, '12:33', '12:35', 1),
                ('MAS', 8, 495.0, '13:50', '--:--', 1),
            ], q_ic),

            ('12673', 'Cheran Superfast Express', 'MAS', 'CBE', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '22:00', 1),
                ('KPD', 2, 130.0, '23:43', '23:45', 1),
                ('JTJ', 3, 214.0, '00:58', '01:00', 2),
                ('SA', 4, 335.0, '02:37', '02:40', 2),
                ('ED', 5, 395.0, '03:40', '03:45', 2),
                ('TUP', 6, 445.0, '04:33', '04:35', 2),
                ('CBE', 7, 495.0, '06:00', '--:--', 2),
            ], q_mail),
            ('12674', 'Coimbatore - MGR Chennai Central Cheran SF Express', 'CBE', 'MAS', 'Daily', [
                ('CBE', 1, 0.0, '--:--', '22:50', 1),
                ('TUP', 2, 50.0, '23:33', '23:35', 1),
                ('ED', 3, 100.0, '00:25', '00:30', 2),
                ('SA', 4, 160.0, '01:27', '01:30', 2),
                ('JTJ', 5, 281.0, '03:13', '03:15', 2),
                ('KPD', 6, 365.0, '04:23', '04:25', 2),
                ('MAS', 7, 495.0, '07:00', '--:--', 2),
            ], q_mail),

            ('12671', 'Nilgiri (Blue Mountain) Superfast Express', 'MAS', 'MTP', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '21:05', 1),
                ('KPD', 2, 130.0, '22:48', '22:50', 1),
                ('SA', 3, 335.0, '01:52', '01:55', 2),
                ('ED', 4, 395.0, '02:50', '02:55', 2),
                ('TUP', 5, 445.0, '03:43', '03:45', 2),
                ('CBE', 6, 495.0, '04:35', '04:40', 2),
                ('MTP', 7, 532.0, '06:15', '--:--', 2),
            ], q_mail),
            ('12672', 'Mettupalayam - MGR Chennai Central Nilgiri SF Express', 'MTP', 'MAS', 'Daily', [
                ('MTP', 1, 0.0, '--:--', '21:20', 1),
                ('CBE', 2, 37.0, '22:15', '22:20', 1),
                ('TUP', 3, 87.0, '23:03', '23:05', 1),
                ('ED', 4, 137.0, '23:55', '00:00', 2),
                ('SA', 5, 197.0, '00:52', '00:55', 2),
                ('KPD', 6, 402.0, '03:48', '03:50', 2),
                ('MAS', 7, 532.0, '06:25', '--:--', 2),
            ], q_mail),

            ('12635', 'Vaigai Superfast Express', 'MS', 'MDU', 'Daily', [
                ('MS', 1, 0.0, '--:--', '13:50', 1),
                ('TBM', 2, 25.0, '14:18', '14:20', 1),
                ('CGL', 3, 56.0, '14:48', '14:50', 1),
                ('VM', 4, 159.0, '16:00', '16:05', 1),
                ('ALU', 5, 270.0, '17:34', '17:35', 1),
                ('TPJ', 6, 336.0, '18:50', '18:55', 1),
                ('DG', 7, 431.0, '19:58', '20:00', 1),
                ('MDU', 8, 497.0, '21:30', '--:--', 1),
            ], q_ic),
            ('12636', 'Madurai - Chennai Egmore Vaigai Superfast Express', 'MDU', 'MS', 'Daily', [
                ('MDU', 1, 0.0, '--:--', '07:10', 1),
                ('DG', 2, 66.0, '07:58', '08:00', 1),
                ('TPJ', 3, 161.0, '09:00', '09:05', 1),
                ('ALU', 4, 227.0, '10:04', '10:05', 1),
                ('VM', 5, 338.0, '11:45', '11:50', 1),
                ('CGL', 6, 441.0, '13:08', '13:10', 1),
                ('TBM', 7, 472.0, '13:38', '13:40', 1),
                ('MS', 8, 497.0, '14:30', '--:--', 1),
            ], q_ic),

            ('12637', 'Pandian Superfast Express', 'MS', 'MDU', 'Daily', [
                ('MS', 1, 0.0, '--:--', '21:40', 1),
                ('TBM', 2, 25.0, '22:08', '22:10', 1),
                ('CGL', 3, 56.0, '22:38', '22:40', 1),
                ('VM', 4, 159.0, '00:05', '00:10', 2),
                ('VRI', 5, 214.0, '00:53', '00:55', 2),
                ('TPJ', 6, 336.0, '02:45', '02:50', 2),
                ('DG', 7, 431.0, '04:02', '04:05', 2),
                ('MDU', 8, 497.0, '05:25', '--:--', 2),
            ], q_mail),
            ('12638', 'Madurai - Chennai Egmore Pandian Superfast Express', 'MDU', 'MS', 'Daily', [
                ('MDU', 1, 0.0, '--:--', '21:20', 1),
                ('DG', 2, 66.0, '22:08', '22:10', 1),
                ('TPJ', 3, 161.0, '23:25', '23:30', 1),
                ('VRI', 4, 283.0, '01:08', '01:10', 2),
                ('VM', 5, 338.0, '02:08', '02:10', 2),
                ('CGL', 6, 441.0, '03:28', '03:30', 2),
                ('TBM', 7, 472.0, '04:08', '04:10', 2),
                ('MS', 8, 497.0, '05:10', '--:--', 2),
            ], q_mail),

            ('12631', 'Nellai Superfast Express', 'MS', 'TEN', 'Daily', [
                ('MS', 1, 0.0, '--:--', '20:10', 1),
                ('TBM', 2, 25.0, '20:38', '20:40', 1),
                ('CGL', 3, 56.0, '21:08', '21:10', 1),
                ('VM', 4, 159.0, '22:48', '22:50', 1),
                ('VRI', 5, 214.0, '23:33', '23:35', 1),
                ('TPJ', 6, 336.0, '01:35', '01:40', 2),
                ('DG', 7, 431.0, '02:47', '02:50', 2),
                ('MDU', 8, 497.0, '03:55', '04:00', 2),
                ('VPT', 9, 540.0, '04:43', '04:45', 2),
                ('CVP', 10, 588.0, '05:23', '05:25', 2),
                ('TEN', 11, 653.0, '06:40', '--:--', 2),
            ], q_mail),
            ('12632', 'Tirunelveli - Chennai Egmore Nellai SF Express', 'TEN', 'MS', 'Daily', [
                ('TEN', 1, 0.0, '--:--', '20:05', 1),
                ('CVP', 2, 65.0, '20:58', '21:00', 1),
                ('VPT', 3, 113.0, '21:38', '21:40', 1),
                ('MDU', 4, 156.0, '22:35', '22:40', 1),
                ('DG', 5, 222.0, '23:42', '23:45', 1),
                ('TPJ', 6, 317.0, '00:55', '01:00', 2),
                ('VRI', 7, 439.0, '02:38', '02:40', 2),
                ('VM', 8, 494.0, '03:45', '03:50', 2),
                ('CGL', 9, 597.0, '05:08', '05:10', 2),
                ('TBM', 10, 628.0, '05:38', '05:40', 2),
                ('MS', 11, 653.0, '06:35', '--:--', 2),
            ], q_mail),

            ('12633', 'Chennai Egmore - Kanniyakumari Superfast Express', 'MS', 'CAPE', 'Daily', [
                ('MS', 1, 0.0, '--:--', '17:20', 1),
                ('TBM', 2, 25.0, '17:48', '17:50', 1),
                ('CGL', 3, 56.0, '18:18', '18:20', 1),
                ('VM', 4, 159.0, '19:48', '19:50', 1),
                ('VRI', 5, 214.0, '20:33', '20:35', 1),
                ('TPJ', 6, 336.0, '22:25', '22:30', 1),
                ('DG', 7, 431.0, '23:38', '23:40', 1),
                ('MDU', 8, 497.0, '00:45', '00:50', 2),
                ('VPT', 9, 540.0, '01:33', '01:35', 2),
                ('CVP', 10, 588.0, '02:13', '02:15', 2),
                ('TEN', 11, 653.0, '03:20', '03:25', 2),
                ('NCJ', 12, 726.0, '04:40', '04:45', 2),
                ('CAPE', 13, 742.0, '05:30', '--:--', 2),
            ], q_mail),
            ('12634', 'Kanniyakumari - Chennai Egmore Superfast Express', 'CAPE', 'MS', 'Daily', [
                ('CAPE', 1, 0.0, '--:--', '18:00', 1),
                ('NCJ', 2, 16.0, '18:20', '18:25', 1),
                ('TEN', 3, 89.0, '19:35', '19:40', 1),
                ('CVP', 4, 154.0, '20:33', '20:35', 1),
                ('VPT', 5, 202.0, '21:13', '21:15', 1),
                ('MDU', 6, 245.0, '22:10', '22:15', 1),
                ('DG', 7, 311.0, '23:18', '23:20', 1),
                ('TPJ', 8, 406.0, '00:35', '00:40', 2),
                ('VRI', 9, 528.0, '02:23', '02:25', 2),
                ('VM', 10, 583.0, '03:25', '03:30', 2),
                ('CGL', 11, 686.0, '04:53', '04:55', 2),
                ('TBM', 12, 717.0, '05:23', '05:25', 2),
                ('MBM', 13, 735.0, '05:45', '05:47', 2),
                ('MS', 14, 742.0, '06:35', '--:--', 2),
            ], q_mail),

            ('12693', 'Pearl City Superfast Express', 'MS', 'TN', 'Daily', [
                ('MS', 1, 0.0, '--:--', '19:30', 1),
                ('TBM', 2, 25.0, '19:58', '20:00', 1),
                ('CGL', 3, 56.0, '20:28', '20:30', 1),
                ('VM', 4, 159.0, '22:15', '22:20', 1),
                ('VRI', 5, 214.0, '23:03', '23:05', 1),
                ('TPJ', 6, 336.0, '01:00', '01:05', 2),
                ('DG', 7, 431.0, '02:12', '02:15', 2),
                ('MDU', 8, 497.0, '03:20', '03:25', 2),
                ('VPT', 9, 540.0, '04:08', '04:10', 2),
                ('CVP', 10, 588.0, '04:48', '04:50', 2),
                ('TN', 11, 656.0, '06:30', '--:--', 2),
            ], q_mail),
            ('12694', 'Thoothukudi - Chennai Egmore Pearl City SF Express', 'TN', 'MS', 'Daily', [
                ('TN', 1, 0.0, '--:--', '20:20', 1),
                ('CVP', 2, 68.0, '21:18', '21:20', 1),
                ('VPT', 3, 116.0, '21:58', '22:00', 1),
                ('MDU', 4, 159.0, '23:00', '23:05', 1),
                ('DG', 5, 225.0, '00:12', '00:15', 2),
                ('TPJ', 6, 320.0, '01:30', '01:35', 2),
                ('VRI', 7, 442.0, '03:18', '03:20', 2),
                ('VM', 8, 497.0, '04:25', '04:30', 2),
                ('CGL', 9, 600.0, '05:53', '05:55', 2),
                ('TBM', 10, 631.0, '06:28', '06:30', 2),
                ('MS', 11, 656.0, '07:35', '--:--', 2),
            ], q_mail),

            ('12605', 'Pallavan Superfast Express', 'MS', 'KKDI', 'Daily', [
                ('MS', 1, 0.0, '--:--', '15:45', 1),
                ('TBM', 2, 25.0, '16:13', '16:15', 1),
                ('CGL', 3, 56.0, '16:38', '16:40', 1),
                ('MLMR', 4, 92.0, '17:08', '17:10', 1),
                ('VM', 5, 159.0, '18:08', '18:10', 1),
                ('VRI', 6, 214.0, '18:45', '18:47', 1),
                ('ALU', 7, 270.0, '19:26', '19:27', 1),
                ('TPJ', 8, 336.0, '21:00', '21:10', 1),
                ('PDKT', 9, 389.0, '21:59', '22:00', 1),
                ('KKDI', 10, 425.0, '23:00', '--:--', 1),
            ], q_ic),
            ('12606', 'Karaikkudi - Chennai Egmore Pallavan SF Express', 'KKDI', 'MS', 'Daily', [
                ('KKDI', 1, 0.0, '--:--', '05:00', 1),
                ('PDKT', 2, 36.0, '05:34', '05:35', 1),
                ('TPJ', 3, 89.0, '06:30', '06:40', 1),
                ('SRGM', 4, 100.0, '06:58', '07:00', 1),
                ('ALU', 5, 155.0, '07:49', '07:50', 1),
                ('VRI', 6, 211.0, '08:33', '08:35', 1),
                ('VM', 7, 266.0, '09:23', '09:25', 1),
                ('CGL', 8, 369.0, '10:58', '11:00', 1),
                ('TBM', 9, 400.0, '11:28', '11:30', 1),
                ('MS', 10, 425.0, '12:20', '--:--', 1),
            ], q_ic),

            ('22661', 'Chennai Egmore - Rameswaram Sethu Superfast Express', 'MS', 'RMM', 'Daily', [
                ('MS', 1, 0.0, '--:--', '17:55', 1),
                ('TBM', 2, 25.0, '18:23', '18:25', 1),
                ('CGL', 3, 56.0, '18:53', '18:55', 1),
                ('MLMR', 4, 92.0, '19:23', '19:25', 1),
                ('VM', 5, 159.0, '20:23', '20:25', 1),
                ('VRI', 6, 214.0, '21:04', '21:06', 1),
                ('TPJ', 7, 336.0, '22:55', '23:00', 1),
                ('PDKT', 8, 389.0, '23:48', '23:50', 1),
                ('KKDI', 9, 425.0, '00:23', '00:25', 2),
                ('MNM', 10, 487.0, '01:28', '01:30', 2),
                ('RMD', 11, 548.0, '02:23', '02:25', 2),
                ('RMM', 12, 602.0, '04:00', '--:--', 2),
            ], q_mail),
            ('22662', 'Rameswaram - Chennai Egmore Sethu Superfast Express', 'RMM', 'MS', 'Daily', [
                ('RMM', 1, 0.0, '--:--', '21:10', 1),
                ('RMD', 2, 54.0, '21:58', '22:00', 1),
                ('MNM', 3, 115.0, '22:48', '22:50', 1),
                ('KKDI', 4, 177.0, '23:53', '23:55', 1),
                ('PDKT', 5, 213.0, '00:28', '00:30', 2),
                ('TPJ', 6, 266.0, '01:30', '01:35', 2),
                ('VRI', 7, 388.0, '03:04', '03:06', 2),
                ('VM', 8, 443.0, '03:48', '03:50', 2),
                ('CGL', 9, 546.0, '05:33', '05:35', 2),
                ('TBM', 10, 577.0, '06:08', '06:10', 2),
                ('MS', 11, 602.0, '07:20', '--:--', 2),
            ], q_mail),

            ('12653', 'Rockfort Superfast Express', 'MS', 'TPJ', 'Daily', [
                ('MS', 1, 0.0, '--:--', '23:35', 1),
                ('TBM', 2, 25.0, '00:03', '00:05', 2),
                ('CGL', 3, 56.0, '00:33', '00:35', 2),
                ('VM', 4, 159.0, '02:08', '02:10', 2),
                ('VRI', 5, 214.0, '02:53', '02:55', 2),
                ('TPJ', 6, 336.0, '04:55', '--:--', 2),
            ], q_mail),
            ('12654', 'Tiruchchirappalli - Chennai Egmore Rockfort SF Express', 'TPJ', 'MS', 'Daily', [
                ('TPJ', 1, 0.0, '--:--', '22:50', 1),
                ('VRI', 2, 122.0, '00:28', '00:30', 2),
                ('VM', 3, 177.0, '01:25', '01:30', 2),
                ('CGL', 4, 280.0, '02:48', '02:50', 2),
                ('TBM', 5, 311.0, '03:18', '03:20', 2),
                ('MS', 6, 336.0, '04:10', '--:--', 2),
            ], q_mail),

            # --- Inter-State Tamil Nadu <-> Kerala Corridors ---
            ('12623', 'MGR Chennai Central - Thiruvananthapuram Mail', 'MAS', 'TVC', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '19:45', 1),
                ('KPD', 2, 130.0, '21:28', '21:30', 1),
                ('SA', 3, 335.0, '00:32', '00:35', 2),
                ('ED', 4, 395.0, '01:35', '01:40', 2),
                ('PGT', 5, 495.0, '03:52', '03:55', 2),
                ('TCR', 6, 570.0, '05:00', '05:03', 2),
                ('ERN', 7, 642.0, '06:20', '06:25', 2),
                ('KTYM', 8, 702.0, '07:32', '07:35', 2),
                ('CNGR', 9, 738.0, '08:13', '08:15', 2),
                ('QLN', 10, 798.0, '09:25', '09:30', 2),
                ('TVC', 11, 863.0, '11:45', '--:--', 2),
            ], q_mail),
            ('12624', 'Thiruvananthapuram - MGR Chennai Central Mail', 'TVC', 'MAS', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '15:00', 1),
                ('QLN', 2, 65.0, '15:52', '15:55', 1),
                ('CNGR', 3, 125.0, '16:43', '16:45', 1),
                ('KTYM', 4, 161.0, '17:25', '17:28', 1),
                ('ERN', 5, 221.0, '18:40', '18:45', 1),
                ('TCR', 6, 293.0, '19:52', '19:55', 1),
                ('PGT', 7, 368.0, '21:12', '21:15', 1),
                ('ED', 8, 468.0, '23:30', '23:35', 1),
                ('SA', 9, 528.0, '00:27', '00:30', 2),
                ('KPD', 10, 733.0, '03:48', '03:50', 2),
                ('MAS', 11, 863.0, '07:45', '--:--', 2),
            ], q_mail),

            ('12695', 'MGR Chennai Central - Thiruvananthapuram SF Express', 'MAS', 'TVC', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '15:20', 1),
                ('KPD', 2, 130.0, '17:08', '17:10', 1),
                ('JTJ', 3, 214.0, '18:18', '18:20', 1),
                ('SA', 4, 335.0, '19:57', '20:00', 1),
                ('ED', 5, 395.0, '21:00', '21:10', 1),
                ('CBE', 6, 495.0, '23:12', '23:15', 1),
                ('PGT', 7, 550.0, '00:27', '00:30', 2),
                ('TCR', 8, 625.0, '01:35', '01:38', 2),
                ('ERN', 9, 697.0, '02:55', '03:00', 2),
                ('KTYM', 10, 757.0, '04:07', '04:10', 2),
                ('CNGR', 11, 793.0, '04:48', '04:50', 2),
                ('KYJ', 12, 813.0, '05:13', '05:15', 2),
                ('QLN', 13, 853.0, '06:00', '06:03', 2),
                ('TVC', 14, 918.0, '07:45', '--:--', 2),
            ], q_mail),
            ('12696', 'Thiruvananthapuram - MGR Chennai Central SF Express', 'TVC', 'MAS', 'Daily', [
                ('TVC', 1, 0.0, '--:--', '17:15', 1),
                ('QLN', 2, 65.0, '18:12', '18:15', 1),
                ('KYJ', 3, 105.0, '18:54', '18:56', 1),
                ('CNGR', 4, 125.0, '19:18', '19:20', 1),
                ('KTYM', 5, 161.0, '20:00', '20:05', 1),
                ('ERN', 6, 221.0, '21:25', '21:30', 1),
                ('TCR', 7, 293.0, '22:37', '22:40', 1),
                ('PGT', 8, 368.0, '00:02', '00:05', 2),
                ('CBE', 9, 423.0, '01:17', '01:20', 2),
                ('ED', 10, 523.0, '03:00', '03:05', 2),
                ('SA', 11, 583.0, '03:57', '04:00', 2),
                ('JTJ', 12, 704.0, '05:38', '05:40', 2),
                ('KPD', 13, 788.0, '06:58', '07:00', 2),
                ('MAS', 14, 918.0, '10:00', '--:--', 2),
            ], q_mail),

            # --- Inter-State Tamil Nadu -> Kerala -> Karnataka Coastal Mail & Express ---
            ('12601', 'MGR Chennai Central - Mangaluru Mail', 'MAS', 'MAQ', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '20:10', 1),
                ('AJJ', 2, 69.0, '21:08', '21:10', 1),
                ('KPD', 3, 130.0, '21:58', '22:00', 1),
                ('JTJ', 4, 214.0, '23:18', '23:20', 1),
                ('SA', 5, 335.0, '00:57', '01:00', 2),
                ('ED', 6, 395.0, '01:55', '02:00', 2),
                ('TUP', 7, 445.0, '02:43', '02:45', 2),
                ('CBE', 8, 495.0, '03:42', '03:45', 2),
                ('PGT', 9, 550.0, '04:52', '04:55', 2),
                ('SRR', 10, 594.0, '05:50', '05:55', 2),
                ('TIR', 11, 639.0, '06:34', '06:35', 2),
                ('CLT', 12, 680.0, '07:22', '07:25', 2),
                ('BDJ', 13, 727.0, '08:04', '08:05', 2),
                ('TLY', 14, 749.0, '08:29', '08:30', 2),
                ('CAN', 15, 770.0, '09:02', '09:05', 2),
                ('KGQ', 16, 842.0, '10:29', '10:30', 2),
                ('MAQ', 17, 889.0, '12:06', '--:--', 2),
            ], q_mail),
            ('12602', 'Mangaluru Central - MGR Chennai Central Mail', 'MAQ', 'MAS', 'Daily', [
                ('MAQ', 1, 0.0, '--:--', '13:55', 1),
                ('KGQ', 2, 47.0, '14:34', '14:35', 1),
                ('CAN', 3, 119.0, '15:57', '16:00', 1),
                ('TLY', 4, 140.0, '16:19', '16:20', 1),
                ('BDJ', 5, 162.0, '16:44', '16:45', 1),
                ('CLT', 6, 209.0, '17:32', '17:35', 1),
                ('TIR', 7, 250.0, '18:19', '18:20', 1),
                ('SRR', 8, 295.0, '19:15', '19:20', 1),
                ('PGT', 9, 339.0, '20:17', '20:20', 1),
                ('CBE', 10, 394.0, '21:37', '21:40', 1),
                ('TUP', 11, 444.0, '22:23', '22:25', 1),
                ('ED', 12, 494.0, '23:15', '23:20', 1),
                ('SA', 13, 554.0, '00:17', '00:20', 2),
                ('JTJ', 14, 675.0, '02:08', '02:10', 2),
                ('KPD', 15, 759.0, '03:28', '03:30', 2),
                ('AJJ', 16, 820.0, '04:28', '04:30', 2),
                ('MAS', 17, 889.0, '06:10', '--:--', 2),
            ], q_mail),

            ('12685', 'MGR Chennai Central - Mangaluru Superfast Express', 'MAS', 'MAQ', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '17:00', 1),
                ('KPD', 2, 130.0, '18:38', '18:40', 1),
                ('SA', 3, 335.0, '21:32', '21:35', 1),
                ('ED', 4, 395.0, '22:30', '22:35', 1),
                ('PGT', 5, 495.0, '00:47', '00:50', 2),
                ('SRR', 6, 539.0, '01:40', '01:45', 2),
                ('TIR', 7, 584.0, '02:24', '02:25', 2),
                ('CLT', 8, 625.0, '03:07', '03:10', 2),
                ('BDJ', 9, 672.0, '03:49', '03:50', 2),
                ('TLY', 10, 694.0, '04:09', '04:10', 2),
                ('CAN', 11, 715.0, '04:37', '04:40', 2),
                ('PAY', 12, 748.0, '05:09', '05:10', 2),
                ('KGQ', 13, 800.0, '05:54', '05:55', 2),
                ('MAQ', 14, 847.0, '07:20', '--:--', 2),
            ], q_mail),
            ('12686', 'Mangaluru Central - MGR Chennai Central Superfast Express', 'MAQ', 'MAS', 'Daily', [
                ('MAQ', 1, 0.0, '--:--', '16:55', 1),
                ('KGQ', 2, 47.0, '17:34', '17:35', 1),
                ('PAY', 3, 99.0, '18:14', '18:15', 1),
                ('CAN', 4, 132.0, '18:57', '19:00', 1),
                ('TLY', 5, 153.0, '19:19', '19:20', 1),
                ('BDJ', 6, 175.0, '19:39', '19:40', 1),
                ('CLT', 7, 222.0, '20:27', '20:30', 1),
                ('TIR', 8, 263.0, '21:09', '21:10', 1),
                ('SRR', 9, 308.0, '22:15', '22:20', 1),
                ('PGT', 10, 352.0, '23:17', '23:20', 1),
                ('ED', 11, 452.0, '01:40', '01:45', 2),
                ('SA', 12, 512.0, '02:37', '02:40', 2),
                ('KPD', 13, 717.0, '05:33', '05:35', 2),
                ('MAS', 14, 847.0, '08:05', '--:--', 2),
            ], q_mail),

            ('22637', 'West Coast Superfast Express', 'MAS', 'MAQ', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '13:25', 1),
                ('AJJ', 2, 69.0, '14:18', '14:20', 1),
                ('KPD', 3, 130.0, '15:08', '15:10', 1),
                ('SA', 4, 335.0, '17:57', '18:00', 1),
                ('ED', 5, 395.0, '18:55', '19:00', 1),
                ('TUP', 6, 445.0, '19:43', '19:45', 1),
                ('CBE', 7, 495.0, '20:42', '20:45', 1),
                ('PGT', 8, 550.0, '21:57', '22:00', 1),
                ('SRR', 9, 594.0, '22:50', '22:55', 1),
                ('TIR', 10, 639.0, '23:39', '23:40', 1),
                ('CLT', 11, 680.0, '00:27', '00:30', 2),
                ('CAN', 12, 770.0, '02:02', '02:05', 2),
                ('KGQ', 13, 842.0, '03:19', '03:20', 2),
                ('MAQ', 14, 889.0, '05:15', '--:--', 2),
            ], q_mail),
            ('22638', 'Mangaluru Central - MGR Chennai Central West Coast SF Express', 'MAQ', 'MAS', 'Daily', [
                ('MAQ', 1, 0.0, '--:--', '23:45', 1),
                ('KGQ', 2, 47.0, '00:24', '00:25', 2),
                ('CAN', 3, 119.0, '01:32', '01:35', 2),
                ('CLT', 4, 209.0, '03:07', '03:10', 2),
                ('TIR', 5, 250.0, '03:49', '03:50', 2),
                ('SRR', 6, 295.0, '04:40', '04:45', 2),
                ('PGT', 7, 339.0, '05:37', '05:40', 2),
                ('CBE', 8, 394.0, '07:05', '07:10', 2),
                ('TUP', 9, 444.0, '07:53', '07:55', 2),
                ('ED', 10, 494.0, '08:45', '08:50', 2),
                ('SA', 11, 554.0, '09:47', '09:50', 2),
                ('KPD', 12, 759.0, '13:08', '13:10', 2),
                ('AJJ', 13, 820.0, '14:08', '14:10', 2),
                ('MAS', 14, 889.0, '16:00', '--:--', 2),
            ], q_mail),

            ('16127', 'Chennai Egmore - Guruvayur Express', 'MS', 'GUV', 'Daily', [
                ('MS', 1, 0.0, '--:--', '09:45', 1),
                ('TBM', 2, 25.0, '10:13', '10:15', 1),
                ('CGL', 3, 56.0, '10:43', '10:45', 1),
                ('VM', 4, 159.0, '12:15', '12:20', 1),
                ('VRI', 5, 214.0, '13:03', '13:05', 1),
                ('TPJ', 6, 336.0, '14:50', '14:55', 1),
                ('DG', 7, 431.0, '16:02', '16:05', 1),
                ('MDU', 8, 497.0, '17:25', '17:30', 1),
                ('VPT', 9, 540.0, '18:13', '18:15', 1),
                ('TEN', 10, 653.0, '20:40', '20:45', 1),
                ('NCJ', 11, 726.0, '22:15', '22:20', 1),
                ('TVC', 12, 797.0, '23:55', '00:05', 2),
                ('QLN', 13, 862.0, '01:10', '01:15', 2),
                ('KYJ', 14, 903.0, '01:53', '01:55', 2),
                ('ALLP', 15, 947.0, '02:22', '02:25', 2),
                ('ERS', 16, 1004.0, '03:45', '03:50', 2),
                ('TCR', 17, 1078.0, '05:15', '05:18', 2),
                ('GUV', 18, 1101.0, '06:40', '--:--', 2),
            ], q_mail_2s),
            ('16128', 'Guruvayur - Chennai Egmore Express', 'GUV', 'MS', 'Daily', [
                ('GUV', 1, 0.0, '--:--', '23:15', 1),
                ('TCR', 2, 23.0, '23:40', '23:43', 1),
                ('ERS', 3, 97.0, '01:15', '01:20', 2),
                ('ALLP', 4, 154.0, '02:17', '02:20', 2),
                ('KYJ', 5, 198.0, '02:58', '03:00', 2),
                ('QLN', 6, 239.0, '03:32', '03:35', 2),
                ('TVC', 7, 304.0, '05:10', '05:15', 2),
                ('NCJ', 8, 375.0, '06:50', '06:55', 2),
                ('TEN', 9, 448.0, '08:35', '08:40', 2),
                ('VPT', 10, 561.0, '10:08', '10:10', 2),
                ('MDU', 11, 604.0, '11:15', '11:20', 2),
                ('DG', 12, 670.0, '12:17', '12:20', 2),
                ('TPJ', 13, 765.0, '13:40', '13:45', 2),
                ('VRI', 14, 887.0, '15:43', '15:45', 2),
                ('VM', 15, 942.0, '16:55', '17:00', 2),
                ('CGL', 16, 1045.0, '18:53', '18:55', 2),
                ('TBM', 17, 1076.0, '19:28', '19:30', 2),
                ('MS', 18, 1101.0, '20:35', '--:--', 2),
            ], q_mail_2s),

            ('16101', 'Tambaram - Kollam Express (via Sengottai)', 'TBM', 'QLN', 'Daily', [
                ('TBM', 1, 0.0, '--:--', '17:00', 1),
                ('CGL', 2, 31.0, '17:28', '17:30', 1),
                ('VM', 3, 134.0, '19:00', '19:05', 1),
                ('VRI', 4, 189.0, '19:48', '19:50', 1),
                ('TPJ', 5, 311.0, '21:40', '21:45', 1),
                ('DG', 6, 406.0, '22:52', '22:55', 1),
                ('MDU', 7, 472.0, '00:05', '00:10', 2),
                ('VPT', 8, 515.0, '00:53', '00:55', 2),
                ('RJPM', 9, 570.0, '01:58', '02:00', 2),
                ('TSI', 10, 623.0, '03:05', '03:07', 2),
                ('SCT', 11, 631.0, '03:30', '03:35', 2),
                ('PUU', 12, 694.0, '05:25', '05:30', 2),
                ('KKZ', 13, 718.0, '06:04', '06:05', 2),
                ('QLN', 14, 739.0, '07:00', '--:--', 2),
            ], q_mail),
            ('16102', 'Kollam - Tambaram Express (via Sengottai)', 'QLN', 'TBM', 'Daily', [
                ('QLN', 1, 0.0, '--:--', '16:00', 1),
                ('KKZ', 2, 21.0, '16:29', '16:30', 1),
                ('PUU', 3, 45.0, '17:05', '17:10', 1),
                ('SCT', 4, 108.0, '19:15', '19:20', 1),
                ('TSI', 5, 116.0, '19:33', '19:35', 1),
                ('RJPM', 6, 169.0, '20:38', '20:40', 1),
                ('VPT', 7, 224.0, '21:33', '21:35', 1),
                ('MDU', 8, 267.0, '22:35', '22:40', 1),
                ('DG', 9, 333.0, '23:47', '23:50', 1),
                ('TPJ', 10, 428.0, '01:05', '01:10', 2),
                ('VRI', 11, 550.0, '02:53', '02:55', 2),
                ('VM', 12, 605.0, '04:00', '04:05', 2),
                ('CGL', 13, 708.0, '05:28', '05:30', 2),
                ('TBM', 14, 739.0, '06:05', '--:--', 2),
            ], q_mail),

            # --- Inter-State Karnataka <-> Kerala & Tamil Nadu Corridors ---
            ('12677', 'KSR Bengaluru - Ernakulam Intercity SF Express', 'SBC', 'ERS', 'Daily', [
                ('SBC', 1, 0.0, '--:--', '06:15', 1),
                ('BNC', 2, 5.0, '06:25', '06:27', 1),
                ('CRLM', 3, 21.0, '06:46', '06:47', 1),
                ('HSRA', 4, 59.0, '07:19', '07:20', 1),
                ('DPJ', 5, 151.0, '08:38', '08:40', 1),
                ('SA', 6, 219.0, '10:02', '10:05', 1),
                ('SGE', 7, 260.0, '10:44', '10:45', 1),
                ('ED', 8, 279.0, '11:20', '11:30', 1),
                ('TUP', 9, 329.0, '12:13', '12:15', 1),
                ('CBE', 10, 379.0, '13:07', '13:10', 1),
                ('PGT', 11, 434.0, '14:10', '14:13', 1),
                ('TCR', 12, 512.0, '15:17', '15:20', 1),
                ('AWY', 13, 567.0, '16:08', '16:10', 1),
                ('ERS', 14, 586.0, '16:55', '--:--', 1),
            ], q_ic),
            ('12678', 'Ernakulam - KSR Bengaluru Intercity SF Express', 'ERS', 'SBC', 'Daily', [
                ('ERS', 1, 0.0, '--:--', '09:10', 1),
                ('AWY', 2, 19.0, '09:33', '09:35', 1),
                ('TCR', 3, 74.0, '10:18', '10:20', 1),
                ('PGT', 4, 152.0, '11:32', '11:35', 1),
                ('CBE', 5, 207.0, '12:42', '12:45', 1),
                ('TUP', 6, 257.0, '13:33', '13:35', 1),
                ('ED', 7, 307.0, '14:20', '14:35', 1),
                ('SGE', 8, 326.0, '14:58', '15:00', 1),
                ('SA', 9, 367.0, '15:32', '15:40', 1),
                ('DPJ', 10, 435.0, '16:38', '16:40', 1),
                ('HSRA', 11, 527.0, '18:13', '18:15', 1),
                ('CRLM', 12, 565.0, '18:47', '18:48', 1),
                ('BNC', 13, 581.0, '19:18', '19:20', 1),
                ('SBC', 14, 586.0, '19:50', '--:--', 1),
            ], q_ic),

            ('16525', 'Kanniyakumari - KSR Bengaluru Island Express', 'CAPE', 'SBC', 'Daily', [
                ('CAPE', 1, 0.0, '--:--', '10:10', 1),
                ('NCJ', 2, 16.0, '10:25', '10:30', 1),
                ('TVC', 3, 87.0, '12:35', '12:40', 1),
                ('QLN', 4, 152.0, '13:52', '13:55', 1),
                ('KYJ', 5, 193.0, '14:38', '14:40', 1),
                ('CNGR', 6, 213.0, '15:08', '15:10', 1),
                ('KTYM', 7, 248.0, '16:17', '16:20', 1),
                ('ERN', 8, 308.0, '17:40', '17:45', 1),
                ('TCR', 9, 382.0, '18:57', '19:00', 1),
                ('PGT', 10, 457.0, '20:02', '20:05', 1),
                ('CBE', 11, 512.0, '21:22', '21:25', 1),
                ('TUP', 12, 562.0, '22:13', '22:15', 1),
                ('ED', 13, 612.0, '23:20', '23:25', 1),
                ('SA', 14, 672.0, '00:22', '00:25', 2),
                ('BWT', 15, 873.0, '03:39', '03:40', 2),
                ('KJM', 16, 929.0, '05:18', '05:20', 2),
                ('BNC', 17, 939.0, '06:08', '06:10', 2),
                ('SBC', 18, 944.0, '07:00', '--:--', 2),
            ], q_mail),
            ('16526', 'KSR Bengaluru - Kanniyakumari Island Express', 'SBC', 'CAPE', 'Daily', [
                ('SBC', 1, 0.0, '--:--', '20:10', 1),
                ('BNC', 2, 5.0, '20:20', '20:22', 1),
                ('KJM', 3, 15.0, '20:36', '20:38', 1),
                ('BWT', 4, 71.0, '21:23', '21:25', 1),
                ('SA', 5, 272.0, '00:27', '00:30', 2),
                ('ED', 6, 332.0, '01:25', '01:30', 2),
                ('TUP', 7, 382.0, '02:13', '02:15', 2),
                ('CBE', 8, 432.0, '02:57', '03:00', 2),
                ('PGT', 9, 487.0, '04:20', '04:30', 2),
                ('TCR', 10, 562.0, '05:32', '05:35', 2),
                ('ERN', 11, 636.0, '06:35', '06:40', 2),
                ('KTYM', 12, 696.0, '07:50', '07:53', 2),
                ('CNGR', 13, 731.0, '08:30', '08:32', 2),
                ('KYJ', 14, 751.0, '08:55', '08:57', 2),
                ('QLN', 15, 792.0, '10:02', '10:05', 2),
                ('TVC', 16, 857.0, '11:15', '11:20', 2),
                ('NCJ', 17, 928.0, '13:00', '13:05', 2),
                ('CAPE', 18, 944.0, '14:50', '--:--', 2),
            ], q_mail),

            ('16315', 'Mysuru - Thiruvananthapuram North Express', 'MYS', 'TVCN', 'Daily', [
                ('MYS', 1, 0.0, '--:--', '13:15', 1),
                ('MYA', 2, 45.0, '13:53', '13:55', 1),
                ('SBC', 3, 140.0, '16:15', '16:25', 1),
                ('BNC', 4, 145.0, '16:36', '16:38', 1),
                ('KJM', 5, 155.0, '16:51', '16:53', 1),
                ('BWT', 6, 211.0, '17:43', '17:45', 1),
                ('SA', 7, 412.0, '21:12', '21:15', 1),
                ('ED', 8, 472.0, '22:15', '22:20', 1),
                ('CBE', 9, 572.0, '00:12', '00:15', 2),
                ('PGT', 10, 627.0, '01:22', '01:25', 2),
                ('TCR', 11, 702.0, '02:32', '02:35', 2),
                ('ERS', 12, 776.0, '04:05', '04:10', 2),
                ('ALLP', 13, 833.0, '05:12', '05:15', 2),
                ('KYJ', 14, 877.0, '06:03', '06:05', 2),
                ('QLN', 15, 918.0, '06:52', '06:55', 2),
                ('TVCN', 16, 976.0, '09:15', '--:--', 2),
            ], q_mail),
            ('16316', 'Thiruvananthapuram North - Mysuru Express', 'TVCN', 'MYS', 'Daily', [
                ('TVCN', 1, 0.0, '--:--', '16:45', 1),
                ('QLN', 2, 58.0, '17:42', '17:45', 1),
                ('KYJ', 3, 99.0, '18:23', '18:25', 1),
                ('ALLP', 4, 143.0, '19:12', '19:15', 1),
                ('ERS', 5, 200.0, '20:30', '20:35', 1),
                ('TCR', 6, 274.0, '21:57', '22:00', 1),
                ('PGT', 7, 349.0, '23:12', '23:15', 1),
                ('CBE', 8, 404.0, '00:25', '00:30', 2),
                ('ED', 9, 504.0, '02:15', '02:20', 2),
                ('SA', 10, 564.0, '03:17', '03:20', 2),
                ('BWT', 11, 765.0, '06:28', '06:30', 2),
                ('KJM', 12, 821.0, '07:28', '07:30', 2),
                ('BNC', 13, 831.0, '07:48', '07:50', 2),
                ('SBC', 14, 836.0, '08:25', '08:35', 2),
                ('MYA', 15, 931.0, '10:08', '10:10', 2),
                ('MYS', 16, 976.0, '11:45', '--:--', 2),
            ], q_mail),

            ('16527', 'Yesvantpur - Kannur Express', 'YPR', 'CAN', 'Daily', [
                ('YPR', 1, 0.0, '--:--', '20:00', 1),
                ('KJM', 2, 22.0, '20:33', '20:35', 1),
                ('BWT', 3, 78.0, '21:28', '21:30', 1),
                ('SA', 4, 279.0, '00:37', '00:40', 2),
                ('ED', 5, 339.0, '01:40', '01:45', 2),
                ('CBE', 6, 439.0, '03:22', '03:25', 2),
                ('PGT', 7, 494.0, '04:37', '04:40', 2),
                ('SRR', 8, 538.0, '05:35', '05:40', 2),
                ('TIR', 9, 583.0, '06:24', '06:25', 2),
                ('CLT', 10, 624.0, '07:12', '07:15', 2),
                ('TLY', 11, 693.0, '08:29', '08:30', 2),
                ('CAN', 12, 714.0, '09:45', '--:--', 2),
            ], q_mail),
            ('16528', 'Kannur - Yesvantpur Express', 'CAN', 'YPR', 'Daily', [
                ('CAN', 1, 0.0, '--:--', '18:05', 1),
                ('TLY', 2, 21.0, '18:24', '18:25', 1),
                ('CLT', 3, 90.0, '19:42', '19:45', 1),
                ('TIR', 4, 131.0, '20:29', '20:30', 1),
                ('SRR', 5, 176.0, '21:30', '21:35', 1),
                ('PGT', 6, 220.0, '22:32', '22:35', 1),
                ('CBE', 7, 275.0, '23:55', '00:00', 2),
                ('ED', 8, 375.0, '01:35', '01:40', 2),
                ('SA', 9, 435.0, '02:37', '02:40', 2),
                ('BWT', 10, 636.0, '05:43', '05:45', 2),
                ('KJM', 11, 692.0, '06:48', '06:50', 2),
                ('YPR', 12, 714.0, '08:05', '--:--', 2),
            ], q_mail),

            ('16517', 'KSR Bengaluru - Kannur Express (via Mysuru & Mangaluru)', 'SBC', 'CAN', 'Mon,Tue,Sun', [
                ('SBC', 1, 0.0, '--:--', '20:30', 1),
                ('MYA', 2, 93.0, '22:08', '22:10', 1),
                ('MYS', 3, 139.0, '23:10', '23:25', 1),
                ('HAS', 4, 258.0, '01:40', '01:45', 2),
                ('SKLR', 5, 300.0, '02:45', '02:55', 2),
                ('SBHR', 6, 355.0, '05:10', '05:12', 2),
                ('MAJN', 7, 439.0, '07:20', '07:25', 2),
                ('MAQ', 8, 445.0, '08:15', '08:40', 2),
                ('KGQ', 9, 492.0, '09:24', '09:25', 2),
                ('PAY', 10, 544.0, '10:09', '10:10', 2),
                ('CAN', 11, 577.0, '11:25', '--:--', 2),
            ], q_mail),
            ('16518', 'Kannur - KSR Bengaluru Express (via Mangaluru & Mysuru)', 'CAN', 'SBC', 'Tue,Thu,Sun', [
                ('CAN', 1, 0.0, '--:--', '17:00', 1),
                ('PAY', 2, 33.0, '17:29', '17:30', 1),
                ('KGQ', 3, 85.0, '18:19', '18:20', 1),
                ('MAQ', 4, 132.0, '19:45', '20:10', 1),
                ('MAJN', 5, 138.0, '20:30', '20:35', 1),
                ('SBHR', 6, 222.0, '22:30', '22:32', 1),
                ('SKLR', 7, 277.0, '01:05', '01:15', 2),
                ('HAS', 8, 319.0, '02:20', '02:25', 2),
                ('MYS', 9, 438.0, '04:55', '05:10', 2),
                ('MYA', 10, 484.0, '05:53', '05:55', 2),
                ('SBC', 11, 577.0, '08:00', '--:--', 2),
            ], q_mail),

            # --- Chennai <-> Bengaluru / Mysuru & Intra-Karnataka Corridors ---
            ('12609', 'MGR Chennai Central - KSR Bengaluru Intercity SF Express', 'MAS', 'SBC', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '13:35', 1),
                ('AJJ', 2, 69.0, '14:28', '14:30', 1),
                ('KPD', 3, 130.0, '15:18', '15:20', 1),
                ('JTJ', 4, 214.0, '16:38', '16:40', 1),
                ('BWT', 5, 289.0, '17:44', '17:45', 1),
                ('KJM', 6, 345.0, '18:56', '18:58', 1),
                ('BNC', 7, 355.0, '19:10', '19:12', 1),
                ('SBC', 8, 360.0, '19:45', '--:--', 1),
            ], q_ic),
            ('12610', 'KSR Bengaluru - MGR Chennai Central Intercity SF Express', 'SBC', 'MAS', 'Daily', [
                ('SBC', 1, 0.0, '--:--', '08:00', 1),
                ('BNC', 2, 5.0, '08:11', '08:12', 1),
                ('KJM', 3, 15.0, '08:24', '08:25', 1),
                ('BWT', 4, 71.0, '09:20', '09:21', 1),
                ('JTJ', 5, 146.0, '10:58', '11:00', 1),
                ('KPD', 6, 230.0, '12:08', '12:10', 1),
                ('AJJ', 7, 291.0, '13:03', '13:05', 1),
                ('MAS', 8, 360.0, '14:30', '--:--', 1),
            ], q_ic),

            ('12607', 'Lalbagh Superfast Express', 'MAS', 'SBC', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '15:30', 1),
                ('AJJ', 2, 69.0, '16:23', '16:25', 1),
                ('KPD', 3, 130.0, '17:13', '17:15', 1),
                ('JTJ', 4, 214.0, '18:38', '18:40', 1),
                ('BWT', 5, 291.0, '19:43', '19:45', 1),
                ('KJM', 6, 347.0, '20:48', '20:50', 1),
                ('BNC', 7, 357.0, '21:10', '21:12', 1),
                ('SBC', 8, 362.0, '21:55', '--:--', 1),
            ], q_ic),
            ('12608', 'KSR Bengaluru - MGR Chennai Central Lalbagh SF Express', 'SBC', 'MAS', 'Daily', [
                ('SBC', 1, 0.0, '--:--', '06:25', 1),
                ('BNC', 2, 5.0, '06:35', '06:37', 1),
                ('KJM', 3, 15.0, '06:48', '06:50', 1),
                ('BWT', 4, 71.0, '07:43', '07:45', 1),
                ('JTJ', 5, 148.0, '08:53', '08:55', 1),
                ('KPD', 6, 232.0, '10:03', '10:05', 1),
                ('AJJ', 7, 293.0, '10:53', '10:55', 1),
                ('MAS', 8, 362.0, '12:20', '--:--', 1),
            ], q_ic),

            ('12639', 'Brindavan Superfast Express', 'MAS', 'SBC', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '07:40', 1),
                ('AJJ', 2, 69.0, '08:33', '08:35', 1),
                ('KPD', 3, 130.0, '09:23', '09:25', 1),
                ('JTJ', 4, 214.0, '10:43', '10:45', 1),
                ('BWT', 5, 291.0, '11:48', '11:50', 1),
                ('KJM', 6, 347.0, '12:53', '12:55', 1),
                ('BNC', 7, 357.0, '13:13', '13:15', 1),
                ('SBC', 8, 362.0, '14:00', '--:--', 1),
            ], q_ic),
            ('12640', 'KSR Bengaluru - MGR Chennai Central Brindavan SF Express', 'SBC', 'MAS', 'Daily', [
                ('SBC', 1, 0.0, '--:--', '15:10', 1),
                ('BNC', 2, 5.0, '15:20', '15:22', 1),
                ('KJM', 3, 15.0, '15:33', '15:35', 1),
                ('BWT', 4, 71.0, '16:28', '16:30', 1),
                ('JTJ', 5, 148.0, '17:38', '17:40', 1),
                ('KPD', 6, 232.0, '18:53', '18:55', 1),
                ('AJJ', 7, 293.0, '19:48', '19:50', 1),
                ('MAS', 8, 362.0, '21:10', '--:--', 1),
            ], q_ic),

            ('16021', 'MGR Chennai Central - Mysuru Kaveri Express', 'MAS', 'MYS', 'Daily', [
                ('MAS', 1, 0.0, '--:--', '21:15', 1),
                ('AJJ', 2, 69.0, '22:13', '22:15', 1),
                ('KPD', 3, 130.0, '23:08', '23:10', 1),
                ('JTJ', 4, 214.0, '00:28', '00:30', 2),
                ('BWT', 5, 291.0, '01:58', '02:00', 2),
                ('KJM', 6, 347.0, '03:03', '03:05', 2),
                ('BNC', 7, 357.0, '03:20', '03:22', 2),
                ('SBC', 8, 362.0, '03:45', '03:55', 2),
                ('MYA', 9, 455.0, '05:33', '05:35', 2),
                ('MYS', 10, 500.0, '06:40', '--:--', 2),
            ], q_mail),
            ('16022', 'Mysuru - MGR Chennai Central Kaveri Express', 'MYS', 'MAS', 'Daily', [
                ('MYS', 1, 0.0, '--:--', '21:00', 1),
                ('MYA', 2, 45.0, '21:43', '21:45', 1),
                ('SBC', 3, 138.0, '23:40', '23:50', 1),
                ('BNC', 4, 143.0, '00:02', '00:04', 2),
                ('KJM', 5, 153.0, '00:18', '00:20', 2),
                ('BWT', 6, 209.0, '01:18', '01:20', 2),
                ('JTJ', 7, 286.0, '02:58', '03:00', 2),
                ('KPD', 8, 370.0, '04:18', '04:20', 2),
                ('AJJ', 9, 431.0, '05:13', '05:15', 2),
                ('MAS', 10, 500.0, '06:45', '--:--', 2),
            ], q_mail),

            ('12613', 'Mysuru - KSR Bengaluru Wodeyar Superfast Express', 'MYS', 'SBC', 'Daily', [
                ('MYS', 1, 0.0, '--:--', '11:30', 1),
                ('MYA', 2, 45.0, '12:08', '12:10', 1),
                ('SBC', 3, 139.0, '14:00', '--:--', 1),
            ], q_ic),
            ('12614', 'KSR Bengaluru - Mysuru Wodeyar Superfast Express', 'SBC', 'MYS', 'Daily', [
                ('SBC', 1, 0.0, '--:--', '15:15', 1),
                ('MYA', 2, 94.0, '16:33', '16:35', 1),
                ('MYS', 3, 139.0, '17:45', '--:--', 1),
            ], q_ic),

            ('16595', 'Panchaganga Superfast Express', 'SBC', 'KAWR', 'Daily', [
                ('SBC', 1, 0.0, '--:--', '18:50', 1),
                ('YPR', 2, 6.0, '19:01', '19:02', 1),
                ('HAS', 3, 192.0, '22:15', '22:20', 1),
                ('SKLR', 4, 234.0, '23:15', '23:25', 1),
                ('SBHR', 5, 289.0, '01:40', '01:42', 2),
                ('MAJN', 6, 351.0, '03:15', '03:20', 2),
                ('UD', 7, 413.0, '04:30', '04:32', 2),
                ('KUDA', 8, 445.0, '05:00', '05:02', 2),
                ('BYNR', 9, 479.0, '05:32', '05:34', 2),
                ('KT', 10, 549.0, '06:36', '06:38', 2),
                ('KAWR', 11, 609.0, '08:25', '--:--', 2),
            ], q_mail),
            ('16596', 'Karwar - KSR Bengaluru Panchaganga SF Express', 'KAWR', 'SBC', 'Daily', [
                ('KAWR', 1, 0.0, '--:--', '18:00', 1),
                ('KT', 2, 60.0, '18:48', '18:50', 1),
                ('BYNR', 3, 130.0, '19:50', '19:52', 1),
                ('KUDA', 4, 164.0, '20:18', '20:20', 1),
                ('UD', 5, 196.0, '20:50', '20:52', 1),
                ('MAJN', 6, 258.0, '22:30', '22:35', 1),
                ('SBHR', 7, 320.0, '23:55', '23:57', 1),
                ('SKLR', 8, 375.0, '02:15', '02:25', 2),
                ('HAS', 9, 417.0, '03:20', '03:25', 2),
                ('YPR', 10, 603.0, '06:43', '06:45', 2),
                ('SBC', 11, 609.0, '07:15', '--:--', 2),
            ], q_mail),

            ('16515', 'Yesvantpur - Karwar Express', 'YPR', 'KAWR', 'Mon,Wed,Fri', [
                ('YPR', 1, 0.0, '--:--', '07:00', 1),
                ('HAS', 2, 186.0, '10:05', '10:10', 1),
                ('SKLR', 3, 228.0, '11:05', '11:15', 1),
                ('SBHR', 4, 283.0, '13:35', '13:37', 1),
                ('MAJN', 5, 367.0, '16:15', '16:25', 1),
                ('UD', 6, 449.0, '17:58', '18:00', 1),
                ('KUDA', 7, 485.0, '18:38', '18:40', 1),
                ('BYNR', 8, 531.0, '19:22', '19:24', 1),
                ('KT', 9, 691.0, '21:18', '21:20', 1),
                ('KAWR', 10, 761.0, '23:10', '--:--', 1),
            ], q_ic),
            ('16516', 'Karwar - Yesvantpur Express', 'KAWR', 'YPR', 'Tue,Thu,Sat', [
                ('KAWR', 1, 0.0, '--:--', '05:30', 1),
                ('KT', 2, 70.0, '06:28', '06:30', 1),
                ('BYNR', 3, 230.0, '08:18', '08:20', 1),
                ('KUDA', 4, 276.0, '09:00', '09:02', 1),
                ('UD', 5, 312.0, '09:38', '09:40', 1),
                ('MAJN', 6, 394.0, '11:25', '11:35', 1),
                ('SBHR', 7, 478.0, '13:20', '13:22', 1),
                ('SKLR', 8, 533.0, '15:50', '16:00', 1),
                ('HAS', 9, 575.0, '17:05', '17:10', 1),
                ('YPR', 10, 761.0, '20:50', '--:--', 1),
            ], q_ic),

            ('16589', 'KSR Bengaluru - Belagavi Rani Chennamma SF Express', 'SBC', 'BGM', 'Daily', [
                ('SBC', 1, 0.0, '--:--', '23:00', 1),
                ('YPR', 2, 6.0, '23:11', '23:12', 1),
                ('TK', 3, 70.0, '00:08', '00:10', 2),
                ('ASK', 4, 166.0, '01:50', '01:53', 2),
                ('DVG', 5, 326.0, '03:58', '04:00', 2),
                ('UBL', 6, 470.0, '06:00', '06:10', 2),
                ('DWR', 7, 490.0, '06:33', '06:35', 2),
                ('BGM', 8, 612.0, '08:30', '--:--', 2),
            ], q_mail),
            ('16590', 'Belagavi - KSR Bengaluru Rani Chennamma SF Express', 'BGM', 'SBC', 'Daily', [
                ('BGM', 1, 0.0, '--:--', '18:50', 1),
                ('DWR', 2, 122.0, '20:53', '20:55', 1),
                ('UBL', 3, 142.0, '21:30', '21:40', 1),
                ('DVG', 4, 286.0, '23:33', '23:35', 1),
                ('ASK', 5, 446.0, '01:45', '01:48', 2),
                ('TK', 6, 542.0, '03:48', '03:50', 2),
                ('YPR', 7, 606.0, '05:40', '05:42', 2),
                ('SBC', 8, 612.0, '06:15', '--:--', 2),
            ], q_mail),

            ('12725', 'KSR Bengaluru - Dharwad Siddhaganga Intercity SF Express', 'SBC', 'DWR', 'Daily', [
                ('SBC', 1, 0.0, '--:--', '13:00', 1),
                ('YPR', 2, 6.0, '13:11', '13:13', 1),
                ('TK', 3, 70.0, '14:03', '14:05', 1),
                ('ASK', 4, 166.0, '15:30', '15:32', 1),
                ('DVG', 5, 326.0, '17:58', '18:00', 1),
                ('UBL', 6, 470.0, '20:50', '21:00', 1),
                ('DWR', 7, 490.0, '21:40', '--:--', 1),
            ], q_ic),
            ('12726', 'Dharwad - KSR Bengaluru Siddhaganga Intercity SF Express', 'DWR', 'SBC', 'Daily', [
                ('DWR', 1, 0.0, '--:--', '05:35', 1),
                ('UBL', 2, 20.0, '05:55', '06:05', 1),
                ('DVG', 3, 164.0, '08:13', '08:15', 1),
                ('ASK', 4, 324.0, '10:48', '10:50', 1),
                ('TK', 5, 420.0, '12:28', '12:30', 1),
                ('YPR', 6, 484.0, '13:45', '13:47', 1),
                ('SBC', 7, 490.0, '14:15', '--:--', 1),
            ], q_ic),

            ('16205', 'Talguppa - Mysuru Intercity Express', 'TLGP', 'MYS', 'Daily', [
                ('TLGP', 1, 0.0, '--:--', '14:50', 1),
                ('SMET', 2, 98.0, '16:28', '16:30', 1),
                ('ASK', 3, 204.0, '18:20', '18:25', 1),
                ('HAS', 4, 251.0, '19:15', '19:20', 1),
                ('MYA', 5, 328.0, '21:03', '21:05', 1),
                ('MYS', 6, 373.0, '22:30', '--:--', 1),
            ], q_ic),
            ('16206', 'Mysuru - Talguppa Intercity Express', 'MYS', 'TLGP', 'Daily', [
                ('MYS', 1, 0.0, '--:--', '06:00', 1),
                ('MYA', 2, 45.0, '06:38', '06:40', 1),
                ('HAS', 3, 122.0, '08:30', '08:35', 1),
                ('ASK', 4, 169.0, '09:30', '09:35', 1),
                ('SMET', 5, 275.0, '11:25', '11:30', 1),
                ('TLGP', 6, 373.0, '13:25', '--:--', 1),
            ], q_ic),
        ]

        # Validate zero missing station codes upfront
        for t_num, t_name, src, dst, days, routes, quotas in trains_def:
            assert src in st_map, f"Missing source station {src} for train {t_num}"
            assert dst in st_map, f"Missing destination station {dst} for train {t_num}"
            for st_code, *_ in routes:
                assert st_code in st_map, f"Missing stop station {st_code} for train {t_num}"

        existing_trains = {t.train_number: t for t in Train.query.all()}
        created_trains = []
        train_meta = {}
        for t_num, t_name, src, dst, days, routes, quotas in trains_def:
            train_meta[t_num] = (routes, quotas)
            if t_num not in existing_trains:
                tr = Train(
                    train_number=t_num,
                    name=t_name,
                    source_station_id=st_map[src].id,
                    destination_station_id=st_map[dst].id,
                    operating_days=days,
                    is_active=True
                )
                created_trains.append(tr)

        if created_trains:
            db.session.add_all(created_trains)
            db.session.commit()

        train_by_num = {t.train_number: t for t in Train.query.all()}

        # Insert RouteStations & CoachQuotaConfigs in clean batches
        existing_route_train_ids = {r[0] for r in db.session.query(RouteStation.train_id).distinct().all()}
        existing_quota_train_ids = {q[0] for q in db.session.query(CoachQuotaConfig.train_id).distinct().all()}

        route_objs = []
        quota_objs = []
        for t_num, (routes, quotas) in train_meta.items():
            tr = train_by_num.get(t_num)
            if not tr:
                continue
            if tr.id not in existing_route_train_ids:
                for st_code, stop_num, dist, arr, dep, day_num in routes:
                    route_objs.append(RouteStation(
                        train_id=tr.id,
                        station_id=st_map[st_code].id,
                        stop_number=stop_num,
                        distance_km=dist,
                        arrival_time=arr,
                        departure_time=dep,
                        day_number=day_num
                    ))
            if tr.id not in existing_quota_train_ids:
                for travel_class, total_cnf, total_rac, total_wl, base_fare in quotas:
                    quota_objs.append(CoachQuotaConfig(
                        train_id=tr.id,
                        travel_class=travel_class,
                        total_cnf_seats=total_cnf,
                        total_rac_seats=total_rac,
                        total_wl_seats=total_wl,
                        base_fare_per_km=base_fare
                    ))

        if route_objs:
            db.session.add_all(route_objs)
        if quota_objs:
            db.session.add_all(quota_objs)
        db.session.commit()
        print(f"--> Seeded {len(train_by_num)} KL/TN/KA trains, {len(route_objs)} route halts, {len(quota_objs)} coach quotas.")

        # 4. Seed Real-World Pre-Existing Bookings across Today + Next 14 Days
        if Booking.query.first() is not None:
            print("--> Bookings already exist in database. Skipping duplicate booking seed.")
            return True

        print("--> Seeding real-world IRCTC bookings (CNF, RAC, WL, Tatkal, Vikalp, Insurance & Prepared Charts)...")

        # Load fresh train routes and configs in memory once
        all_routes_by_tid = {}
        for r in RouteStation.query.order_by(RouteStation.train_id, RouteStation.stop_number).all():
            all_routes_by_tid.setdefault(r.train_id, []).append(r)
        all_configs_by_tid = {}
        for cfg in CoachQuotaConfig.query.all():
            all_configs_by_tid.setdefault(cfg.train_id, []).append(cfg)

        passenger_pool = [
            ('Ajith Menon', 35, 'Male', 'Lower'),
            ('Kavya Krishnan', 28, 'Female', 'Upper'),
            ('Pranav Shetty', 42, 'Male', 'Side Lower'),
            ('Divya Nair', 31, 'Female', 'Lower'),
            ('Vigneshwaran R', 63, 'Male', 'Lower'),
            ('Sneha Gowda', 26, 'Female', 'Window'),
            ('Arvind Subramanian', 47, 'Male', 'Middle'),
            ('Nandini Deshpande', 59, 'Female', 'Lower'),
            ('Karthikeyan M', 33, 'Male', 'Upper'),
            ('Ashwini Hegde', 24, 'Female', 'Window'),
            ('Rohith Varma', 39, 'Male', 'Side Upper'),
            ('Gayathri Iyer', 66, 'Female', 'Lower'),
            ('Deepak Bhat', 44, 'Male', 'Lower'),
            ('Shruthi Kulkarni', 29, 'Female', 'Middle'),
            ('Vivek Nambiar', 51, 'Male', 'Side Lower'),
            ('Pooja Natarajan', 22, 'Female', 'Aisle'),
        ]

        # Vikalp alternate train pairings across KL, TN, KA corridors
        vikalp_pairs = {
            '20607': '12007', '12007': '20607',
            '20631': '20633', '20633': '20631',
            '12675': '12679', '12679': '12675',
            '12635': '22671', '22671': '12635',
            '16629': '16603', '16603': '16629',
            '12623': '12695', '12695': '12623',
            '12607': '12639', '12639': '12607',
            '16595': '16515', '16515': '16595',
            '20661': '12725', '12725': '20661',
        }

        channels = ['WEB', 'RAIL_CONNECT_APP', 'RAIL_CONNECT_APP', 'ASK_DISHA']
        pay_methods = ['UPI', 'UPI_AUTOPAY', 'EWALLET', 'CARD']

        # High-demand KL / TN / KA trunk trains carrying realistic live occupancy
        trunk_trains = [
            # Kerala
            '20631', '20633', '12075', '12081', '16603', '16629', '16649', '16301',
            # Tamil Nadu
            '20643', '22671', '12675', '12673', '12635', '12637', '12631', '12633', '12605', '22661',
            # Karnataka & Inter-state
            '20607', '12007', '20641', '20661', '12607', '12677', '16525', '12623', '12695', '16595', '16589'
        ]
        # Today (Day 0) morning/afternoon charted trains
        today_charted_trains = ['20607', '20631', '12075', '12675', '12635', '12007', '12607', '12677']

        pnr_seq = 4510000000
        policy_seq = 10000
        total_bookings = 0
        total_pax = 0
        total_cnf = 0
        total_rac = 0
        total_wl = 0
        today = date.today()

        # Day 0: Already-charted morning trains + upcoming evening uncharted trains
        day0_bookings = []
        day0_charts = []
        for idx_t, t_num in enumerate(today_charted_trains):
            tr = train_by_num.get(t_num)
            if not tr:
                continue
            routes = all_routes_by_tid.get(tr.id, [])
            configs = all_configs_by_tid.get(tr.id, [])
            if len(routes) < 2:
                continue
            src_r, dst_r = routes[0], routes[-1]
            dist = max(100.0, dst_r.distance_km - src_r.distance_km)
            booked_at = datetime.combine(today - timedelta(days=2), time(10 + idx_t % 8, 15))

            chart_total = 0
            chart_cnf = 0
            chart_rac = 0
            chart_wl_cancelled = 0

            for cfg in configs:
                t_class = cfg.travel_class
                # Leave 2 CNF seats vacant on Day 0 for Current Booking (CB) live testing on every second train
                leave_vacant = 2 if (idx_t % 2 == 0) else 0
                cnf_limit = max(2, cfg.total_cnf_seats - leave_vacant)
                rac_limit = cfg.total_rac_seats if leave_vacant == 0 else 0
                wl_limit = 2 if leave_vacant == 0 else 0

                target_pax = cnf_limit + rac_limit + wl_limit
                allocated = 0
                cnf_i = rac_i = wl_i = 0

                while allocated < target_pax:
                    chunk = min(2, target_pax - allocated)
                    pnr_seq += 1
                    u_obj = active_booking_users[(pnr_seq) % len(active_booking_users)]
                    fare = round(max(85.0, dist * cfg.base_fare_per_km) * chunk, 2)
                    ins_opted = (pnr_seq % 2 == 0)
                    pm = pay_methods[pnr_seq % len(pay_methods)]
                    b_obj = Booking(
                        pnr=str(pnr_seq),
                        user_id=u_obj.id,
                        train_id=tr.id,
                        from_station_id=src_r.station_id,
                        to_station_id=dst_r.station_id,
                        journey_date=today,
                        travel_class=t_class,
                        quota='GN',
                        total_fare=round(fare + (0.45 * chunk if ins_opted else 0.0), 2),
                        booking_time=booked_at,
                        status='BOOKED',
                        chart_prepared=True,
                        is_archived=False,
                        booking_channel=channels[pnr_seq % len(channels)],
                        payment_method=pm,
                        gateway_fee=0.0 if pm in ('UPI', 'UPI_AUTOPAY', 'EWALLET') else round(fare * 0.015, 2),
                        travel_insurance_opted=ins_opted,
                        insurance_premium=round(0.45 * chunk, 2) if ins_opted else 0.0,
                        loyalty_points_earned=max(1, int(fare // 100)),
                    )
                    pax_list = []
                    for _ in range(chunk):
                        pname, page, pgen, ppref = passenger_pool[(allocated + pnr_seq) % len(passenger_pool)]
                        allocated += 1
                        total_pax += 1
                        chart_total += 1
                        if cnf_i < cnf_limit:
                            cnf_i += 1
                            total_cnf += 1
                            chart_cnf += 1
                            pax_list.append(Passenger(
                                name=pname, age=page, gender=pgen, berth_preference=ppref,
                                booking_status='CNF', current_status='CNF',
                                coach_no=f"{_get_coach_prefix(t_class)}1", seat_no=cnf_i,
                                berth_type=_get_berth_type(t_class, cnf_i), is_cancelled=False
                            ))
                        elif rac_i < rac_limit:
                            rac_i += 1
                            total_rac += 1
                            chart_rac += 1
                            pax_list.append(Passenger(
                                name=pname, age=page, gender=pgen, berth_preference=ppref,
                                booking_status=f"RAC {rac_i}", current_status='RAC',
                                coach_no='RAC', seat_no=(rac_i + 1) // 2,
                                berth_type='Side Lower', rac_wl_number=rac_i, is_cancelled=False
                            ))
                        else:
                            wl_i += 1
                            chart_wl_cancelled += 1
                            pax_list.append(Passenger(
                                name=pname, age=page, gender=pgen, berth_preference=ppref,
                                booking_status=f"WL {wl_i}", current_status='CANCELLED',
                                coach_no='WL', seat_no=None,
                                berth_type='Auto-Refunded', rac_wl_number=wl_i,
                                is_cancelled=True, refund_amount=round(fare / chunk, 2)
                            ))
                    b_obj.passengers = pax_list
                    if ins_opted:
                        policy_seq += 1
                        b_obj.insurance_policy = InsurancePolicy(
                            policy_number=f"SBI-IRCTC-{policy_seq}",
                            user_id=u_obj.id,
                            sum_insured=1000000.0,
                            premium_amount=round(0.45 * chunk, 2),
                            insured_passengers_count=chunk,
                            status='ACTIVE'
                        )
                    day0_bookings.append(b_obj)
                    total_bookings += 1

            day0_charts.append(ChartLog(
                train_id=tr.id,
                journey_date=today,
                total_passengers=chart_total,
                cnf_count=chart_cnf,
                rac_count=chart_rac,
                wl_count=0,
                auto_cancelled_wl_count=chart_wl_cancelled
            ))

        db.session.add_all(day0_bookings)
        db.session.add_all(day0_charts)
        db.session.commit()

        # Days +1 to +14: Upcoming travel across KL, TN, KA trunk trains
        for day_offset in range(1, 15):
            j_date = today + timedelta(days=day_offset)
            days_ago = min(3, max(1, (14 - day_offset) // 4 + 1))
            booked_at = datetime.combine(today - timedelta(days=days_ago), time(9 + (day_offset % 10), 20))
            day_bookings = []

            for t_idx, t_num in enumerate(trunk_trains):
                tr = train_by_num.get(t_num)
                if not tr:
                    continue
                routes = all_routes_by_tid.get(tr.id, [])
                configs = all_configs_by_tid.get(tr.id, [])
                if len(routes) < 2:
                    continue

                alt_num = vikalp_pairs.get(t_num)
                alt_tr = train_by_num.get(alt_num) if alt_num else None

                # Pick up to 2 popular classes per train on Days 7-14 to keep remote seed snappy & leave varied open seats
                class_list = configs if day_offset <= 5 else configs[:2]

                for cfg in class_list:
                    t_class = cfg.travel_class
                    tatkal_cnf_cap = max(1, round(cfg.total_cnf_seats * 0.30))
                    gn_cnf_cap = max(1, cfg.total_cnf_seats - tatkal_cnf_cap)

                    # Peak demand on Days 1..5 fills GN CNF + RAC + spills into WL; Days 6..14 retain open seats
                    if day_offset <= 4:
                        gn_cnf_target = gn_cnf_cap
                        rac_target = cfg.total_rac_seats
                        wl_target = 3
                    elif day_offset <= 8:
                        gn_cnf_target = gn_cnf_cap
                        rac_target = max(1, cfg.total_rac_seats // 2)
                        wl_target = 1 if (t_idx % 2 == 0) else 0
                    else:
                        gn_cnf_target = max(2, int(gn_cnf_cap * 0.65))
                        rac_target = 0
                        wl_target = 0

                    gn_total_pax = gn_cnf_target + rac_target + wl_target
                    pax_done = 0
                    gn_cnf_i = gn_rac_i = gn_wl_i = 0

                    while pax_done < gn_total_pax:
                        chunk = min(2, gn_total_pax - pax_done)
                        pnr_seq += 1
                        u_obj = active_booking_users[pnr_seq % len(active_booking_users)]

                        # Mix full-route and busy intermediate segment bookings
                        if len(routes) >= 4 and (pnr_seq % 4 == 0):
                            from_r = routes[0]
                            to_r = routes[len(routes) // 2]
                        elif len(routes) >= 4 and (pnr_seq % 5 == 0):
                            from_r = routes[len(routes) // 2 - 1]
                            to_r = routes[-1]
                        else:
                            from_r = routes[0]
                            to_r = routes[-1]

                        seg_dist = max(60.0, to_r.distance_km - from_r.distance_km)
                        fare = round(max(65.0, seg_dist * cfg.base_fare_per_km) * chunk, 2)
                        ins_opted = (pnr_seq % 3 != 0)
                        pm = pay_methods[pnr_seq % len(pay_methods)]

                        # Determine whether any passenger in this booking hits WL (for Vikalp opt-in)
                        will_hit_wl = (gn_cnf_i >= gn_cnf_target and gn_rac_i >= rac_target)
                        vikalp_opted = bool(will_hit_wl and alt_tr)

                        b_obj = Booking(
                            pnr=str(pnr_seq),
                            user_id=u_obj.id,
                            train_id=tr.id,
                            from_station_id=from_r.station_id,
                            to_station_id=to_r.station_id,
                            journey_date=j_date,
                            travel_class=t_class,
                            quota='GN',
                            total_fare=round(fare + (0.45 * chunk if ins_opted else 0.0), 2),
                            booking_time=booked_at,
                            status='BOOKED',
                            chart_prepared=False,
                            is_archived=False,
                            booking_channel=channels[pnr_seq % len(channels)],
                            payment_method=pm,
                            gateway_fee=0.0 if pm in ('UPI', 'UPI_AUTOPAY', 'EWALLET') else round(fare * 0.015, 2),
                            vikalp_opted=vikalp_opted,
                            travel_insurance_opted=ins_opted,
                            insurance_premium=round(0.45 * chunk, 2) if ins_opted else 0.0,
                            loyalty_points_earned=max(1, int(fare // 100)),
                        )

                        pax_objs = []
                        for _ in range(chunk):
                            pname, page, pgen, ppref = passenger_pool[(pax_done + pnr_seq) % len(passenger_pool)]
                            pax_done += 1
                            total_pax += 1
                            if gn_cnf_i < gn_cnf_target:
                                gn_cnf_i += 1
                                total_cnf += 1
                                pax_objs.append(Passenger(
                                    name=pname, age=page, gender=pgen, berth_preference=ppref,
                                    booking_status='CNF', current_status='CNF',
                                    coach_no=f"{_get_coach_prefix(t_class)}1", seat_no=gn_cnf_i,
                                    berth_type=_get_berth_type(t_class, gn_cnf_i), is_cancelled=False
                                ))
                            elif gn_rac_i < rac_target:
                                gn_rac_i += 1
                                total_rac += 1
                                pax_objs.append(Passenger(
                                    name=pname, age=page, gender=pgen, berth_preference=ppref,
                                    booking_status=f"RAC {gn_rac_i}", current_status='RAC',
                                    coach_no='RAC', seat_no=(gn_rac_i + 1) // 2,
                                    berth_type='Side Lower', rac_wl_number=gn_rac_i, is_cancelled=False
                                ))
                            else:
                                gn_wl_i += 1
                                total_wl += 1
                                pax_objs.append(Passenger(
                                    name=pname, age=page, gender=pgen, berth_preference=ppref,
                                    booking_status=f"WL {gn_wl_i}", current_status='WL',
                                    coach_no='WL', seat_no=None,
                                    berth_type='No Berth Allocated', rac_wl_number=gn_wl_i, is_cancelled=False
                                ))
                        b_obj.passengers = pax_objs
                        if ins_opted:
                            policy_seq += 1
                            b_obj.insurance_policy = InsurancePolicy(
                                policy_number=f"SBI-IRCTC-{policy_seq}",
                                user_id=u_obj.id,
                                sum_insured=1000000.0,
                                premium_amount=round(0.45 * chunk, 2),
                                insured_passengers_count=chunk,
                                status='ACTIVE'
                            )
                        if vikalp_opted:
                            b_obj.vikalp_selections = [VikalpSelection(
                                alternate_train_id=alt_tr.id,
                                alternate_journey_date=j_date,
                                status='OPTED'
                            )]
                        day_bookings.append(b_obj)
                        total_bookings += 1

                    # Seed Tomorrow (Day +1) Tatkal Quota (TQ) high-demand bookings on overnight expresses
                    if day_offset == 1 and t_idx < 10 and tatkal_cnf_cap >= 2:
                        pnr_seq += 1
                        u_obj = active_booking_users[pnr_seq % len(active_booking_users)]
                        from_r, to_r = routes[0], routes[-1]
                        seg_dist = max(100.0, to_r.distance_km - from_r.distance_km)
                        tq_fare = round(seg_dist * cfg.base_fare_per_km * 1.3 * 2, 2)
                        tq_b = Booking(
                            pnr=str(pnr_seq),
                            user_id=u_obj.id,
                            train_id=tr.id,
                            from_station_id=from_r.station_id,
                            to_station_id=to_r.station_id,
                            journey_date=j_date,
                            travel_class=t_class,
                            quota='TQ',
                            total_fare=tq_fare,
                            booking_time=datetime.combine(today, time(10, 4)),
                            status='BOOKED',
                            chart_prepared=False,
                            is_archived=False,
                            booking_channel='RAIL_CONNECT_APP',
                            payment_method='UPI_AUTOPAY',
                            gateway_fee=0.0,
                            loyalty_points_earned=max(2, int(tq_fare // 100)),
                        )
                        tq_pax = []
                        for k in range(1, 3):
                            pname, page, pgen, ppref = passenger_pool[(k + pnr_seq) % len(passenger_pool)]
                            seat_idx = gn_cnf_cap + k
                            total_pax += 1
                            total_cnf += 1
                            tq_pax.append(Passenger(
                                name=pname, age=page, gender=pgen, berth_preference=ppref,
                                booking_status='CNF', current_status='CNF',
                                coach_no=f"{_get_coach_prefix(t_class)}1", seat_no=seat_idx,
                                berth_type=_get_berth_type(t_class, seat_idx), is_cancelled=False
                            ))
                        tq_b.passengers = tq_pax
                        day_bookings.append(tq_b)
                        total_bookings += 1

            db.session.add_all(day_bookings)
            db.session.commit()
            print(f"    Committed Day +{day_offset} ({j_date}): {len(day_bookings)} bookings.")

        print(f"--> Real-World Seeding Complete! Bookings: {total_bookings} | Passengers: {total_pax} (CNF: {total_cnf}, RAC: {total_rac}, WL: {total_wl})")

        from seed_ecosystem import seed_ecosystem_data
        seed_ecosystem_data()
        return True


if __name__ == '__main__':
    is_reset = ('--reset' in sys.argv or '--force' in sys.argv)
    if is_reset:
        os.environ['AUTO_SEED'] = '0'
    os.environ['DISABLE_AUTO_CHART'] = '1'
    from app import create_app
    _app = create_app()
    with _app.app_context():
        if is_reset:
            seed(_app, force=True)
        else:
            seed_if_empty(_app)
