"""
Idempotent MySQL Seeder for IRCTC Ecosystem Features:
- 11 Indian Languages + English UI Translations
- Master Passenger List, IRCTC e-Wallets & UPI AutoPay Mandates
- E-Catering Outlets (350+ network hubs), Onboard Pantry/Base Kitchens, Food Plazas, Jan Ahaar & Rail Neer
- Station Facilities (Retiring Rooms, Dormitories & Executive Lounges)
- Multi-Modal Transport (Domestic & International Flights with ₹50L Insurance, Intercity Buses)
- Hotels across India (Budget to 5-Star Luxury)
- Tour Packages, Bharat Gaurav Pilgrimage Trains & Luxury Heritage Trains (Maharajas' Express, Golden Chariot)
- IRCTC Co-Branded Credit Card Catalog, Loyalty Accounts & Rail Madad Records
"""
from datetime import datetime, date, timedelta, time
from models import (
    db, User, Station, Train, Booking, Language, UiTranslation, MasterPassenger,
    Wallet, WalletTransaction, AutopayMandate, CateringOutlet, MenuItem, CateringOrder, CateringOrderItem,
    StationFacility, FacilityBooking, TransportService, Hotel, TourPackage, CreditCardProduct,
    UserLoyaltyAccount, LoyaltyTransaction, RailMadadComplaint, VikalpSelection, InsurancePolicy
)


def is_ecosystem_seeded():
    try:
        return (
            Language.query.first() is not None and
            CateringOutlet.query.first() is not None and
            StationFacility.query.first() is not None and
            TransportService.query.first() is not None and
            Hotel.query.first() is not None and
            TourPackage.query.first() is not None and
            CreditCardProduct.query.first() is not None
        )
    except Exception:
        return False


def seed_ecosystem_if_empty():
    if is_ecosystem_seeded():
        print("[Ecosystem Init] Ecosystem tables already seeded in MySQL.")
        return False
    return seed_ecosystem_data()


def seed_ecosystem_data():
    print("--> Seeding IRCTC Comprehensive Ecosystem into MySQL...")

    # 1. Seed English + 11 Indian Languages & Translations
    languages_data = [
        ('en', 'English', 'English', 1),
        ('hi', 'Hindi', 'हिन्दी', 2),
        ('ta', 'Tamil', 'தமிழ்', 3),
        ('te', 'Telugu', 'తెలుగు', 4),
        ('kn', 'Kannada', 'ಕನ್ನಡ', 5),
        ('ml', 'Malayalam', 'മലയാളം', 6),
        ('bn', 'Bengali', 'বাংলা', 7),
        ('mr', 'Marathi', 'मराठी', 8),
        ('gu', 'Gujarati', 'ગુજરાતી', 9),
        ('pa', 'Punjabi', 'ਪੰਜਾਬੀ', 10),
        ('or', 'Odia', 'ଓଡ଼ିଆ', 11),
        ('as', 'Assamese', 'অসমীয়া', 12),
    ]
    for code, name, native, order in languages_data:
        if not Language.query.filter_by(code=code).first():
            db.session.add(Language(code=code, name=name, native_name=native, is_active=True, display_order=order))
    db.session.flush()

    translations_data = {
        'en': {
            'hero_title': 'INDIAN RAILWAYS',
            'hero_subtitle': 'Safety | Security | Punctuality | NextGen eTicketing',
            'book_ticket_heading': 'BOOK TRAIN TICKET',
            'from_station_label': 'From Station',
            'to_station_label': 'To Station',
            'journey_date_label': 'Date of Journey',
            'search_trains_btn': 'SEARCH TRAINS',
            'nav_trains': 'Trains',
            'nav_chart_vacancy': 'Chart Vacancy',
            'nav_pnr': 'PNR',
            'nav_catering_stays': 'Food & Stays',
            'nav_tourism': 'Travel & Holidays',
        },
        'hi': {
            'hero_title': 'भारतीय रेल',
            'hero_subtitle': 'सुरक्षा | संरक्षा | समय की पाबंदी | नेक्स्टजेन ई-टिकटिंग',
            'book_ticket_heading': 'ट्रेन टिकट बुक करें',
            'from_station_label': 'प्रस्थान स्टेशन',
            'to_station_label': 'गंतव्य स्टेशन',
            'journey_date_label': 'यात्रा की तिथि',
            'search_trains_btn': 'ट्रेन खोजें',
            'nav_trains': 'ट्रेनें',
            'nav_chart_vacancy': 'चार्ट खाली सीट',
            'nav_pnr': 'पीएनआर',
            'nav_catering_stays': 'भोजन और ठहराव',
            'nav_tourism': 'यात्रा और पर्यटन',
        },
        'ta': {
            'hero_title': 'இந்திய ரயில்வே',
            'hero_subtitle': 'பாதுகாப்பு | நம்பகத்தன்மை | நேரந்தவறாமை | IRCTC டிக்கெட்டிங்',
            'book_ticket_heading': 'ரயில் டிக்கெட் முன்பதிவு',
            'from_station_label': 'புறப்படும் நிலையம்',
            'to_station_label': 'சேரும் நிலையம்',
            'journey_date_label': 'பயணத் தேதி',
            'search_trains_btn': 'ரயில்களைத் தேடுங்கள்',
            'nav_trains': 'ரயில்கள்',
            'nav_chart_vacancy': 'காலி இருக்கை',
            'nav_pnr': 'PNR நிலை',
            'nav_catering_stays': 'உணவு & தங்குமிடம்',
            'nav_tourism': 'சுற்றுலா & விமானம்',
        },
        'te': {
            'hero_title': 'భారతీయ రైల్వేలు',
            'hero_subtitle': 'భద్రత | రక్షణ | సమయపాలన | IRCTC టికెటింగ్',
            'book_ticket_heading': 'రైలు టికెట్ బుకింగ్',
            'from_station_label': 'బయలుదేరే స్టేషన్',
            'to_station_label': 'గమ్యస్థానం స్టేషన్',
            'journey_date_label': 'ప్రయాణ తేదీ',
            'search_trains_btn': 'రైళ్లను శోధించండి',
            'nav_trains': 'రైళ్లు',
            'nav_chart_vacancy': 'ఖాళీ బెర్తులు',
            'nav_pnr': 'PNR స్థితి',
            'nav_catering_stays': 'భోజనం & గదులు',
            'nav_tourism': 'పర్యాటకం & విమానాలు',
        },
        'kn': {
            'hero_title': 'ಭಾರತೀಯ ರೈಲ್ವೆ',
            'hero_subtitle': 'ಸುರಕ್ಷತೆ | ಭದ್ರತೆ | ಸಮಯಪಾಲನೆ | IRCTC ಟಿಕೆಟಿಂಗ್',
            'book_ticket_heading': 'ರೈಲು ಟಿಕೆಟ್ ಬುಕಿಂಗ್',
            'from_station_label': 'ಹೊರಡುವ ನಿಲ್ದಾಣ',
            'to_station_label': 'ತಲುಪುವ ನಿಲ್ದಾಣ',
            'journey_date_label': 'ಪ್ರಯಾಣದ ದಿನಾಂಕ',
            'search_trains_btn': 'ರೈಲುಗಳನ್ನು ಹುಡುಕಿ',
            'nav_trains': 'ರೈಲುಗಳು',
            'nav_chart_vacancy': 'ಖಾಲಿ ಸೀಟುಗಳು',
            'nav_pnr': 'PNR ಸ್ಥಿತಿ',
            'nav_catering_stays': 'ಆಹಾರ & ವಸತಿ',
            'nav_tourism': 'ಪ್ರವಾಸೋದ್ಯಮ',
        },
        'ml': {
            'hero_title': 'ഇന്ത്യൻ റെയിൽവേ',
            'hero_subtitle': 'സുരക്ഷ | കൃത്യനിഷ്ഠ | IRCTC ടിക്കറ്റിംഗ്',
            'book_ticket_heading': 'ട്രെയിൻ ടിക്കറ്റ് ബുക്ക് ചെയ്യുക',
            'from_station_label': 'പുറപ്പെടുന്ന സ്റ്റേഷൻ',
            'to_station_label': 'എത്തിച്ചേരുന്ന സ്റ്റേഷൻ',
            'journey_date_label': 'യാത്രാ തീയതി',
            'search_trains_btn': 'ട്രെയിനുകൾ തിരയുക',
            'nav_trains': 'ട്രെയിനുകൾ',
            'nav_chart_vacancy': 'ഒഴിവുള്ള സീറ്റുകൾ',
            'nav_pnr': 'PNR നില',
            'nav_catering_stays': 'ഭക്ഷണവും മുറികളും',
            'nav_tourism': 'വിനോദസഞ്ചാരം',
        },
        'bn': {
            'hero_title': 'ভারতীয় রেলওয়ে',
            'hero_subtitle': 'নিরাপত্তা | সুরক্ষা | সময়ানুবর্তিতা',
            'book_ticket_heading': 'ট্রেনের টিকিট বুক করুন',
            'from_station_label': 'প্রারম্ভিক স্টেশন',
            'to_station_label': 'গন্তব্য স্টেশন',
            'journey_date_label': 'যাত্রার তারিখ',
            'search_trains_btn': 'ট্রেন খুঁজুন',
            'nav_trains': 'ট্রেন',
            'nav_chart_vacancy': 'খালি আসন',
            'nav_pnr': 'PNR স্থিতি',
            'nav_catering_stays': 'খাবার ও রুম',
            'nav_tourism': 'ভ্রমণ ও ট্যুরিজম',
        },
        'mr': {
            'hero_title': 'भारतीय रेल्वे',
            'hero_subtitle': 'सुरक्षा | सुरक्षितता | वक्तशीरपणा',
            'book_ticket_heading': 'रेल्वे तिकीट बुक करा',
            'from_station_label': 'निघण्याचे स्थानक',
            'to_station_label': 'गंतव्य स्थानक',
            'journey_date_label': 'प्रवासाची तारीख',
            'search_trains_btn': 'गाड्या शोधा',
            'nav_trains': 'गाड्या',
            'nav_chart_vacancy': 'रिकाम्या जागा',
            'nav_pnr': 'PNR स्थिती',
            'nav_catering_stays': 'भोजन व निवास',
            'nav_tourism': 'पर्यटन व प्रवास',
        },
        'gu': {
            'hero_title': 'ભારતીય રેલવે',
            'hero_subtitle': 'સલામતી | સુરક્ષા | સમયપાલન',
            'book_ticket_heading': 'ટ્રેન ટિકિટ બુક કરો',
            'from_station_label': 'પ્રસ્થાન સ્ટેશન',
            'to_station_label': 'ગંતવ્ય સ્ટેશન',
            'journey_date_label': 'મુસાફરીની તારીખ',
            'search_trains_btn': 'ટ્રેનો શોધો',
            'nav_trains': 'ટ્રેનો',
            'nav_chart_vacancy': 'ખાલી બેઠકો',
            'nav_pnr': 'PNR સ્થિતિ',
            'nav_catering_stays': 'ભોજન અને રૂમ',
            'nav_tourism': 'પ્રવાસન',
        },
        'pa': {
            'hero_title': 'ਭਾਰਤੀ ਰੇਲਵੇ',
            'hero_subtitle': 'ਸੁਰੱਖਿਆ | ਸਮੇਂ ਦੀ ਪਾਬੰਦੀ',
            'book_ticket_heading': 'ਟ੍ਰੇਨ ਟਿਕਟ ਬੁੱਕ ਕਰੋ',
            'from_station_label': 'ਸ਼ੁਰੂਆਤੀ ਸਟੇਸ਼ਨ',
            'to_station_label': 'ਮੰਜ਼ਿਲ ਸਟੇਸ਼ਨ',
            'journey_date_label': 'ਯਾਤਰਾ ਦੀ ਮਿਤੀ',
            'search_trains_btn': 'ਟ੍ਰੇਨਾਂ ਖੋਜੋ',
            'nav_trains': 'ਟ੍ਰੇਨਾਂ',
            'nav_chart_vacancy': 'ਖਾਲੀ ਸੀਟਾਂ',
            'nav_pnr': 'PNR ਸਥਿਤੀ',
            'nav_catering_stays': 'ਭੋਜਨ ਅਤੇ ਕਮਰੇ',
            'nav_tourism': 'ਟੂਰ ਅਤੇ ਯਾਤਰਾ',
        },
        'or': {
            'hero_title': 'ଭାରତୀୟ ରେଳବାଇ',
            'hero_subtitle': 'ସୁରକ୍ଷା | ନିରାପତ୍ତା | ସମୟାନୁବର୍ତ୍ତିତା',
            'book_ticket_heading': 'ଟ୍ରେନ୍ ଟିକେଟ୍ ବୁକ୍ କରନ୍ତୁ',
            'from_station_label': 'ଆରମ୍ଭ ଷ୍ଟେସନ୍',
            'to_station_label': 'ଗନ୍ତବ୍ୟ ଷ୍ଟେସନ୍',
            'journey_date_label': 'ଯାତ୍ରା ତାରିଖ',
            'search_trains_btn': 'ଟ୍ରେନ୍ ଖୋଜନ୍ତୁ',
            'nav_trains': 'ଟ୍ରେନ୍',
            'nav_chart_vacancy': 'ଖାଲି ସିଟ୍',
            'nav_pnr': 'PNR ସ୍ଥିତି',
            'nav_catering_stays': 'ଖାଦ୍ୟ ଏବଂ ରହଣି',
            'nav_tourism': 'ପର୍ଯ୍ୟଟନ',
        },
        'as': {
            'hero_title': 'ভাৰতীয় ৰেলৱে',
            'hero_subtitle': 'সুৰক্ষা | নিৰাপত্তা | সময়ানুবৰ্তিতা',
            'book_ticket_heading': 'ট্ৰেইন টিকট বুক কৰক',
            'from_station_label': 'যাত্ৰা আৰম্ভ ষ্টেচন',
            'to_station_label': 'গন্তব্য ষ্টেচন',
            'journey_date_label': 'যাত্ৰাৰ তাৰিখ',
            'search_trains_btn': 'ট্ৰেইন বিচাৰক',
            'nav_trains': 'ট্ৰেইন',
            'nav_chart_vacancy': 'খালী আসন',
            'nav_pnr': 'PNR স্থিতি',
            'nav_catering_stays': 'খাদ্য আৰু কক্ষ',
            'nav_tourism': 'ভ্ৰমণ আৰু পৰ্যটন',
        },
    }
    for lang_code, kv in translations_data.items():
        for k, v in kv.items():
            if not UiTranslation.query.filter_by(language_code=lang_code, trans_key=k).first():
                db.session.add(UiTranslation(language_code=lang_code, trans_key=k, trans_value=v))
    db.session.commit()

    # Helper station & train lookups
    stations_by_code = {s.code: s for s in Station.query.all()}
    trains_by_num = {t.train_number: t for t in Train.query.all()}
    users_by_name = {u.username: u for u in User.query.all()}

    def st_id(code):
        s = stations_by_code.get(code)
        if s:
            return s.id
        first = Station.query.first()
        return first.id if first else None

    def tr_id(num):
        t = trains_by_num.get(num)
        return t.id if t else None

    # 2. Seed Co-Branded Credit Cards
    if CreditCardProduct.query.first() is None:
        cards = [
            CreditCardProduct(
                card_code='IRCTC-SBI-PREM',
                card_name='IRCTC SBI Platinum RuPay Card',
                bank_name='State Bank of India',
                network='RuPay',
                reward_rate_pct=10.0,
                annual_fee=500.0,
                lounge_access_quota=4,
                welcome_bonus_points=350,
                benefits_summary='Up to 10% value back as Reward Points on AC1/AC2/AC3/CC tickets + 4 complimentary railway lounge visits/yr + 1% fuel surcharge waiver.'
            ),
            CreditCardProduct(
                card_code='IRCTC-HDFC-RUPAY',
                card_name='IRCTC HDFC Bank Co-Branded RuPay',
                bank_name='HDFC Bank',
                network='RuPay',
                reward_rate_pct=8.0,
                annual_fee=500.0,
                lounge_access_quota=8,
                welcome_bonus_points=500,
                benefits_summary='5 Reward Points per ₹100 on IRCTC bookings + additional 5% cashback via SmartBuy + 8 complimentary Executive Lounge visits/yr.'
            ),
            CreditCardProduct(
                card_code='IRCTC-BOB-SELECT',
                card_name='IRCTC BOB Premier RuPay Select',
                bank_name='Bank of Baroda',
                network='RuPay',
                reward_rate_pct=7.5,
                annual_fee=350.0,
                lounge_access_quota=4,
                welcome_bonus_points=400,
                benefits_summary='Zero PG fee on IRCTC rail tickets + 4 complimentary railway Executive Lounge visits + ₹10L Personal Accident cover.'
            ),
        ]
        db.session.add_all(cards)
        db.session.commit()

    first_card = CreditCardProduct.query.first()

    # 3. Seed Wallets, UPI AutoPay Mandates, Master Passengers & Loyalty Accounts for Demo Users
    demo_wallet_specs = [
        ('anand', 4500.0), ('karthik', 3200.0), ('lakshmi', 2800.0),
        ('passenger', 5000.0), ('priya', 1800.0), ('suresh', 2400.0),
        ('divya', 3100.0), ('venkat', 2900.0), ('meena', 3500.0),
    ]
    for uname, bal in demo_wallet_specs:
        u = users_by_name.get(uname)
        if not u:
            continue
        if not Wallet.query.filter_by(user_id=u.id).first():
            w = Wallet(user_id=u.id, ewallet_id=f"IRW{1000000 + u.id}", balance=bal, is_verified=True)
            db.session.add(w)
            db.session.flush()
            db.session.add(WalletTransaction(
                wallet_id=w.id,
                tx_ref=f"SEED-{uname.upper()}-01",
                tx_type='CREDIT',
                amount=bal,
                description="Verified IRCTC e-Wallet Initial Balance"
            ))
        if not AutopayMandate.query.filter_by(user_id=u.id).first():
            db.session.add(AutopayMandate(
                user_id=u.id,
                mandate_ref=f"NPCI-{u.id:04d}-AUTO",
                upi_id=f"{uname}@okaxis",
                bank_name="HDFC / ICICI UPI AutoPay",
                max_limit=15000.0,
                is_active=True
            ))
        if not MasterPassenger.query.filter_by(user_id=u.id).first():
            db.session.add_all([
                MasterPassenger(user_id=u.id, name=u.full_name, age=34, gender='Male', berth_preference='Lower', food_preference='Veg', id_card_type='Aadhaar', id_card_number='XXXX-4821', is_senior_citizen=False),
                MasterPassenger(user_id=u.id, name=f"Meenakshi {u.full_name.split()[-1]}", age=64, gender='Female', berth_preference='Lower', food_preference='Veg', id_card_type='Aadhaar', id_card_number='XXXX-9104', is_senior_citizen=True),
            ])
        if first_card and not UserLoyaltyAccount.query.filter_by(user_id=u.id).first():
            acc = UserLoyaltyAccount(
                user_id=u.id,
                card_product_id=first_card.id,
                masked_card_number=f"6521 •••• •••• {3100 + u.id}",
                points_balance=420,
                complimentary_lounge_passes=3,
                tier_status=f"{first_card.bank_name} Platinum"
            )
            db.session.add(acc)
            db.session.flush()
            db.session.add(LoyaltyTransaction(
                account_id=acc.id,
                tx_ref=f"LYL-SEED-{u.id}",
                tx_type='WELCOME_BONUS',
                points=420,
                description=f"Welcome & Rail Loyalty Points ({first_card.card_name})"
            ))
    db.session.commit()

    # 4. Seed Catering Outlets & Menu Items
    if CateringOutlet.query.first() is None:
        outlets_spec = [
            ('Saravana Bhavan TrackExpress', 'E_CATERING', st_id('MAS'), None, 'FSSAI-12420001091234', 'South Indian Vegetarian', 4.8, 100.0, 0.0, [
                ('Mini South Indian Tiffin', '2 Idlis, 1 Masala Dosa, Medu Vada, Sambar & 3 Chutneys', 145.0, 'Veg', 'Breakfast'),
                ('Special Vegetarian Thali', 'Rice, Sambar, Rasam, Kootu, Poriyal, Curd & Sweet', 210.0, 'Veg', 'Thali'),
                ('Ghee Pongal & Vada Combo', 'Hot Ven Pongal with crispy Medu Vada', 125.0, 'Veg', 'Breakfast'),
            ]),
            ("Domino's Pizza on Track", 'E_CATERING', st_id('CBE'), None, 'FSSAI-12419002088421', 'Italian / Pizzas', 4.6, 150.0, 20.0, [
                ('Margherita Medium Pizza', 'Fresh mozzarella cheese & herb tomato sauce', 269.0, 'Veg', 'Combo'),
                ('Peppy Paneer Personal Combo', 'Peppy Paneer pizza + Garlic Bread + Pepsi', 349.0, 'Veg', 'Combo'),
                ('Chicken Pepperoni Personal', 'Spicy chicken pepperoni medium crust', 379.0, 'Non-Veg', 'Combo'),
            ]),
            ('Madurai Murugan Idli Hub', 'E_CATERING', st_id('MDU'), None, 'FSSAI-12421004055110', 'Authentic Madurai Meals', 4.9, 90.0, 0.0, [
                ('4-Piece Malligai Idli & 4 Chutneys', 'Soft steamed idlis with Podi and Ghee', 110.0, 'Veg', 'Breakfast'),
                ('Madurai Jigarthanda Classic', 'Signature chilled Madurai dessert beverage', 85.0, 'Beverage', 'Snacks'),
            ]),
            ("MTR 1924 Express on Track", 'E_CATERING', st_id('SBC'), None, 'FSSAI-11220331002391', 'Karnataka Heritage & Jain Meals', 4.8, 120.0, 0.0, [
                ('MTR Special Rava Idli & Masala Dosa', 'Authentic Bengaluru style tiffin with sambar & coconut chutney', 165.0, 'Veg', 'Breakfast'),
                ('Shudh Jain Navratan Thali', 'No onion, no garlic special sattvic meal box', 240.0, 'Jain', 'Thali'),
            ]),
            ('Paragon Express Biryani Hub', 'E_CATERING', st_id('ERS'), None, 'FSSAI-11320007001920', 'Kerala & Malabar', 4.8, 130.0, 0.0, [
                ('Malabar Chicken Dum Biryani', 'Served with Raita & Date Pickle', 245.0, 'Non-Veg', 'Combo'),
                ('Kerala Parotta & Veg Kurma', '3 flaky parottas with mixed veg kurma', 140.0, 'Veg', 'Combo'),
            ]),
            ('Vande Bharat Executive Onboard Kitchen', 'ONBOARD_PANTRY', None, tr_id('20607') or tr_id('20631') or tr_id('20643'), 'FSSAI-10019011004501', 'Standardized Premium Train Meals', 4.7, 100.0, 0.0, [
                ('Vande Bharat Executive Breakfast Box', 'Veg Cutlet, Bread, Butter, Fruit Juice & Tea/Coffee', 155.0, 'Veg', 'Breakfast'),
                ('Vande Bharat Standard Evening Dinner', '2 Parathas, Dal Makhani, Paneer Curry, Rice & Gulab Jamun', 245.0, 'Veg', 'Thali'),
            ]),
            ('Kovai / Kerala Base Kitchen Pantry', 'ONBOARD_PANTRY', None, tr_id('12675'), 'FSSAI-10020012007788', 'IRCTC Base Kitchen Standardized', 4.5, 80.0, 0.0, [
                ('Standard IRCTC Veg Thali', '2 Roti, Rice, Dal, Seasonal Veg, Pickle', 120.0, 'Veg', 'Thali'),
                ('Egg Biryani Casserole', 'Hygienic foil-sealed heated meal box', 150.0, 'Non-Veg', 'Combo'),
            ]),
            ('Chennai Central IRCTC Food Plaza', 'FOOD_PLAZA', st_id('MAS'), None, 'FSSAI-12418009004411', 'Multi-Cuisine Food Plaza', 4.5, 50.0, 0.0, [
                ('Masala Dosa & Filter Coffee', 'Served hot at Platform 1 Food Plaza', 95.0, 'Veg', 'Breakfast'),
                ('Paneer Butter Masala Combo', '2 Naan, Paneer Curry & Jeera Rice', 180.0, 'Veg', 'Combo'),
            ]),
            ('Jan Ahaar Budget Cafeteria (Egmore)', 'JAN_AHAAR', st_id('MS'), None, 'FSSAI-12418009008822', 'Subsidized Budget Railway Meals', 4.4, 20.0, 0.0, [
                ('Janata Khana Budget Meal', '7 Poori, Aloo Sabji & Pickle (Official Railway Rate)', 20.0, 'Veg', 'Combo'),
                ('Economy Lemon Rice & Curd Rice', 'Budget traveler fresh meal pack', 40.0, 'Veg', 'Combo'),
            ]),
            ('IRCTC Rail Neer Supply Kiosk (MAS)', 'RAIL_NEER', st_id('MAS'), None, 'FSSAI-10017011000019', 'BIS Certified Packaged Water', 4.9, 15.0, 0.0, [
                ('Rail Neer 1 Litre Chilled Bottle', 'Official IRCTC BIS certified drinking water', 15.0, 'Beverage', 'Water'),
                ('Rail Neer 500ml Pocket Pack', 'Hygienically sealed 500ml water bottle', 10.0, 'Beverage', 'Water'),
                ('Rail Neer 6x1L Family Carton', 'Bulk hydration pack for group rail travel', 90.0, 'Beverage', 'Water'),
            ]),
            ('Thiruvananthapuram Rail Food Plaza', 'FOOD_PLAZA', st_id('TVC'), None, 'FSSAI-11319002003344', 'Kerala & South Indian Meals', 4.6, 60.0, 0.0, [
                ('Kerala Appam & Veg Stew', 'Soft lace hoppers with creamy coconut stew', 115.0, 'Veg', 'Breakfast'),
                ('Malabar Veg Sadhya Mini Pack', 'Matta rice, parippu, avial, thoran & payasam', 160.0, 'Veg', 'Thali'),
            ]),
        ]
        for o_name, cat, s_id, t_id, fssai, cuisine, rating, min_ord, fee, items in outlets_spec:
            outlet = CateringOutlet(
                name=o_name, category=cat, station_id=s_id, train_id=t_id,
                fssai_license=fssai, cuisine_type=cuisine, rating=rating,
                min_order_amount=min_ord, delivery_fee=fee, is_active=True
            )
            db.session.add(outlet)
            db.session.flush()
            for it_name, it_desc, it_price, m_type, m_cat in items:
                db.session.add(MenuItem(
                    outlet_id=outlet.id, name=it_name, description=it_desc,
                    price=it_price, meal_type=m_type, category=m_cat, is_available=True
                ))
        db.session.commit()

    # 5. Seed Station Stays & Executive Lounges
    if StationFacility.query.first() is None:
        facilities_spec = [
            (st_id('MAS'), 'RETIRING_ROOM', 'Chennai Central Deluxe AC Retiring Room', 'AC Double Bed Room', 180.0, 1400.0, 3, 12, 'Split AC, Attached Bathroom, TV, Fresh Linen, 24h Security'),
            (st_id('MAS'), 'DORMITORY', 'Chennai Central AC Dormitory Bunk Beds', 'AC Dormitory Bed', 70.0, 450.0, 3, 24, 'AC Hall, Individual Locker, Charging Socket, Common Bath'),
            (st_id('MAS'), 'EXECUTIVE_LOUNGE', 'IRCTC Airport-Style Executive Lounge (MAS Concourse)', 'Premium Lounge Access', 199.0, 999.0, 2, 40, 'High-Speed Wi-Fi, Recliners, Unlimited Buffet Meals, Wash & Change, Luggage Racks'),
            (st_id('SBC'), 'EXECUTIVE_LOUNGE', 'IRCTC Executive Lounge KSR Bengaluru (PF-1)', 'Airport-Style Lounge', 210.0, 1050.0, 2, 45, 'High-Speed Wi-Fi, Luxury Recliners, Hot Buffet, Shower Suites, Luggage Racks'),
            (st_id('TVC'), 'EXECUTIVE_LOUNGE', 'Thiruvananthapuram Central IRCTC Executive Lounge', 'Airport-Style Lounge', 180.0, 899.0, 2, 35, 'Wi-Fi, Recliners, Kerala Breakfast Buffet, Wash & Change, Cloak Room'),
            (st_id('MYS'), 'RETIRING_ROOM', 'Mysuru Junction Heritage AC Retiring Suite', 'AC Deluxe Suite', 160.0, 1250.0, 3, 10, 'King Bed, AC, Wi-Fi, Tea Kettle, 24h Reception'),
            (st_id('SBC'), 'RETIRING_ROOM', 'KSR Bengaluru Non-AC Standard Room', 'Non-AC Double Room', 95.0, 750.0, 3, 10, 'Ceiling Fan, Attached Washroom, Locker, Room Service'),
            (st_id('MDU'), 'EXECUTIVE_LOUNGE', 'Madurai Junction IRCTC Heritage Lounge', 'AC Waiting Lounge', 149.0, 799.0, 2, 30, 'Wi-Fi, Recliner Seats, South Indian Buffet, Wash & Change, Cloak Room'),
            (st_id('ERS'), 'DORMITORY', 'Ernakulam Junction Traveller AC Dormitory', 'AC Dormitory Bed', 65.0, 420.0, 3, 20, 'AC Capsule Beds, Locker, Purified Drinking Water, Clean Washrooms'),
            (st_id('CBE'), 'DORMITORY', 'Coimbatore Junction Clean AC Pod Dormitory', 'AC Dormitory Pod', 75.0, 480.0, 3, 18, 'Private AC Pods, USB-C Charging, Cloak Locker, RO Water'),
        ]
        for s_id, ftype, fname, rcat, hr, dr, mh, units, amen in facilities_spec:
            db.session.add(StationFacility(
                station_id=s_id, facility_type=ftype, name=fname, room_category=rcat,
                hourly_rate=hr, daily_rate=dr, min_hours=mh, total_units=units, amenities=amen, is_active=True
            ))
        db.session.commit()

    # 6. Seed Multi-Modal Flights (₹50L Insurance) & Buses
    if TransportService.query.first() is None:
        transports = [
            TransportService(mode='FLIGHT_DOMESTIC', operator_name='IndiGo Airlines', service_code='6E-512', origin_city='Chennai', origin_code='MAA', destination_city='Bengaluru', destination_code='BLR', departure_time='07:15', arrival_time='08:20', duration='1h 05m', seat_class='Economy Saver', base_fare=3299.0, complimentary_insurance_amount=5000000.0, available_seats=35),
            TransportService(mode='FLIGHT_DOMESTIC', operator_name='Air India', service_code='AI-430', origin_city='Chennai', origin_code='MAA', destination_city='New Delhi', destination_code='DEL', departure_time='09:40', arrival_time='12:30', duration='2h 50m', seat_class='Economy Flex', base_fare=5490.0, complimentary_insurance_amount=5000000.0, available_seats=28),
            TransportService(mode='FLIGHT_DOMESTIC', operator_name='Vistara / Air India', service_code='UK-834', origin_city='Bengaluru', origin_code='BLR', destination_city='Mumbai', destination_code='BOM', departure_time='16:15', arrival_time='18:00', duration='1h 45m', seat_class='Premium Economy', base_fare=4850.0, complimentary_insurance_amount=5000000.0, available_seats=22),
            TransportService(mode='FLIGHT_INTERNATIONAL', operator_name='Air India Express', service_code='IX-612', origin_city='Chennai', origin_code='MAA', destination_city='Dubai', destination_code='DXB', departure_time='22:10', arrival_time='01:15', duration='4h 35m', seat_class='International Economy', base_fare=14800.0, complimentary_insurance_amount=5000000.0, available_seats=40),
            TransportService(mode='FLIGHT_INTERNATIONAL', operator_name='Air India', service_code='AI-346', origin_city='Chennai', origin_code='MAA', destination_city='Singapore', destination_code='SIN', departure_time='23:55', arrival_time='06:45', duration='4h 20m', seat_class='International Economy', base_fare=16500.0, complimentary_insurance_amount=5000000.0, available_seats=30),
            TransportService(mode='BUS', operator_name='KSRTC Airavat Club Class', service_code='KSRTC-VOL-11', origin_city='Chennai', origin_code='MAS', destination_city='Bengaluru', destination_code='SBC', departure_time='22:30', arrival_time='05:15', duration='6h 45m', seat_class='Volvo AC Semi-Sleeper', base_fare=890.0, complimentary_insurance_amount=0.0, available_seats=36),
            TransportService(mode='BUS', operator_name='SETC Ultra Deluxe', service_code='SETC-AC-204', origin_city='Chennai', origin_code='MAS', destination_city='Madurai', destination_code='MDU', departure_time='21:45', arrival_time='05:40', duration='7h 55m', seat_class='AC Sleeper', base_fare=940.0, complimentary_insurance_amount=0.0, available_seats=30),
            TransportService(mode='BUS', operator_name='Kerala RTC Swift Garuda', service_code='SWIFT-GAR-08', origin_city='Kochi', origin_code='ERS', destination_city='Bengaluru', destination_code='SBC', departure_time='21:00', arrival_time='06:30', duration='9h 30m', seat_class='Volvo Multi-Axle AC', base_fare=1250.0, complimentary_insurance_amount=0.0, available_seats=32),
        ]
        db.session.add_all(transports)
        db.session.commit()

    # 7. Seed Hotels across India
    if Hotel.query.first() is None:
        hotels = [
            Hotel(name='Taj Coromandel IRCTC Partner Hotel', city='Chennai', state='Tamil Nadu', near_station_code='MAS', tier='5-Star Luxury', star_rating=4.9, room_type='Luxury Club Suite', price_per_night=9500.0, amenities='Breakfast Buffet, Swimming Pool, Station Pickup, Wi-Fi', available_rooms=10),
            Hotel(name='Ginger Rail Hub Hotel Chennai Central', city='Chennai', state='Tamil Nadu', near_station_code='MAS', tier='3-Star', star_rating=4.4, room_type='Standard Queen AC Room', price_per_night=2499.0, amenities='200m from MAS Gate, High-Speed Wi-Fi, All-Day Dining', available_rooms=25),
            Hotel(name='Madurai Regency Heritage Inn', city='Madurai', state='Tamil Nadu', near_station_code='MDU', tier='4-Star', star_rating=4.6, room_type='Executive Heritage Room', price_per_night=3600.0, amenities='Temple View, Complimentary Breakfast, Travel Desk', available_rooms=18),
            Hotel(name='KSR Bengaluru Yatri Niwas Lodge', city='Bengaluru', state='Karnataka', near_station_code='SBC', tier='Budget', star_rating=4.1, room_type='Clean AC Budget Room', price_per_night=1199.0, amenities='Walking distance to PF-1, 24h Check-in, Wi-Fi', available_rooms=30),
            Hotel(name='Le Meridien Kochi Marine Resort', city='Kochi', state='Kerala', near_station_code='ERS', tier='5-Star Luxury', star_rating=4.8, room_type='Backwater Deluxe Room', price_per_night=8200.0, amenities='Backwater View, Spa, Buffet Breakfast, Airport Transfer', available_rooms=12),
            Hotel(name='O by Tamara Thiruvananthapuram Rail Inn', city='Thiruvananthapuram', state='Kerala', near_station_code='TVC', tier='4-Star', star_rating=4.6, room_type='Executive AC Suite', price_per_night=3400.0, amenities='Close to TVC Central, Wi-Fi, Breakfast Included, Travel Desk', available_rooms=20),
            Hotel(name='Mysuru Palace Heritage Rail Stay', city='Mysuru', state='Karnataka', near_station_code='MYS', tier='3-Star', star_rating=4.5, room_type='Value Heritage AC Room', price_per_night=2150.0, amenities='500m from Mysuru Jn, Cafe, Luggage Lockers, Wi-Fi', available_rooms=22),
        ]
        db.session.add_all(hotels)
        db.session.commit()

    # 8. Seed Tour Packages, Bharat Gaurav Pilgrimage Trains & Luxury Heritage Trains
    if TourPackage.query.first() is None:
        dep_base = date.today() + timedelta(days=10)
        packages = [
            TourPackage(
                package_code='LUX-MHE-HOI',
                title="Maharajas' Express - The Heritage of India",
                category='LUXURY_TRAIN',
                theme='Royal Heritage Luxury Rail',
                carrier_name="Maharajas' Express Luxury Train",
                origin_city='Mumbai (MMCT)',
                destinations_covered='Mumbai - Udaipur - Jodhpur - Bikaner - Jaipur - Ranthambore - Agra - Delhi',
                duration_days=7, duration_nights=6,
                price_per_person=485000.0,
                inclusions='Private En-Suite Royal Cabin, Fine Dining, All Sightseeing, Butler Service',
                next_departure_date=dep_base + timedelta(days=15),
                available_slots=18
            ),
            TourPackage(
                package_code='LUX-GC-POK',
                title='The Golden Chariot - Pride of Karnataka',
                category='LUXURY_TRAIN',
                theme='South Indian Royal Luxury Rail',
                carrier_name='Golden Chariot Heritage Train',
                origin_city='Bengaluru (YPR)',
                destinations_covered='Bengaluru - Nanjangud - Mysuru - Halebidu - Chikmagalur - Hampi - Goa',
                duration_days=6, duration_nights=5,
                price_per_person=295000.0,
                inclusions='Palatial Cabin, Gourmet Dining Carriages, Safari & Monument Entry',
                next_departure_date=dep_base + timedelta(days=20),
                available_slots=20
            ),
            TourPackage(
                package_code='BG-RAMAYANA',
                title='Shri Ramayana Yatra - Ramayana Circuit',
                category='BHARAT_GAURAV',
                theme='Ramayana Circuit Pilgrimage',
                carrier_name='Bharat Gaurav Deluxe Tourist Train',
                origin_city='New Delhi / Chennai',
                destinations_covered='Ayodhya - Nandigram - Janakpur - Sitamarhi - Buxar - Varanasi - Chitrakoot - Hampi - Rameshwaram',
                duration_days=18, duration_nights=17,
                price_per_person=68500.0,
                inclusions='3AC/2AC Coach Berth, Veg Meals, Hotel Stays, Temple Darshan Transfers, Insurance',
                next_departure_date=dep_base + timedelta(days=5),
                available_slots=45
            ),
            TourPackage(
                package_code='BG-JYOTIRLINGA',
                title='Dwadash Jyotirlinga Pilgrimage Special',
                category='BHARAT_GAURAV',
                theme='Jyotirlinga Darshan Circuit',
                carrier_name='Bharat Gaurav Theme Train',
                origin_city='Madurai / Chennai (MDU/MAS)',
                destinations_covered='Mahakaleshwar - Omkareshwar - Somnath - Nageshwar - Trimbakeshwar - Bhimashankar - Grishneshwar',
                duration_days=11, duration_nights=10,
                price_per_person=24900.0,
                inclusions='Train Journey, Dharmashala/Hotel Night Stays, Morning Tea & All Veg Meals',
                next_departure_date=dep_base + timedelta(days=8),
                available_slots=60
            ),
            TourPackage(
                package_code='DOM-KER-MUN',
                title='Kerala Backwaters, Munnar & Alleppey Escape',
                category='DOMESTIC_HOLIDAY',
                theme='Nature & Houseboat Holiday',
                carrier_name='IRCTC Rail & AC Cab Package',
                origin_city='Ernakulam (ERS)',
                destinations_covered='Cochin - Munnar Tea Gardens - Thekkady - Alleppey Luxury Houseboat',
                duration_days=5, duration_nights=4,
                price_per_person=16400.0,
                inclusions='3-Star Hotels + Houseboat Stay, Sightseeing AC Cab, Daily Breakfast & Dinner',
                next_departure_date=dep_base + timedelta(days=3),
                available_slots=30
            ),
            TourPackage(
                package_code='INTL-DXB-SIN',
                title='IRCTC Dubai & Singapore International Splendour',
                category='INTERNATIONAL_HOLIDAY',
                theme='Global Family Holiday',
                carrier_name='IRCTC International Air Tour',
                origin_city='Chennai / Bengaluru / Delhi',
                destinations_covered='Burj Khalifa Dubai - Desert Safari - Marina Bay Singapore - Sentosa Island',
                duration_days=7, duration_nights=6,
                price_per_person=89500.0,
                inclusions='Return Economy Flights + ₹50L Insurance, 4-Star Hotels, Visa Assistance, Sightseeing',
                next_departure_date=dep_base + timedelta(days=25),
                available_slots=25
            ),
        ]
        db.session.add_all(packages)
        db.session.commit()

    # 9. Seed Real-World Pre-Linked Catering, Station Stay & Rail Madad Records (when bookings exist)
    first_booking = Booking.query.order_by(Booking.id.asc()).first()
    if first_booking and CateringOrder.query.first() is None:
        first_outlet = CateringOutlet.query.filter_by(category='E_CATERING').first()
        first_item = MenuItem.query.filter_by(outlet_id=first_outlet.id).first() if first_outlet else None
        if first_outlet and first_item:
            co = CateringOrder(
                order_ref='ECAT-451001',
                user_id=first_booking.user_id,
                booking_id=first_booking.id,
                pnr=first_booking.pnr,
                outlet_id=first_outlet.id,
                delivery_station_id=first_booking.from_station_id,
                coach_seat='C1 / 12',
                total_amount=first_item.price,
                payment_method='EWALLET',
                status='CONFIRMED'
            )
            db.session.add(co)
            db.session.flush()
            db.session.add(CateringOrderItem(
                order_id=co.id, menu_item_id=first_item.id,
                item_name=first_item.name, quantity=1, unit_price=first_item.price
            ))

    if first_booking and FacilityBooking.query.first() is None:
        lounge = StationFacility.query.filter_by(facility_type='EXECUTIVE_LOUNGE').first()
        if lounge:
            db.session.add(FacilityBooking(
                booking_ref='STAY-451001',
                user_id=first_booking.user_id,
                facility_id=lounge.id,
                booking_id=first_booking.id,
                pnr=first_booking.pnr,
                check_in_time=datetime.combine(date.today() + timedelta(days=1), time(8, 0)),
                duration_hours=3,
                duration_type='HOURLY',
                guests_count=1,
                total_amount=round(lounge.hourly_rate * 3, 2),
                payment_method='UPI',
                status='CONFIRMED'
            ))

    if RailMadadComplaint.query.first() is None:
        anand = users_by_name.get('anand')
        sample_pnr = first_booking.pnr if first_booking else '4510000001'
        sample_train = first_booking.train.train_number if (first_booking and first_booking.train) else '20607'
        db.session.add_all([
            RailMadadComplaint(
                reference_no='RM-261208-SAMPLE01',
                user_id=anand.id if anand else (first_booking.user_id if first_booking else None),
                pnr=sample_pnr,
                train_number=sample_train,
                coach_seat='C1 / 12',
                incident_category='Electrical / AC Not Working',
                priority='HIGH',
                description='AC cooling in coach bay needs inspection prior to Salem halt.',
                contact_phone='9840123456',
                status='RESOLVED',
                assigned_unit='Train Escorting Electrical Technician',
                admin_remarks='Technician reset HVAC thermostat valve; cooling restored to 22°C.'
            ),
            RailMadadComplaint(
                reference_no='RM-261208-SAMPLE02',
                user_id=anand.id if anand else (first_booking.user_id if first_booking else None),
                train_number='12675',
                coach_seat='C2 / 14',
                incident_category='Coach Cleanliness',
                priority='NORMAL',
                description='Request washroom cleaning at Erode Junction halt.',
                contact_phone='9840123456',
                status='ASSIGNED',
                assigned_unit='On-Board Housekeeping Service (OBHS)',
                admin_remarks='Auto-routed to Kovai Express OBHS Supervisor.'
            ),
        ])
    db.session.commit()

    print("--> IRCTC Ecosystem Seeding Completed Successfully in MySQL!")
    return True
