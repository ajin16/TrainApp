"""
Database-backed Multilingual Internationalization (i18n) Service
Supports English + 11 Indian Languages fetched directly from MySQL (`languages` & `ui_translations`).
"""
import time
from models import db, Language, UiTranslation

_lang_cache = {'time': 0, 'langs': [], 'trans': {}}
CACHE_TTL_SEC = 30


def clear_i18n_cache():
    _lang_cache['time'] = 0
    _lang_cache['langs'] = []
    _lang_cache['trans'] = {}


def _refresh_cache_if_needed():
    now = time.time()
    if now - _lang_cache['time'] < CACHE_TTL_SEC and _lang_cache['langs']:
        return
    try:
        # Exclude synthetic placeholder codes without real UI translations so selector stays usable
        langs = (
            Language.query.filter(
                Language.is_active == True,
                ~Language.code.like('l0%'),
                ~Language.code.like('l1%')
            )
            .order_by(Language.display_order)
            .limit(20)
            .all()
        )
        rows = UiTranslation.query.filter(~UiTranslation.trans_key.like('trans_key_%')).all()
        trans_map = {}
        for r in rows:
            trans_map.setdefault(r.language_code, {})[r.trans_key] = r.trans_value
        _lang_cache['langs'] = langs
        _lang_cache['trans'] = trans_map
        _lang_cache['time'] = now
    except Exception:
        pass


def get_supported_languages():
    """Return list of active Language records from MySQL."""
    _refresh_cache_if_needed()
    return _lang_cache['langs']


def translate(key, lang_code='en', fallback=None):
    """Fetch translated UI string from MySQL cache with graceful English fallback."""
    _refresh_cache_if_needed()
    trans_for_lang = _lang_cache['trans'].get(lang_code, {})
    if key in trans_for_lang:
        return trans_for_lang[key]
    en_trans = _lang_cache['trans'].get('en', {})
    if key in en_trans:
        return en_trans[key]
    return fallback if fallback is not None else key
