"""Reference data for the Indian market.

- States and union territories with their zone (the Ministry of Home Affairs'
  Zonal Councils, with the North-East as its own zone).
- Spellings, codes and old names that show up in real exports ("MH",
  "MAHARASHTRA", "Orissa", "Pondicherry", "New Delhi", "J&K" ...).
- PIN code prefixes, to fill in a missing state (approximate: a few prefixes
  are shared by two states).
- City tiers: Tier 1 = the eight metro areas (the 7th Pay Commission's "X"
  cities, satellites such as Gurugram, Noida and Thane included); Tier 2 = the
  "Y" city list plus a few large towns; everything else is Tier 3.
- Diwali dates, used to define the festive season.

Everything here is plain data, so it can be edited without touching the logic.
"""
import re
from datetime import date, timedelta

import pandas as pd

# code, name, zone
STATES = [
    ("AN", "Andaman and Nicobar Islands", "East"),
    ("AP", "Andhra Pradesh", "South"),
    ("AR", "Arunachal Pradesh", "North-East"),
    ("AS", "Assam", "North-East"),
    ("BR", "Bihar", "East"),
    ("CH", "Chandigarh", "North"),
    ("CG", "Chhattisgarh", "Central"),
    ("DH", "Dadra and Nagar Haveli and Daman and Diu", "West"),
    ("DL", "Delhi", "North"),
    ("GA", "Goa", "West"),
    ("GJ", "Gujarat", "West"),
    ("HR", "Haryana", "North"),
    ("HP", "Himachal Pradesh", "North"),
    ("JK", "Jammu and Kashmir", "North"),
    ("JH", "Jharkhand", "East"),
    ("KA", "Karnataka", "South"),
    ("KL", "Kerala", "South"),
    ("LA", "Ladakh", "North"),
    ("LD", "Lakshadweep", "South"),
    ("MP", "Madhya Pradesh", "Central"),
    ("MH", "Maharashtra", "West"),
    ("MN", "Manipur", "North-East"),
    ("ML", "Meghalaya", "North-East"),
    ("MZ", "Mizoram", "North-East"),
    ("NL", "Nagaland", "North-East"),
    ("OD", "Odisha", "East"),
    ("PY", "Puducherry", "South"),
    ("PB", "Punjab", "North"),
    ("RJ", "Rajasthan", "North"),
    ("SK", "Sikkim", "North-East"),
    ("TN", "Tamil Nadu", "South"),
    ("TG", "Telangana", "South"),
    ("TR", "Tripura", "North-East"),
    ("UP", "Uttar Pradesh", "Central"),
    ("UK", "Uttarakhand", "Central"),
    ("WB", "West Bengal", "East"),
]
STATE_NAME = {code: name for code, name, _ in STATES}
STATE_ZONE = {name: zone for _, name, zone in STATES}
ZONES = ["North", "Central", "East", "North-East", "West", "South"]

# extra spellings -> state code (keys are lower-case letters only)
_STATE_ALIASES = {
    "or": "OD", "orissa": "OD", "orisa": "OD",
    "ts": "TG", "telengana": "TG", "telangna": "TG",
    "ct": "CG", "chattisgarh": "CG", "chhatisgarh": "CG", "chhattisgad": "CG",
    "ua": "UK", "ut": "UK", "uttaranchal": "UK", "uttrakhand": "UK",
    "dn": "DH", "dd": "DH", "dadraandnagarhaveli": "DH", "damananddiu": "DH", "daman": "DH", "silvassa": "DH",
    "nctofdelhi": "DL", "newdelhi": "DL", "delhincr": "DL", "ncr": "DL",
    "pondicherry": "PY", "pondy": "PY",
    "jandk": "JK", "jammukashmir": "JK", "jammu": "JK", "kashmir": "JK",
    "andamanandnicobar": "AN", "andamannicobar": "AN", "andaman": "AN",
    "rajshthan": "RJ", "rajsthan": "RJ", "rajastan": "RJ",
    "punjabmohalizirakpur": "PB", "mohali": "PB",
    "westbangal": "WB", "bengal": "WB", "wb": "WB",
    "maharastra": "MH", "maharshtra": "MH", "bombay": "MH",
    "karnatka": "KA", "kerela": "KL", "gujrat": "GJ", "hariyana": "HR",
    "arunachal": "AR", "himachal": "HP", "tamilnadu": "TN", "tamilnad": "TN",
    "uttarpradesh": "UP", "madhyapradesh": "MP", "andhra": "AP", "laksadweep": "LD",
}
_NOT_A_STATE = {"apo", "na", "nan", "none", "null", "unknown", "other", "others", "india", "in"}


def _key(text) -> str:
    return re.sub(r"[^a-z]", "", str(text).lower().replace("&", "and"))


_STATE_LOOKUP: dict[str, str] = {}
for _code, _name, _ in STATES:
    _STATE_LOOKUP[_key(_code)] = _code
    _STATE_LOOKUP[_key(_name)] = _code
_STATE_LOOKUP.update(_STATE_ALIASES)


def state_code(value) -> str | None:
    """'MAHARASHTRA', 'mh', 'Maharashtra ' -> 'MH'; unknown -> None."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    key = _key(value)
    if not key or key in _NOT_A_STATE:
        return None
    return _STATE_LOOKUP.get(key)


# ------------------------------------------------------------------ PIN codes
# (first 3 digits from, to, state). Checked in order: exceptions come first.
_PIN_RANGES = [
    (403, 403, "GA"), (737, 737, "SK"), (744, 744, "AN"), (194, 194, "LA"), (160, 160, "CH"),
    (605, 605, "PY"), (246, 246, "UK"), (248, 249, "UK"), (263, 263, "UK"),
    (110, 110, "DL"), (121, 136, "HR"), (140, 159, "PB"), (171, 177, "HP"), (180, 193, "JK"),
    (201, 285, "UP"), (301, 345, "RJ"), (360, 396, "GJ"), (400, 445, "MH"), (450, 488, "MP"),
    (490, 497, "CG"), (500, 509, "TG"), (515, 535, "AP"), (560, 591, "KA"), (600, 643, "TN"),
    (670, 695, "KL"), (700, 743, "WB"), (751, 770, "OD"), (781, 788, "AS"), (790, 792, "AR"),
    (793, 794, "ML"), (795, 795, "MN"), (796, 796, "MZ"), (797, 798, "NL"), (799, 799, "TR"),
    (800, 813, "BR"), (814, 835, "JH"), (841, 855, "BR"),
]


def state_from_pin(pin) -> str | None:
    """Approximate state code from a 6-digit PIN code."""
    digits = re.sub(r"\D", "", str(pin)) if pin is not None else ""
    if len(digits) != 6:
        return None
    prefix = int(digits[:3])
    for lo, hi, code in _PIN_RANGES:
        if lo <= prefix <= hi:
            return code
    return None


def pin_prefixes(code: str) -> list[int]:
    """All 3-digit PIN prefixes that map to a state (used by the sample-data generator)."""
    return [p for p in range(110, 856) if state_from_pin(f"{p}000") == code]


# --------------------------------------------------------------------- cities
_CITY_ALIASES = {
    "bangalore": "Bengaluru", "bengaluru": "Bengaluru", "bombay": "Mumbai", "newdelhi": "Delhi",
    "delhi": "Delhi", "gurgaon": "Gurugram", "calcutta": "Kolkata", "madras": "Chennai",
    "mysore": "Mysuru", "mangalore": "Mangaluru", "trivandrum": "Thiruvananthapuram",
    "cochin": "Kochi", "ernakulam": "Kochi", "vizag": "Visakhapatnam", "baroda": "Vadodara",
    "allahabad": "Prayagraj", "belgaum": "Belagavi", "hubli": "Hubballi", "gulbarga": "Kalaburagi",
    "trichy": "Tiruchirappalli", "tiruchirapalli": "Tiruchirappalli", "pondicherry": "Puducherry",
    "benares": "Varanasi", "banaras": "Varanasi", "poona": "Pune", "calicut": "Kozhikode",
    "simla": "Shimla", "gauhati": "Guwahati", "bhubaneshwar": "Bhubaneswar", "nasik": "Nashik",
    "pimprichinchwad": "Pimpri-Chinchwad", "navimumbai": "Navi Mumbai", "greaternoida": "Greater Noida",
}
TIER1 = {
    "mumbai", "delhi", "bengaluru", "chennai", "kolkata", "hyderabad", "pune", "ahmedabad",
    # satellites inside the same urban agglomerations
    "gurugram", "noida", "greaternoida", "ghaziabad", "faridabad", "thane", "navimumbai", "kalyan",
    "dombivli", "kalyandombivli", "mirabhayandar", "howrah", "pimprichinchwad", "secunderabad",
}
TIER2 = {
    "agra", "ajmer", "akola", "aligarh", "amravati", "amritsar", "anand", "asansol", "aurangabad",
    "chhatrapatisambhajinagar", "bareilly", "belagavi", "bhagalpur", "bhavnagar", "bhilai", "bhiwandi",
    "bhopal", "bhubaneswar", "bikaner", "bilaspur", "bokaro", "chandigarh", "coimbatore", "cuttack",
    "dehradun", "dhanbad", "durg", "durgapur", "erode", "firozabad", "gandhinagar", "gaya", "gorakhpur",
    "kalaburagi", "guntur", "guwahati", "gwalior", "haridwar", "hubballi", "dharwad", "indore",
    "jabalpur", "jaipur", "jalandhar", "jalgaon", "jammu", "jamnagar", "jamshedpur", "jhansi", "jodhpur",
    "kakinada", "kannur", "kanpur", "kochi", "kolhapur", "kollam", "kota", "kozhikode", "kurnool",
    "lucknow", "ludhiana", "madurai", "malappuram", "mangaluru", "mathura", "meerut", "mohali",
    "moradabad", "muzaffarpur", "mysuru", "nagpur", "nanded", "nashik", "nellore", "palakkad",
    "panaji", "panchkula", "patna", "prayagraj", "puducherry", "raipur", "rajahmundry", "rajkot",
    "ranchi", "rourkela", "saharanpur", "salem", "sangli", "shimla", "siliguri", "solapur", "srinagar",
    "surat", "thiruvananthapuram", "thrissur", "tiruchirappalli", "tirunelveli", "tirupati",
    "tiruppur", "udaipur", "ujjain", "vadodara", "varanasi", "vasaivirar", "vellore", "vijayawada",
    "visakhapatnam", "warangal", "ahmednagar",
}


def clean_city(value) -> str | None:
    """'BANGALORE ', 'bengaluru' -> 'Bengaluru'; blank -> None."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = re.sub(r"\s+", " ", str(value)).strip(" .,-")
    key = _key(text)
    if not key or key in _NOT_A_STATE:
        return None
    return _CITY_ALIASES.get(key) or text.title()


def city_tier(city: str | None) -> str | None:
    if not city:
        return None
    key = _key(city)
    if key in TIER1:
        return "Tier 1"
    if key in TIER2:
        return "Tier 2"
    return "Tier 3"


TIERS = ["Tier 1", "Tier 2", "Tier 3"]

# ------------------------------------------------------------ festive season
# Lakshmi Puja day. Edit if your region celebrates on a different day.
DIWALI = {
    2015: date(2015, 11, 11), 2016: date(2016, 10, 30), 2017: date(2017, 10, 19),
    2018: date(2018, 11, 7), 2019: date(2019, 10, 27), 2020: date(2020, 11, 14),
    2021: date(2021, 11, 4), 2022: date(2022, 10, 24), 2023: date(2023, 11, 12),
    2024: date(2024, 10, 31), 2025: date(2025, 10, 20), 2026: date(2026, 11, 8),
    2027: date(2027, 10, 29), 2028: date(2028, 10, 17), 2029: date(2029, 11, 5),
    2030: date(2030, 10, 26),
}
FESTIVE_DAYS_BEFORE = 40  # covers Navratri, Dussehra and the big online sales
FESTIVE_DAYS_AFTER = 2


def festive_window(year: int) -> tuple[date, date] | None:
    d = DIWALI.get(year)
    if d is None:
        return None
    return d - timedelta(days=FESTIVE_DAYS_BEFORE), d + timedelta(days=FESTIVE_DAYS_AFTER)


def next_diwali(after: date) -> date | None:
    upcoming = [d for d in DIWALI.values() if d > after]
    return min(upcoming) if upcoming else None
