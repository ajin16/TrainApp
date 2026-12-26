import time
from models import Language, UiTranslation

CACHE_TTL = 30.0
_lang_cache: dict = {
    "loaded_at": 0.0,
    "languages": [],
    "translations": {},
}

DEFAULT_EN_STRINGS = {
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
}


def invalidate_i18n_cache() -> None:
    _lang_cache["loaded_at"] = 0.0


def _refresh_cache_if_needed() -> None:
    now = time.monotonic()
    if now - _lang_cache["loaded_at"] < CACHE_TTL and _lang_cache["languages"]:
        return

    try:
        langs = (
            Language.query.filter_by(is_active=True)
            .order_by(Language.display_order.asc())
            .all()
        )
        filtered_langs = [
            {
                "code": l.code,
                "name": l.name,
                "native_name": l.native_name,
            }
            for l in langs
            if not (l.code.startswith("l0") or l.code.startswith("l1"))
        ]

        trans_rows = UiTranslation.query.all()
        trans_map: dict[str, dict[str, str]] = {}
        for row in trans_rows:
            if row.trans_key.startswith("trans_key_") or row.language_code.startswith(
                ("l0", "l1")
            ):
                continue
            trans_map.setdefault(row.language_code, {})[row.trans_key] = row.trans_value

        _lang_cache["languages"] = filtered_langs
        _lang_cache["translations"] = trans_map
        _lang_cache["loaded_at"] = now
    except Exception:
        # Safe fallback before tables exist or during initial bootstrap
        if not _lang_cache["languages"]:
            _lang_cache["languages"] = [
                {"code": "en", "name": "English", "native_name": "English"}
            ]
            _lang_cache["translations"] = {"en": dict(DEFAULT_EN_STRINGS)}


def get_active_languages() -> list[dict]:
    _refresh_cache_if_needed()
    return _lang_cache["languages"]


def get_translations(lang_code: str = "en") -> dict[str, str]:
    _refresh_cache_if_needed()
    en_map = dict(DEFAULT_EN_STRINGS)
    en_map.update(_lang_cache["translations"].get("en", {}))
    if lang_code and lang_code != "en":
        en_map.update(_lang_cache["translations"].get(lang_code, {}))
    return en_map


def translate(key: str, lang_code: str = "en", default: str | None = None) -> str:
    _refresh_cache_if_needed()
    lang_dict = _lang_cache["translations"].get(lang_code or "en", {})
    if key in lang_dict:
        return lang_dict[key]
    en_dict = _lang_cache["translations"].get("en", {})
    if key in en_dict:
        return en_dict[key]
    return default if default is not None else DEFAULT_EN_STRINGS.get(key, key)
