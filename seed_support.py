"""
Idempotent MySQL Seeder for Train Booking Checkout Helpers:
- 11 Indian Languages + English UI Translations
- Master Passenger List (for 1-tap Tatkal & Regular checkouts)
- IRCTC e-Wallets & UPI AutoPay Mandates (zero-gateway-fee train payments & refunds)
"""
from models import (
    db, User, Language, UiTranslation, MasterPassenger,
    Wallet, WalletTransaction, AutopayMandate
)


def is_train_support_seeded():
    try:
        return (
            Language.query.first() is not None and
            Wallet.query.first() is not None
        )
    except Exception:
        return False


def seed_train_support_if_empty():
    if is_train_support_seeded():
        return False
    return seed_train_support_data()


def seed_train_support_data():
    print("--> Seeding Train Booking Languages, Master Travelers & e-Wallets into MySQL...")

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
            'hero_subtitle': 'Fast, Seamless Online Train Ticket Reservations Across India',
            'book_ticket_heading': 'BOOK TRAIN TICKET',
            'from_station_label': 'From Station',
            'to_station_label': 'To Station',
            'journey_date_label': 'Date of Journey',
            'search_trains_btn': 'SEARCH TRAINS',
            'nav_trains': 'Book Trains',
            'nav_chart_vacancy': 'Chart Vacancy',
            'nav_pnr': 'PNR Status',
            'nav_schedule': 'Schedules',
            'nav_wallet': 'e-Wallet & AutoPay',
        },
        'hi': {
            'hero_title': 'भारतीय रेल',
            'hero_subtitle': 'ऑनलाइन ट्रेन टिकट बुकिंग और आरक्षण प्रणाली',
            'book_ticket_heading': 'ट्रेन टिकट बुक करें',
            'from_station_label': 'प्रस्थान स्टेशन',
            'to_station_label': 'गंतव्य स्टेशन',
            'journey_date_label': 'यात्रा की तिथि',
            'search_trains_btn': 'ट्रेन खोजें',
            'nav_trains': 'ट्रेन बुक करें',
            'nav_chart_vacancy': 'चार्ट खाली सीट',
            'nav_pnr': 'पीएनआर स्थिति',
            'nav_schedule': 'समय सारिणी',
            'nav_wallet': 'ई-वॉलेट और ऑटोपे',
        },
        'ta': {
            'hero_title': 'இந்திய ரயில்வே',
            'hero_subtitle': 'ஆன்லைன் ரயில் டிக்கெட் முன்பதிவு தளம்',
            'book_ticket_heading': 'ரயில் டிக்கெட் முன்பதிவு',
            'from_station_label': 'புறப்படும் நிலையம்',
            'to_station_label': 'சேரும் நிலையம்',
            'journey_date_label': 'பயண தேதி',
            'search_trains_btn': 'ரயில்களைத் தேடு',
            'nav_trains': 'ரயில் முன்பதிவு',
            'nav_chart_vacancy': 'காலி இருக்கை',
            'nav_pnr': 'PNR நிலை',
            'nav_schedule': 'அட்டவணை',
            'nav_wallet': 'இ-வாலட்',
        },
        'te': {
            'hero_title': 'భారతీయ రైల్వే',
            'hero_subtitle': 'ఆన్‌లైన్ రైలు టికెట్ రిజర్వేషన్ సిస్టమ్',
            'book_ticket_heading': 'రైలు టికెట్ బుక్ చేయండి',
            'from_station_label': 'బయలుదేరే స్టేషన్',
            'to_station_label': 'గమ్యస్థానం స్టేషన్',
            'journey_date_label': 'ప్రయాణ తేదీ',
            'search_trains_btn': 'రైళ్లను శోధించండి',
            'nav_trains': 'రైళ్లు',
            'nav_chart_vacancy': 'ఖాళీ సీట్లు',
            'nav_pnr': 'PNR స్థితి',
            'nav_schedule': 'సమయపట్టిక',
            'nav_wallet': 'ఇ-వాలెట్',
        },
        'kn': {
            'hero_title': 'ಭಾರತೀಯ ರೈಲ್ವೆ',
            'hero_subtitle': 'ಆನ್‌ಲೈನ್ ರೈಲು ಟಿಕೆಟ್ ಬುಕಿಂಗ್ ವೇದಿಕೆ',
            'book_ticket_heading': 'ರೈಲು ಟಿಕೆಟ್ ಬುಕ್ ಮಾಡಿ',
            'from_station_label': 'ಹೊರಡುವ ನಿಲ್ದಾಣ',
            'to_station_label': 'ತಲುಪುವ ನಿಲ್ದಾಣ',
            'journey_date_label': 'ಪ್ರಯಾಣದ ದಿನಾಂಕ',
            'search_trains_btn': 'ರೈಲುಗಳನ್ನು ಹುಡುಕಿ',
            'nav_trains': 'ರೈಲುಗಳು',
            'nav_chart_vacancy': 'ಖಾಲಿ ಸೀಟುಗಳು',
            'nav_pnr': 'PNR ಸ್ಥಿತಿ',
            'nav_schedule': 'ವೇಳಾಪಟ್ಟಿ',
            'nav_wallet': 'ಇ-ವ್ಯಾಲೆಟ್',
        },
        'ml': {
            'hero_title': 'ഇന്ത്യൻ റെയിൽവേ',
            'hero_subtitle': 'ഓൺലൈൻ ട്രെയിൻ ടിക്കറ്റ് റിസർവേഷൻ',
            'book_ticket_heading': 'ട്രെയിൻ ടിക്കറ്റ് ബുക്ക് ചെയ്യുക',
            'from_station_label': 'പുറപ്പെടുന്ന സ്റ്റേഷൻ',
            'to_station_label': 'എത്തിച്ചേരുന്ന സ്റ്റേഷൻ',
            'journey_date_label': 'യാത്രാ തീയതി',
            'search_trains_btn': 'ട്രെയിനുകൾ തിരയുക',
            'nav_trains': 'ട്രെയിനുകൾ',
            'nav_chart_vacancy': 'ഒഴിവുള്ള സീറ്റുകൾ',
            'nav_pnr': 'PNR സ്റ്റാറ്റസ്',
            'nav_schedule': 'സമയക്രമം',
            'nav_wallet': 'ഇ-വാലറ്റ്',
        },
        'bn': {
            'hero_title': 'ভারতীয় রেল',
            'hero_subtitle': 'নিরাপদ ও দ্রুত অনলাইন ট্রেন টিকিট বুকিং',
            'book_ticket_heading': 'ট্রেন টিকিট বুক করুন',
            'from_station_label': 'যাত্রা শুরুর স্টেশন',
            'to_station_label': 'গন্তব্য স্টেশন',
            'journey_date_label': 'যাত্রার তারিখ',
            'search_trains_btn': 'ট্রেন খুঁজুন',
            'nav_trains': 'ট্রেন বুকিং',
            'nav_chart_vacancy': 'খালি আসন',
            'nav_pnr': 'PNR স্ট্যাটাস',
            'nav_schedule': 'সময়সূচী',
            'nav_wallet': 'ই-ওয়ালেট',
        },
        'mr': {
            'hero_title': 'भारतीय रेल्वे',
            'hero_subtitle': 'ऑनलाइन रेल्वे तिकीट आरक्षण प्रणाली',
            'book_ticket_heading': 'रेल्वे तिकीट बुक करा',
            'from_station_label': 'प्रस्थान स्थानक',
            'to_station_label': 'गंतव्य स्थानक',
            'journey_date_label': 'प्रवास तारीख',
            'search_trains_btn': 'गाड्या शोधा',
            'nav_trains': 'रेल्वे तिकीट',
            'nav_chart_vacancy': 'रिक्त जागा',
            'nav_pnr': 'PNR स्थिती',
            'nav_schedule': 'वेळापत्रक',
            'nav_wallet': 'ई-वॉलेट',
        },
        'gu': {
            'hero_title': 'ભારતીય રેલવે',
            'hero_subtitle': 'ઓનલાઇન ટ્રેન ટિકિટ બુકિંગ સિસ્ટમ',
            'book_ticket_heading': 'ટ્રેન ટિકિટ બુક કરો',
            'from_station_label': 'પ્રસ્થાન સ્ટેશન',
            'to_station_label': 'ગંતવ્ય સ્ટેશન',
            'journey_date_label': 'મુસાફરીની તારીખ',
            'search_trains_btn': 'ટ્રેનો શોધો',
            'nav_trains': 'ટ્રેન બુકિંગ',
            'nav_chart_vacancy': 'ખાલી બેઠકો',
            'nav_pnr': 'PNR સ્થિતિ',
            'nav_schedule': 'સમયપત્રક',
            'nav_wallet': 'ઈ-વોલેટ',
        },
        'pa': {
            'hero_title': 'ਭਾਰਤੀ ਰੇਲਵੇ',
            'hero_subtitle': 'ਆਨਲਾਈਨ ਟ੍ਰੇਨ ਟਿਕਟ ਬੁਕਿੰਗ ਸਿਸਟਮ',
            'book_ticket_heading': 'ਟ੍ਰੇਨ ਟਿਕਟ ਬੁੱਕ ਕਰੋ',
            'from_station_label': 'ਸ਼ੁਰੂਆਤੀ ਸਟੇਸ਼ਨ',
            'to_station_label': 'ਮੰਜ਼ਿਲ ਸਟੇਸ਼ਨ',
            'journey_date_label': 'ਯਾਤਰਾ ਦੀ ਮਿਤੀ',
            'search_trains_btn': 'ਟ੍ਰੇਨਾਂ ਖੋਜੋ',
            'nav_trains': 'ਟ੍ਰੇਨ ਬੁਕਿੰਗ',
            'nav_chart_vacancy': 'ਖਾਲੀ ਸੀਟਾਂ',
            'nav_pnr': 'PNR ਸਥਿਤੀ',
            'nav_schedule': 'ਸਮਾਂ-ਸਾਰਣੀ',
            'nav_wallet': 'ਈ-ਵਾਲਿਟ',
        },
        'or': {
            'hero_title': 'ଭାରତୀୟ ରେଳବାଇ',
            'hero_subtitle': 'ଅନଲାଇନ୍ ଟ୍ରେନ୍ ଟିକେଟ୍ ବୁକିଂ ବ୍ୟବସ୍ଥା',
            'book_ticket_heading': 'ଟ୍ରେନ୍ ଟିକେଟ୍ ବୁକ୍ କରନ୍ତୁ',
            'from_station_label': 'ଆରମ୍ଭ ଷ୍ଟେସନ୍',
            'to_station_label': 'ଗନ୍ତବ୍ୟ ଷ୍ଟେସନ୍',
            'journey_date_label': 'ଯାତ୍ରା ତାରିଖ',
            'search_trains_btn': 'ଟ୍ରେନ୍ ଖୋଜନ୍ତୁ',
            'nav_trains': 'ଟ୍ରେନ୍ ବୁକିଂ',
            'nav_chart_vacancy': 'ଖାଲି ସିଟ୍',
            'nav_pnr': 'PNR ସ୍ଥିତି',
            'nav_schedule': 'ସମୟସାରଣୀ',
            'nav_wallet': 'ଇ-ୱାଲେଟ୍',
        },
        'as': {
            'hero_title': 'ভাৰতীয় ৰেলৱে',
            'hero_subtitle': 'অনলাইন ট্ৰেইন টিকট সংৰক্ষণ ব্যৱস্থা',
            'book_ticket_heading': 'ট্ৰেইন টিকট বুক কৰক',
            'from_station_label': 'যাত্ৰা আৰম্ভ ষ্টেচন',
            'to_station_label': 'গন্তব্য ষ্টেচন',
            'journey_date_label': 'যাত্ৰাৰ তাৰিখ',
            'search_trains_btn': 'ট্ৰেইন বিচাৰক',
            'nav_trains': 'ট্ৰেইন বুকিং',
            'nav_chart_vacancy': 'খালী আসন',
            'nav_pnr': 'PNR স্থিতি',
            'nav_schedule': 'সময়সূচী',
            'nav_wallet': 'ই-ৱালেট',
        },
    }
    for lang_code, kv in translations_data.items():
        for k, v in kv.items():
            existing_tr = UiTranslation.query.filter_by(language_code=lang_code, trans_key=k).first()
            if existing_tr:
                existing_tr.trans_value = v
            else:
                db.session.add(UiTranslation(language_code=lang_code, trans_key=k, trans_value=v))
    db.session.commit()

    users_by_name = {u.username: u for u in User.query.all()}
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
                MasterPassenger(user_id=u.id, name=u.full_name, age=34, gender='Male', berth_preference='Lower', food_preference='No Preference', id_card_type='Aadhaar', id_card_number='XXXX-4821', is_senior_citizen=False),
                MasterPassenger(user_id=u.id, name=f"Meenakshi {u.full_name.split()[-1]}", age=64, gender='Female', berth_preference='Lower', food_preference='No Preference', id_card_type='Aadhaar', id_card_number='XXXX-9104', is_senior_citizen=True),
            ])
    db.session.commit()
    print("--> Train Booking Support Data Seeded Successfully!")
    return True
