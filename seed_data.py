import sys
from datetime import timedelta

from models import (
    AssistantLog,
    AutopayMandate,
    Booking,
    ChartLog,
    CoachQuotaConfig,
    InsurancePolicy,
    Language,
    MasterPassenger,
    Passenger,
    RouteStation,
    Station,
    Train,
    UiTranslation,
    User,
    VikalpSelection,
    Wallet,
    WalletTransaction,
    db,
    utcnow_naive,
)
from seed_support import seed_support_data
from services.booking_service import (
    DISTANCE_MULTIPLIERS,
    INSURANCE_PREMIUM_PER_PAX,
    INSURANCE_SUM_INSURED,
    get_coach_and_berth,
    get_ist_now,
)

STATIONS_DATA = [
    ("TVC", "Thiruvananthapuram Central", "Thiruvananthapuram", "Kerala"),
    ("VAK", "Varkala Sivagiri", "Varkala", "Kerala"),
    ("QLN", "Kollam Junction (Quilon)", "Kollam", "Kerala"),
    ("KYJ", "Kayamkulam Junction", "Kayamkulam", "Kerala"),
    ("CNGR", "Chengannur", "Chengannur", "Kerala"),
    ("TRVL", "Thiruvalla", "Thiruvalla", "Kerala"),
    ("KTYM", "Kottayam", "Kottayam", "Kerala"),
    ("ALLP", "Alappuzha (Alleppey)", "Alappuzha", "Kerala"),
    ("ERS", "Ernakulam Junction (South)", "Kochi", "Kerala"),
    ("AWY", "Aluva", "Aluva", "Kerala"),
    ("TCR", "Thrissur", "Thrissur", "Kerala"),
    ("SRR", "Shoranur Junction", "Shoranur", "Kerala"),
    ("TIR", "Tirur", "Tirur", "Kerala"),
    ("CLT", "Kozhikode Main (Calicut)", "Kozhikode", "Kerala"),
    ("BDJ", "Vadakara", "Vadakara", "Kerala"),
    ("TLY", "Thalassery", "Thalassery", "Kerala"),
    ("CAN", "Kannur", "Kannur", "Kerala"),
    ("PAY", "Payyanur", "Payyanur", "Kerala"),
    ("KZE", "Kanhangad", "Kanhangad", "Kerala"),
    ("KGQ", "Kasaragod", "Kasaragod", "Kerala"),
    ("PGT", "Palakkad Junction", "Palakkad", "Kerala"),
    ("CBE", "Coimbatore Junction", "Coimbatore", "Tamil Nadu"),
    ("TUP", "Tiruppur", "Tiruppur", "Tamil Nadu"),
    ("ED", "Erode Junction", "Erode", "Tamil Nadu"),
    ("SA", "Salem Junction", "Salem", "Tamil Nadu"),
    ("JTJ", "Jolarpettai Junction", "Tirupattur", "Tamil Nadu"),
    ("KPD", "Katpadi Junction (Vellore)", "Vellore", "Tamil Nadu"),
    ("AJJ", "Arakkonam Junction", "Arakkonam", "Tamil Nadu"),
    ("MAS", "Puratchi Thalaivar Dr. MGR Chennai Central", "Chennai", "Tamil Nadu"),
    ("BWT", "Bangarapet Junction", "Bangarapet", "Karnataka"),
    ("KJM", "Krishnarajapuram", "Bengaluru", "Karnataka"),
    ("BNC", "Bengaluru Cantonment", "Bengaluru", "Karnataka"),
    ("SBC", "KSR Bengaluru City Junction", "Bengaluru", "Karnataka"),
    ("MAQ", "Mangaluru Central", "Mangaluru", "Karnataka"),
]

TRAINS_DATA = [
    {
        "train_number": "12624",
        "name": "Thiruvananthapuram Central - MGR Chennai Central Mail",
        "source": "TVC",
        "destination": "MAS",
        "operating_days": "Mon,Tue,Wed,Thu,Fri,Sat,Sun",
        "stops": [
            ("TVC", 1, 0.0, "--:--", "15:00", 1),
            ("VAK", 2, 41.0, "15:32", "15:33", 1),
            ("QLN", 3, 65.0, "15:55", "15:58", 1),
            ("KYJ", 4, 106.0, "16:33", "16:35", 1),
            ("CNGR", 5, 126.0, "16:53", "16:55", 1),
            ("TRVL", 6, 135.0, "17:04", "17:05", 1),
            ("KTYM", 7, 161.0, "17:28", "17:31", 1),
            ("ERS", 8, 221.0, "18:40", "18:45", 1),
            ("AWY", 9, 241.0, "19:08", "19:10", 1),
            ("TCR", 10, 295.0, "19:55", "19:58", 1),
            ("PGT", 11, 372.0, "21:15", "21:18", 1),
            ("CBE", 12, 427.0, "22:25", "22:28", 1),
            ("TUP", 13, 477.0, "23:10", "23:12", 1),
            ("ED", 14, 527.0, "23:55", "23:59", 1),
            ("SA", 15, 587.0, "00:55", "00:58", 2),
            ("JTJ", 16, 707.0, "02:38", "02:40", 2),
            ("KPD", 17, 791.0, "03:53", "03:55", 2),
            ("AJJ", 18, 852.0, "04:53", "04:55", 2),
            ("MAS", 19, 921.0, "07:35", "--:--", 2),
        ],
        "configs": [
            ("1A", 12, 2, 4, 3.5),
            ("2A", 24, 4, 8, 2.5),
            ("3A", 48, 8, 12, 1.8),
            ("SL", 72, 12, 20, 1.0),
        ],
    },
    {
        "train_number": "16316",
        "name": "Thiruvananthapuram Central - KSR Bengaluru Express",
        "source": "TVC",
        "destination": "SBC",
        "operating_days": "Mon,Tue,Wed,Thu,Fri,Sat,Sun",
        "stops": [
            ("TVC", 1, 0.0, "--:--", "16:05", 1),
            ("QLN", 2, 65.0, "17:02", "17:05", 1),
            ("KYJ", 3, 106.0, "17:43", "17:45", 1),
            ("ALLP", 4, 150.0, "18:30", "18:33", 1),
            ("ERS", 5, 207.0, "19:45", "19:50", 1),
            ("AWY", 6, 227.0, "20:13", "20:15", 1),
            ("TCR", 7, 281.0, "21:00", "21:03", 1),
            ("PGT", 8, 358.0, "22:25", "22:28", 1),
            ("CBE", 9, 413.0, "23:35", "23:40", 1),
            ("TUP", 10, 463.0, "00:23", "00:25", 2),
            ("ED", 11, 513.0, "01:15", "01:20", 2),
            ("SA", 12, 573.0, "02:15", "02:20", 2),
            ("BWT", 13, 775.0, "05:43", "05:45", 2),
            ("KJM", 14, 831.0, "06:40", "06:42", 2),
            ("BNC", 15, 841.0, "06:58", "07:00", 2),
            ("SBC", 16, 845.0, "07:35", "--:--", 2),
        ],
        "configs": [
            ("2A", 24, 4, 8, 2.5),
            ("3A", 48, 8, 12, 1.8),
            ("SL", 72, 12, 20, 1.0),
        ],
    },
    {
        "train_number": "16603",
        "name": "Mangaluru Central - Thiruvananthapuram Central Maveli Express",
        "source": "MAQ",
        "destination": "TVC",
        "operating_days": "Mon,Tue,Wed,Thu,Fri,Sat,Sun",
        "stops": [
            ("MAQ", 1, 0.0, "--:--", "17:40", 1),
            ("KGQ", 2, 46.0, "18:18", "18:20", 1),
            ("KZE", 3, 69.0, "18:40", "18:42", 1),
            ("PAY", 4, 98.0, "19:03", "19:05", 1),
            ("CAN", 5, 132.0, "19:32", "19:35", 1),
            ("TLY", 6, 153.0, "19:53", "19:55", 1),
            ("BDJ", 7, 175.0, "20:13", "20:15", 1),
            ("CLT", 8, 222.0, "21:00", "21:05", 1),
            ("TIR", 9, 263.0, "21:43", "21:45", 1),
            ("SRR", 10, 308.0, "22:45", "22:50", 1),
            ("TCR", 11, 341.0, "23:27", "23:30", 1),
            ("AWY", 12, 396.0, "00:40", "00:42", 2),
            ("ERS", 13, 415.0, "01:25", "01:30", 2),
            ("ALLP", 14, 472.0, "02:32", "02:35", 2),
            ("KYJ", 15, 516.0, "03:28", "03:30", 2),
            ("QLN", 16, 557.0, "04:42", "04:45", 2),
            ("VAK", 17, 581.0, "05:08", "05:10", 2),
            ("TVC", 18, 622.0, "06:20", "--:--", 2),
        ],
        "configs": [
            ("1A", 12, 2, 4, 3.5),
            ("2A", 24, 4, 8, 2.5),
            ("3A", 48, 8, 12, 1.8),
            ("SL", 72, 12, 20, 1.0),
        ],
    },
]

USERS_DATA = [
    ("Admin", "admin@irctc.gov.in", "admin@123", "IRCTC Chief Administrator", "9800000001", "admin"),
    ("anand", "anand.s@gmail.com", "user123", "Anand Subramanian", "9845000002", "user"),
    ("karthik", "karthik.r@gmail.com", "user123", "Karthik Ramanathan", "9845000003", "user"),
    ("lakshmi", "lakshmi.nair@gmail.com", "user123", "Lakshmi Nair", "9845000004", "user"),
    ("passenger", "user@gmail.com", "user123", "Rahul Sharma", "9845000005", "user"),
    ("priya", "priya.v@gmail.com", "user123", "Priya Verma", "9845000006", "user"),
    ("suresh", "suresh.m@gmail.com", "user123", "Suresh Menon", "9845000007", "user"),
    ("divya", "divya.k@gmail.com", "user123", "Divya Krishnan", "9845000008", "user"),
    ("venkat", "venkat.r@gmail.com", "user123", "Venkat Rao", "9845000009", "user"),
    ("meena", "meena.b@gmail.com", "user123", "Meena Balan", "9845000010", "user"),
]

SAMPLE_NAMES = [
    ("Sneha Gowda", 28, "Female"),
    ("Ajith Menon", 35, "Male"),
    ("Kavya Krishnan", 26, "Female"),
    ("Pranav Shetty", 31, "Male"),
    ("Divya Nair", 29, "Female"),
    ("Vigneshwaran R", 38, "Male"),
    ("Rohan Hegde", 42, "Male"),
    ("Nandini Iyer", 63, "Female"),
    ("Aravind Pillai", 33, "Male"),
    ("Deepika Rao", 27, "Female"),
]


def _clear_all_tables() -> None:
    """Truncate / clear all domain tables cleanly in dependency order."""
    AssistantLog.query.delete()
    VikalpSelection.query.delete()
    InsurancePolicy.query.delete()
    Passenger.query.delete()
    Booking.query.delete()
    ChartLog.query.delete()
    WalletTransaction.query.delete()
    AutopayMandate.query.delete()
    Wallet.query.delete()
    MasterPassenger.query.delete()
    UiTranslation.query.delete()
    Language.query.delete()
    CoachQuotaConfig.query.delete()
    RouteStation.query.delete()
    Train.query.delete()
    Station.query.delete()
    User.query.delete()
    db.session.commit()


def seed_all(reset: bool = False) -> None:
    """Seed users, 34 stations, 3 corridor trains, 49 bookings, chart logs, and support data."""
    if reset:
        _clear_all_tables()

    # 1. Users
    users_by_name = {u.username: u for u in User.query.all()}
    for username, email, pwd, full_name, phone, role in USERS_DATA:
        if username not in users_by_name:
            u = User(
                username=username,
                email=email,
                full_name=full_name,
                phone=phone,
                role=role,
                preferred_language="en",
            )
            u.set_password(pwd)
            db.session.add(u)
            users_by_name[username] = u
    db.session.flush()

    # 2. Stations
    stations_by_code = {s.code: s for s in Station.query.all()}
    for code, name, city, state in STATIONS_DATA:
        if code not in stations_by_code:
            s = Station(code=code, name=name, city=city, state=state)
            db.session.add(s)
            stations_by_code[code] = s
    db.session.flush()

    # 3. 3 Corridor Trains + RouteStations + CoachQuotaConfigs
    trains_by_num = {t.train_number: t for t in Train.query.all()}
    for tdata in TRAINS_DATA:
        if tdata["train_number"] in trains_by_num:
            continue
        train = Train(
            train_number=tdata["train_number"],
            name=tdata["name"],
            source_station_id=stations_by_code[tdata["source"]].id,
            destination_station_id=stations_by_code[tdata["destination"]].id,
            operating_days=tdata["operating_days"],
            is_active=True,
        )
        db.session.add(train)
        db.session.flush()
        trains_by_num[tdata["train_number"]] = train

        for st_code, stop_no, dist_km, arr_t, dep_t, day_no in tdata["stops"]:
            db.session.add(
                RouteStation(
                    train_id=train.id,
                    station_id=stations_by_code[st_code].id,
                    stop_number=stop_no,
                    distance_km=dist_km,
                    arrival_time=arr_t,
                    departure_time=dep_t,
                    day_number=day_no,
                )
            )
        for cls, cnf, rac, wl, fare_km in tdata["configs"]:
            db.session.add(
                CoachQuotaConfig(
                    train_id=train.id,
                    travel_class=cls,
                    total_cnf_seats=cnf,
                    total_rac_seats=rac,
                    total_wl_seats=wl,
                    base_fare_per_km=fare_km,
                )
            )
    db.session.commit()

    # 4. Support Data (12 languages, 144 translations, wallets, autopay, master passengers)
    seed_support_data()

    # 5. Seed 49 real-world corridor bookings if none exist
    if Booking.query.count() == 0:
        today = get_ist_now().date()
        pax_users = [
            users_by_name[uname]
            for uname in (
                "lakshmi",
                "passenger",
                "priya",
                "suresh",
                "divya",
                "venkat",
                "meena",
                "anand",
                "karthik",
            )
        ]

        corridor_patterns = [
            ("12624", "TVC", "MAS", "3A", 921.0),
            ("12624", "ERS", "MAS", "2A", 700.0),
            ("16316", "TVC", "SBC", "3A", 845.0),
            ("16316", "CBE", "SBC", "SL", 432.0),
            ("16603", "MAQ", "TVC", "3A", 622.0),
            ("16603", "MAQ", "ERS", "2A", 415.0),
        ]

        # 48 CNF bookings spanning Day 0..Day 30 (6 per selected days + spread)
        day_offsets = [0, 1, 2, 3, 5, 10, 18, 30]
        counter = 0
        for d_off in day_offsets:
            jdate = today + timedelta(days=d_off)
            is_day0 = d_off == 0
            for idx, (tnum, src, dst, cls, dist_km) in enumerate(corridor_patterns):
                counter += 1
                pnr = f"45100000{counter:02d}"
                user = pax_users[(counter - 1) % len(pax_users)]
                train = trains_by_num[tnum]
                seat_no = 1 if idx % 2 == 0 else 2
                coach_no, berth_type = get_coach_and_berth(cls, seat_no)
                fare = round(dist_km * DISTANCE_MULTIPLIERS[cls] + INSURANCE_PREMIUM_PER_PAX, 2)
                pax_name, pax_age, pax_gender = SAMPLE_NAMES[(counter - 1) % len(SAMPLE_NAMES)]

                booking = Booking(
                    pnr=pnr,
                    user_id=user.id,
                    train_id=train.id,
                    from_station_id=stations_by_code[src].id,
                    to_station_id=stations_by_code[dst].id,
                    journey_date=jdate,
                    travel_class=cls,
                    quota="GN",
                    total_fare=fare,
                    booking_time=utcnow_naive(),
                    status="BOOKED",
                    chart_prepared=is_day0,
                    is_archived=False,
                    booking_channel="WEB",
                    payment_method="UPI_AUTOPAY",
                    gateway_fee=0.0,
                    vikalp_opted=False,
                    travel_insurance_opted=True,
                    insurance_premium=INSURANCE_PREMIUM_PER_PAX,
                )
                db.session.add(booking)
                db.session.flush()

                db.session.add(
                    Passenger(
                        booking_id=booking.id,
                        name=pax_name,
                        age=pax_age,
                        gender=pax_gender,
                        berth_preference="Lower" if seat_no == 1 else "No Preference",
                        booking_status="CNF",
                        current_status="CNF",
                        coach_no=coach_no,
                        seat_no=seat_no,
                        berth_type=berth_type,
                        rac_wl_number=None,
                    )
                )
                db.session.add(
                    InsurancePolicy(
                        policy_number=f"SBI-IRCTC-{10000 + counter}",
                        booking_id=booking.id,
                        user_id=user.id,
                        provider_name="SBI General / Liberty Travel Insurance",
                        sum_insured=INSURANCE_SUM_INSURED,
                        premium_amount=INSURANCE_PREMIUM_PER_PAX,
                        insured_passengers_count=1,
                        status="ACTIVE",
                    )
                )

        # 3 Day-0 Chart Logs
        for tnum in ("12624", "16316", "16603"):
            tr = trains_by_num[tnum]
            db.session.add(
                ChartLog(
                    train_id=tr.id,
                    journey_date=today,
                    prepared_at=utcnow_naive(),
                    total_passengers=2,
                    cnf_count=2,
                    rac_count=0,
                    wl_count=0,
                    auto_cancelled_wl_count=0,
                )
            )

        # Booking 49: Waitlisted booking with Vikalp opted into 16316
        day3 = today + timedelta(days=3)
        anand = users_by_name["anand"]
        tr_12624 = trains_by_num["12624"]
        tr_16316 = trains_by_num["16316"]
        b49 = Booking(
            pnr="4599000001",
            user_id=anand.id,
            train_id=tr_12624.id,
            from_station_id=stations_by_code["TVC"].id,
            to_station_id=stations_by_code["CBE"].id,
            journey_date=day3,
            travel_class="3A",
            quota="GN",
            total_fare=round(427.0 * 1.8 + INSURANCE_PREMIUM_PER_PAX, 2),
            booking_time=utcnow_naive(),
            status="BOOKED",
            chart_prepared=False,
            is_archived=False,
            booking_channel="WEB",
            payment_method="EWALLET",
            gateway_fee=0.0,
            vikalp_opted=True,
            travel_insurance_opted=True,
            insurance_premium=INSURANCE_PREMIUM_PER_PAX,
        )
        db.session.add(b49)
        db.session.flush()
        db.session.add(
            Passenger(
                booking_id=b49.id,
                name="Anand Subramanian",
                age=34,
                gender="Male",
                berth_preference="Lower",
                booking_status="WL / 1",
                current_status="WL",
                coach_no="WL",
                seat_no=None,
                berth_type="No Berth Allocated",
                rac_wl_number=1,
            )
        )
        db.session.add(
            InsurancePolicy(
                policy_number="SBI-IRCTC-10049",
                booking_id=b49.id,
                user_id=anand.id,
                provider_name="SBI General / Liberty Travel Insurance",
                sum_insured=INSURANCE_SUM_INSURED,
                premium_amount=INSURANCE_PREMIUM_PER_PAX,
                insured_passengers_count=1,
                status="ACTIVE",
            )
        )
        db.session.add(
            VikalpSelection(
                booking_id=b49.id,
                alternate_train_id=tr_16316.id,
                alternate_journey_date=day3,
                status="OPTED",
            )
        )
        db.session.commit()


def seed_if_empty() -> None:
    """Idempotently populate database only when empty."""
    if User.query.count() == 0 and Train.query.count() == 0:
        seed_all(reset=False)
    else:
        # Ensure support tables (12 languages, 144 translations) & Admin exist safely
        if not User.query.filter_by(username="Admin").first():
            admin = User(
                username="Admin",
                email="admin@irctc.gov.in",
                full_name="IRCTC Chief Administrator",
                phone="9800000001",
                role="admin",
                preferred_language="en",
            )
            admin.set_password("admin@123")
            db.session.add(admin)
            db.session.commit()
        if Language.query.count() < 12 or UiTranslation.query.count() < 144:
            seed_support_data()


if __name__ == "__main__":
    import os

    os.environ.setdefault("DISABLE_AUTO_CHART", "1")
    os.environ.setdefault("SKIP_STARTUP_DB_SYNC", "1")
    from app import create_app

    reset_flag = "--reset" in sys.argv
    app = create_app()
    with app.app_context():
        db.create_all()
        if reset_flag:
            seed_all(reset=True)
            print("Database reset and seeded with IRCTC South Corridor dataset.")
        else:
            seed_if_empty()
            print("Idempotent seed verified.")
