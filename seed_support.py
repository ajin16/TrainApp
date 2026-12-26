from models import (
    AutopayMandate,
    Language,
    MasterPassenger,
    UiTranslation,
    User,
    Wallet,
    WalletTransaction,
    db,
)
from services.i18n_service import invalidate_i18n_cache

LANGUAGES_DATA = [
    ("en", "English", "English", 1),
    ("hi", "Hindi", "हिन्दी", 2),
    ("ta", "Tamil", "தமிழ்", 3),
    ("te", "Telugu", "తెలుగు", 4),
    ("kn", "Kannada", "ಕನ್ನಡ", 5),
    ("ml", "Malayalam", "മലയാളം", 6),
    ("bn", "Bengali", "বাংলা", 7),
    ("mr", "Marathi", "मराठी", 8),
    ("gu", "Gujarati", "ગુજરાતી", 9),
    ("pa", "Punjabi", "ਪੰਜਾਬੀ", 10),
    ("or", "Odia", "ଓଡ଼ିଆ", 11),
    ("as", "Assamese", "অসমীয়া", 12),
]

TRANSLATIONS_DATA = {
    "en": {
        "book_ticket_heading": "BOOK TRAIN TICKET",
        "from_station_label": "From Station",
        "hero_subtitle": "Fast, Seamless Online Train Ticket Reservations Across India",
        "hero_title": "INDIAN RAILWAYS",
        "journey_date_label": "Date of Journey",
        "nav_chart_vacancy": "Chart Vacancy",
        "nav_pnr": "PNR Status",
        "nav_schedule": "Schedules",
        "nav_trains": "Book Trains",
        "nav_wallet": "e-Wallet & AutoPay",
        "search_trains_btn": "SEARCH TRAINS",
        "to_station_label": "To Station",
    },
    "hi": {
        "book_ticket_heading": "ट्रेन टिकट बुक करें",
        "from_station_label": "प्रस्थान स्टेशन",
        "hero_subtitle": "ऑनलाइन ट्रेन टिकट बुकिंग और आरक्षण प्रणाली",
        "hero_title": "भारतीय रेल",
        "journey_date_label": "यात्रा की तिथि",
        "nav_chart_vacancy": "चार्ट खाली सीट",
        "nav_pnr": "पीएनआर स्थिति",
        "nav_schedule": "समय सारिणी",
        "nav_trains": "ट्रेन बुक करें",
        "nav_wallet": "ई-वॉलेट और ऑटोपे",
        "search_trains_btn": "ट्रेन खोजें",
        "to_station_label": "गंतव्य स्टेशन",
    },
    "ta": {
        "book_ticket_heading": "ரயில் டிக்கெட் முன்பதிவு",
        "from_station_label": "புறப்படும் நிலையம்",
        "hero_subtitle": "ஆன்லைன் ரயில் டிக்கெட் முன்பதிவு தளம்",
        "hero_title": "இந்திய ரயில்வே",
        "journey_date_label": "பயண தேதி",
        "nav_chart_vacancy": "காலி இருக்கை",
        "nav_pnr": "PNR நிலை",
        "nav_schedule": "அட்டவணை",
        "nav_trains": "ரயில் முன்பதிவு",
        "nav_wallet": "இ-வாலட்",
        "search_trains_btn": "ரயில்களைத் தேடு",
        "to_station_label": "சேரும் நிலையம்",
    },
    "te": {
        "book_ticket_heading": "రైలు టికెట్ బుక్ చేయండి",
        "from_station_label": "బయలుదేరే స్టేషన్",
        "hero_subtitle": "ఆన్‌లైన్ రైలు టికెట్ రిజర్వేషన్ సిస్టమ్",
        "hero_title": "భారతీయ రైల్వే",
        "journey_date_label": "ప్రయాణ తేదీ",
        "nav_chart_vacancy": "ఖాళీ సీట్లు",
        "nav_pnr": "PNR స్థితి",
        "nav_schedule": "సమయపట్టిక",
        "nav_trains": "రైళ్లు",
        "nav_wallet": "ఇ-వాలెట్",
        "search_trains_btn": "రైళ్లను శోధించండి",
        "to_station_label": "గమ్యస్థానం స్టేషన్",
    },
    "kn": {
        "book_ticket_heading": "ರೈಲು ಟಿಕೆಟ್ ಬುಕ್ ಮಾಡಿ",
        "from_station_label": "ಹೊರಡುವ ನಿಲ್ದಾಣ",
        "hero_subtitle": "ಆನ್‌ಲೈನ್ ರೈಲು ಟಿಕೆಟ್ ಬುಕಿಂಗ್ ವೇದಿಕೆ",
        "hero_title": "ಭಾರತೀಯ ರೈಲ್ವೆ",
        "journey_date_label": "ಪ್ರಯಾಣದ ದಿನಾಂಕ",
        "nav_chart_vacancy": "ಖಾಲಿ ಸೀಟುಗಳು",
        "nav_pnr": "PNR ಸ್ಥಿತಿ",
        "nav_schedule": "ವೇಳಾಪಟ್ಟಿ",
        "nav_trains": "ರೈಲುಗಳು",
        "nav_wallet": "ಇ-ವ್ಯಾಲೆಟ್",
        "search_trains_btn": "ರೈಲುಗಳನ್ನು ಹುಡುಕಿ",
        "to_station_label": "ತಲುಪುವ ನಿಲ್ದಾಣ",
    },
    "ml": {
        "book_ticket_heading": "ട്രെയിൻ ടിക്കറ്റ് ബുക്ക് ചെയ്യുക",
        "from_station_label": "പുറപ്പെടുന്ന സ്റ്റേഷൻ",
        "hero_subtitle": "ഓൺലൈൻ ട്രെയിൻ ടിക്കറ്റ് റിസർവേഷൻ",
        "hero_title": "ഇന്ത്യൻ റെയിൽവേ",
        "journey_date_label": "യാത്രാ തീയതി",
        "nav_chart_vacancy": "ഒഴിവുള്ള സീറ്റുകൾ",
        "nav_pnr": "PNR സ്റ്റാറ്റസ്",
        "nav_schedule": "സമയക്രമം",
        "nav_trains": "ട്രെയിനുകൾ",
        "nav_wallet": "ഇ-വാലറ്റ്",
        "search_trains_btn": "ട്രെയിനുകൾ തിരയുക",
        "to_station_label": "എത്തിച്ചേരുന്ന സ്റ്റേഷൻ",
    },
    "bn": {
        "book_ticket_heading": "ট্রেন টিকিট বুক করুন",
        "from_station_label": "যাত্রা শুরুর স্টেশন",
        "hero_subtitle": "নিরাপদ ও দ্রুত অনলাইন ট্রেন টিকিট বুকিং",
        "hero_title": "ভারতীয় রেল",
        "journey_date_label": "যাত্রার তারিখ",
        "nav_chart_vacancy": "খালি আসন",
        "nav_pnr": "PNR স্ট্যাটাস",
        "nav_schedule": "সময়সূচী",
        "nav_trains": "ট্রেন বুকিং",
        "nav_wallet": "ই-ওয়ালেট",
        "search_trains_btn": "ট্রেন খুঁজুন",
        "to_station_label": "গন্তব্য স্টেশন",
    },
    "mr": {
        "book_ticket_heading": "रेल्वे तिकीट बुक करा",
        "from_station_label": "प्रस्थान स्थानक",
        "hero_subtitle": "ऑनलाइन रेल्वे तिकीट आरक्षण प्रणाली",
        "hero_title": "भारतीय रेल्वे",
        "journey_date_label": "प्रवास तारीख",
        "nav_chart_vacancy": "रिक्त जागा",
        "nav_pnr": "PNR स्थिती",
        "nav_schedule": "वेळापत्रक",
        "nav_trains": "रेल्वे तिकीट",
        "nav_wallet": "ई-वॉलेट",
        "search_trains_btn": "गाड्या शोधा",
        "to_station_label": "गंतव्य स्थानक",
    },
    "gu": {
        "book_ticket_heading": "ટ્રેન ટિકિટ બુક કરો",
        "from_station_label": "પ્રસ્થાન સ્ટેશન",
        "hero_subtitle": "ઓનલાઇન ટ્રેન ટિકિટ બુકિંગ સિસ્ટમ",
        "hero_title": "ભારતીય રેલવે",
        "journey_date_label": "મુસાફરીની તારીખ",
        "nav_chart_vacancy": "ખાલી બેઠકો",
        "nav_pnr": "PNR સ્થિતિ",
        "nav_schedule": "સમયપત્રક",
        "nav_trains": "ટ્રેન બુકિંગ",
        "nav_wallet": "ઈ-વોલેટ",
        "search_trains_btn": "ટ્રેનો શોધો",
        "to_station_label": "ગંતવ્ય સ્ટેશન",
    },
    "pa": {
        "book_ticket_heading": "ਟ੍ਰੇਨ ਟਿਕਟ ਬੁੱਕ ਕਰੋ",
        "from_station_label": "ਸ਼ੁਰੂਆਤੀ ਸਟੇਸ਼ਨ",
        "hero_subtitle": "ਆਨਲਾਈਨ ਟ੍ਰੇਨ ਟਿਕਟ ਬੁਕਿੰਗ ਸਿਸਟਮ",
        "hero_title": "ਭਾਰਤੀ ਰੇਲਵੇ",
        "journey_date_label": "ਯਾਤਰਾ ਦੀ ਮਿਤੀ",
        "nav_chart_vacancy": "ਖਾਲੀ ਸੀਟਾਂ",
        "nav_pnr": "PNR ਸਥਿਤੀ",
        "nav_schedule": "ਸਮਾਂ-ਸਾਰਣੀ",
        "nav_trains": "ਟ੍ਰੇਨ ਬੁਕਿੰਗ",
        "nav_wallet": "ਈ-ਵਾਲਿਟ",
        "search_trains_btn": "ਟ੍ਰੇਨਾਂ ਖੋਜੋ",
        "to_station_label": "ਮੰਜ਼ਿਲ ਸਟੇਸ਼ਨ",
    },
    "or": {
        "book_ticket_heading": "ଟ୍ରେନ୍ ଟିକେଟ୍ ବୁକ୍ କରନ୍ତୁ",
        "from_station_label": "ଆରମ୍ଭ ଷ୍ଟେସନ୍",
        "hero_subtitle": "ଅନଲାଇନ୍ ଟ୍ରେନ୍ ଟିକେଟ୍ ବୁକିଂ ବ୍ୟବସ୍ଥା",
        "hero_title": "ଭାରତୀୟ ରେଳବାଇ",
        "journey_date_label": "ଯାତ୍ରା ତାରିଖ",
        "nav_chart_vacancy": "ଖାଲି ସିଟ୍",
        "nav_pnr": "PNR ସ୍ଥିତି",
        "nav_schedule": "ସମୟସାରଣୀ",
        "nav_trains": "ଟ୍ରେନ୍ ବୁକିଂ",
        "nav_wallet": "ଇ-ୱାଲେଟ୍",
        "search_trains_btn": "ଟ୍ରେନ୍ ଖୋଜନ୍ତୁ",
        "to_station_label": "ଗନ୍ତବ୍ୟ ଷ୍ଟେସନ୍",
    },
    "as": {
        "book_ticket_heading": "ট্ৰেইন টিকট বুক কৰক",
        "from_station_label": "যাত্ৰা আৰম্ভ ষ্টেচন",
        "hero_subtitle": "অনলাইন ট্ৰেইন টিকট সংৰক্ষণ ব্যৱস্থা",
        "hero_title": "ভাৰতীয় ৰেলৱে",
        "journey_date_label": "যাত্ৰাৰ তাৰিখ",
        "nav_chart_vacancy": "খালী আসন",
        "nav_pnr": "PNR স্থিতি",
        "nav_schedule": "সময়সূচী",
        "nav_trains": "ট্ৰেইন বুকিং",
        "nav_wallet": "ই-ৱালেট",
        "search_trains_btn": "ট্ৰেইন বিচাৰক",
        "to_station_label": "গন্তব্য ষ্টেচন",
    },
}

WALLET_BALANCES = {
    "anand": 4500.0,
    "karthik": 3200.0,
    "lakshmi": 2800.0,
    "passenger": 5000.0,
    "priya": 3600.0,
    "suresh": 2500.0,
    "divya": 4100.0,
    "venkat": 3000.0,
    "meena": 2900.0,
}


def seed_support_data() -> None:
    """Idempotently seed 12 languages, 144 translations, wallets, AutoPay mandates & Master Passengers."""
    existing_langs = {l.code for l in Language.query.all()}
    for code, name, native_name, order in LANGUAGES_DATA:
        if code not in existing_langs:
            db.session.add(
                Language(
                    code=code,
                    name=name,
                    native_name=native_name,
                    is_active=True,
                    display_order=order,
                )
            )
    db.session.flush()

    existing_trans = {
        (t.language_code, t.trans_key) for t in UiTranslation.query.all()
    }
    for lang_code, kv in TRANSLATIONS_DATA.items():
        for k, v in kv.items():
            if (lang_code, k) not in existing_trans:
                db.session.add(
                    UiTranslation(language_code=lang_code, trans_key=k, trans_value=v)
                )

    passenger_users = User.query.filter_by(role="user").order_by(User.id.asc()).all()
    for u in passenger_users:
        wallet = Wallet.query.filter_by(user_id=u.id).first()
        if not wallet:
            bal = WALLET_BALANCES.get(u.username, 2500.0)
            wallet = Wallet(
                user_id=u.id,
                ewallet_id=f"IRW{1000000 + u.id}",
                balance=bal,
                is_verified=True,
            )
            db.session.add(wallet)
            db.session.flush()
            db.session.add(
                WalletTransaction(
                    wallet_id=wallet.id,
                    tx_ref=f"SEED-{u.username.upper()}-01",
                    tx_type="CREDIT",
                    amount=bal,
                    description="Verified IRCTC e-Wallet Initial Balance",
                )
            )

        if not AutopayMandate.query.filter_by(user_id=u.id).first():
            db.session.add(
                AutopayMandate(
                    user_id=u.id,
                    mandate_ref=f"NPCI-{u.id:04d}-AUTO",
                    upi_id=f"{u.username}@okaxis",
                    bank_name="HDFC / ICICI UPI AutoPay",
                    max_limit=15000.0,
                    is_active=True,
                )
            )

        if not MasterPassenger.query.filter_by(user_id=u.id).first():
            surname = u.full_name.split()[-1] if " " in u.full_name else "Rail"
            db.session.add(
                MasterPassenger(
                    user_id=u.id,
                    name=u.full_name,
                    age=34,
                    gender="Male" if u.username not in ("lakshmi", "priya", "divya", "meena") else "Female",
                    berth_preference="Lower",
                    food_preference="No Preference",
                    id_card_type="Aadhaar",
                    id_card_number="XXXX-4821",
                    is_senior_citizen=False,
                )
            )
            db.session.add(
                MasterPassenger(
                    user_id=u.id,
                    name=f"Meenakshi {surname}",
                    age=64,
                    gender="Female",
                    berth_preference="Lower",
                    food_preference="No Preference",
                    id_card_type="Aadhaar",
                    id_card_number="XXXX-9104",
                    is_senior_citizen=True,
                )
            )

    db.session.commit()
    invalidate_i18n_cache()
