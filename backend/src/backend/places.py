"""Israeli places: decides if a job is in Israel, and lets "ירושלים" also find "Jerusalem"."""

import re

# city -> other spellings
CENTER = {
    "tel aviv": ["תל אביב", "tlv"], "ramat gan": ["רמת גן"], "givatayim": ["giv'atayim", "גבעתיים"],
    "bnei brak": ["bney brak", "בני ברק"], "herzliya": ["herzeliya", "herzelia", "הרצליה"],
    "petah tikva": ["petach tikva", "petah tiqwa", "petah tikwa", "פתח תקווה", "פתח תקוה"],
    "ra'anana": ["raanana", "רעננה"], "kfar saba": ["kefar sava", "כפר סבא"],
    "hod hasharon": ["הוד השרון"], "netanya": ["נתניה"], "holon": ["חולון"], "bat yam": ["בת ים"],
    "rishon": ["ראשון לציון"], "rehovot": ["רחובות"], "ness ziona": ["nes ziona", "נס ציונה"], "yavne": ["יבנה"],
    "lod": ["לוד"], "airport city": ["קריית שדה התעופה", "איירפורט סיטי"], "or yehuda": ["אור יהודה"],
    "rosh haayin": ["rosh ha'ayin", "rosh ha‘ayin", "ראש העין"], "modiin": ["modi'in", "מודיעין"],
    "shefayim": ["שפיים"], "yakum": ["יקום"], "caesarea": ["קיסריה"],
}
OTHER = {
    "jerusalem": ["ירושלים"], "haifa": ["חיפה"], "yokneam": ["yoqneam", "yokne'am", "יקנעם"],
    "beer sheva": ["be'er sheva", "beersheba", "באר שבע"], "ashdod": ["אשדוד"], "ashkelon": ["אשקלון"],
    "kiryat gat": ["קריית גת"], "nazareth": ["נצרת"], "tiberias": ["טבריה"], "migdal haemek": ["מגדל העמק"],
    "karmiel": ["כרמיאל"], "tirat carmel": ["טירת כרמל"], "eilat": ["אילת"], "beit shemesh": ["בית שמש"],
}
CITIES = CENTER | OTHER
CENTER_WORDS = {"center", "central israel", "מרכז", "המרכז", "גוש דן"}
ALL_NAMES = ["israel", "ישראל"] + [n for city, others in CITIES.items() for n in [city, *others]]
IN_ISRAEL = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, ALL_NAMES)) + r")(?!\w)", re.IGNORECASE)


def is_israel(location: str) -> bool:
    return bool(IN_ISRAEL.search(location.replace("’", "'").replace("-", " ")))


def spellings(term: str) -> list[str]:
    """All the names to search for when the user asks for one place."""
    wanted = term.strip().lower()
    if wanted in CENTER_WORDS:
        return [n for city, others in CENTER.items() for n in [city, *others]] + ["מרכז"]
    for city, others in CITIES.items():
        if wanted in [city, *others]:
            return [city, *others]
    return [term.strip()]
