"""Read an uploaded file and turn it into one clean, standard table of order lines.

Everything a real export throws at you is handled here: different column names,
DD-MM-YYYY vs MM-DD-YYYY dates, "₹1,299.00" amounts, state codes and spelling
mistakes, a dozen ways to write "UPI" or "Cash on delivery", and statuses such as
"Shipped - Returned to Seller". Every decision is counted in a data-quality table
so the user can see what was changed or removed.
"""
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime

import numpy as np
import pandas as pd

from . import india
from .privacy import pseudonymise

MAX_ROWS = 1_000_000
FAILED_OUTCOMES = ("Cancelled", "Returned", "Lost / damaged")
OUTCOME_ORDER = ["Delivered", "In transit", "Processing", "Cancelled", "Returned", "Lost / damaged", "Other"]


class DataError(ValueError):
    """A problem the user can fix; the message is shown to them as is."""


@dataclass(frozen=True)
class Settings:
    market: str = "India"       # "India" or "Other"
    currency: str = "INR"
    date_format: str = "auto"   # auto | day_first | month_first | year_first
    amount_level: str = "row"   # row: amount belongs to each row | order: order total repeated on every row
    privacy: bool = True        # replace customer IDs (phones, e-mails, names) with codes such as C00042


@dataclass
class Prepared:
    lines: pd.DataFrame                 # one row per order line, standard columns
    settings: Settings
    mapping: dict[str, str]
    quality: pd.DataFrame               # what was read, fixed and removed
    value_maps: dict[str, pd.DataFrame] = field(default_factory=dict)  # raw value -> standard value
    has: dict[str, bool] = field(default_factory=dict)                 # which analyses the data supports
    date_format_used: str = ""
    contacts: dict[str, str] = field(default_factory=dict)             # customer code -> real ID (memory only)

    @property
    def start(self) -> date:
        return self.lines["order_ts"].min().date()

    @property
    def end(self) -> date:
        return self.lines["order_ts"].max().date()


# ------------------------------------------------------------------ reading
def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _sniff_sep(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def is_excel(name: str) -> bool:
    return name.lower().endswith((".xlsx", ".xlsm"))


def list_sheets(data: bytes, name: str) -> list[str]:
    if not is_excel(name):
        return []
    return pd.ExcelFile(io.BytesIO(data), engine="openpyxl").sheet_names


def read_file(data: bytes, name: str, sheet: str | None = None) -> pd.DataFrame:
    """CSV / TSV / TXT / Excel / Parquet bytes -> DataFrame of raw values."""
    lower = name.lower()
    try:
        if is_excel(lower):
            df = pd.read_excel(io.BytesIO(data), sheet_name=sheet or 0, dtype=object, engine="openpyxl")
        elif lower.endswith(".parquet"):
            df = pd.read_parquet(io.BytesIO(data))
        elif lower.endswith((".csv", ".tsv", ".txt")):
            text = _decode(data)
            sep = "\t" if lower.endswith(".tsv") else _sniff_sep(text[:65536])
            df = pd.read_csv(io.StringIO(text), sep=sep, dtype=str, skipinitialspace=True,
                             on_bad_lines="skip", low_memory=False)
        else:
            raise DataError("Unsupported file type. Upload a .csv, .tsv, .txt, .xlsx or .parquet file.")
    except DataError:
        raise
    except Exception as exc:  # malformed file: tell the user what the parser said
        raise DataError(f"Could not read the file: {exc}") from exc
    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(how="all")
    df = df.loc[:, ~(df.columns.str.startswith("Unnamed:") & df.isna().all())]
    if df.empty or len(df.columns) < 2:
        raise DataError("The file has no data rows, or only one column. Check the separator and the sheet.")
    if len(df) > MAX_ROWS:
        raise DataError(f"The file has {len(df):,} rows; the limit is {MAX_ROWS:,}. Upload a shorter period.")
    return df.reset_index(drop=True)


# ------------------------------------------------------------------ parsing
_NULLS = {"", "nan", "none", "null", "na", "n/a", "#n/a", "-", "--", "nil", "undefined"}


def _as_float(s: pd.Series) -> pd.Series:
    num = pd.to_numeric(s, errors="coerce")
    if isinstance(num.dtype, pd.api.extensions.ExtensionDtype):  # nullable Float64 / Int64
        num = num.to_numpy(dtype="float64", na_value=np.nan)
    return pd.Series(num, index=s.index, dtype="float64")


def clean_text(s: pd.Series) -> pd.Series:
    """Trimmed text with blanks / 'NaN' / 'null' turned into missing values (object dtype, None)."""
    t = s.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    t = t.mask(t.str.lower().isin(_NULLS))
    return t.astype(object).where(t.notna(), None)


def tidy_label(s: pd.Series) -> pd.Series:
    """'WEBSITE', 'website' -> 'Website'; mixed-case labels are kept as written."""
    t = clean_text(s)
    return t.map(lambda v: v if v is None or (v != v.lower() and v != v.upper()) else v.title())


_CURRENCY_RE = r"(?i)(inr|rs\.?|usd|eur|gbp|aed|brl|r\$|₹|\$|€|£)"


def parse_number(s: pd.Series) -> pd.Series:
    """'₹1,23,456.50', 'Rs. 499', '(250)' -> 123456.5, 499, -250"""
    if pd.api.types.is_numeric_dtype(s):
        return _as_float(s)
    text = s.astype("string").str.strip()
    negative = text.str.match(r"^\(.*\)$", na=False)
    text = text.str.replace(_CURRENCY_RE, "", regex=True).str.replace(r"[\s()]", "", regex=True)
    # European style ('1.234,56', '12,50'): a comma followed by only 1-2 digits is never a
    # thousands separator (Indian and US groups are 2-3 digits before a 3-digit end group).
    if text.str.contains(r",\d{1,2}$", na=False).any() and not text.str.contains(r"\.\d{1,2}$", na=False).any():
        text = text.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    else:
        text = text.str.replace(",", "", regex=False)
    out = _as_float(text)
    return out.where(~negative.to_numpy(), -out)


_DATE_FORMATS = {
    "year_first": ["ISO8601", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d", "%Y%m%d"],
    "day_first": ["%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
                  "%d/%m/%Y", "%d.%m.%Y", "%d.%m.%Y %H:%M", "%d-%m-%y", "%d/%m/%y", "%d/%m/%y %H:%M",
                  "%d-%m-%y %H:%M", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y %H:%M",
                  "%d/%m/%Y %I:%M %p", "%d-%m-%Y %I:%M %p", "%d/%m/%Y %I:%M:%S %p"],
    "month_first": ["%m-%d-%Y %H:%M:%S", "%m-%d-%Y %H:%M", "%m-%d-%Y", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
                    "%m/%d/%Y", "%m-%d-%y", "%m/%d/%y", "%m/%d/%y %H:%M", "%b %d, %Y", "%B %d, %Y",
                    "%b %d %Y", "%m/%d/%Y %I:%M %p", "%m/%d/%Y %I:%M:%S %p"],
}
_FORMAT_NAMES = {"year_first": "year first (YYYY-MM-DD)", "day_first": "day first (DD-MM-YYYY)",
                 "month_first": "month first (MM-DD-YYYY)"}


def _naive(s: pd.Series, tz: str | None = None) -> pd.Series:
    """Timezone-free timestamps in local wall-clock time. Times with an offset are converted to `tz`
    when given (India: IST, so UTC exports keep the right hour of day), otherwise kept as written."""
    s = pd.to_datetime(s, errors="coerce")
    if getattr(s.dt, "tz", None) is not None:
        s = (s.dt.tz_convert(tz) if tz else s).dt.tz_localize(None)
    return s.astype("datetime64[us]")


def _to_datetime(values, **kwargs) -> pd.Series:
    """pd.to_datetime that also copes with a mix of time zones (converted to UTC)."""
    try:
        return pd.to_datetime(values, errors="coerce", **kwargs)
    except ValueError:
        return pd.to_datetime(values, errors="coerce", utc=True, **kwargs)


def parse_dates(s: pd.Series, preference: str = "auto", tz: str | None = None) -> tuple[pd.Series, str]:
    """Parse a date column, detecting the format from the values.

    When a sample fits both day-first and month-first equally well (every day <= 12),
    day-first wins: that is how dates are written in India. `preference` forces a format.
    """
    if pd.api.types.is_datetime64_any_dtype(s):
        return _naive(s, tz), "dates stored as dates"
    nonnull = s.dropna()
    if nonnull.empty:
        return pd.Series(pd.NaT, index=s.index, dtype="datetime64[us]"), "empty"
    if s.dtype == object and nonnull.map(lambda v: isinstance(v, (datetime, date))).mean() > 0.5:
        return _naive(s.map(lambda v: v if isinstance(v, (datetime, date)) else pd.NaT)), "Excel dates"
    numbers = pd.to_numeric(nonnull, errors="coerce")
    if numbers.notna().mean() > 0.9 and numbers.between(20000, 80000).mean() > 0.9:
        days = pd.to_numeric(s, errors="coerce")
        return _naive(pd.to_datetime(days, unit="D", origin="1899-12-30")), "Excel serial numbers"

    text = s.astype("string").str.strip()
    uniq = text.dropna().drop_duplicates()
    sample = uniq.sample(min(len(uniq), 3000), random_state=0) if len(uniq) > 3000 else uniq
    groups = [preference] if preference in _DATE_FORMATS else ["year_first", "day_first", "month_first"]
    best_rate, best_fmt, best_group = 0.0, None, None
    for group in groups:
        for fmt in _DATE_FORMATS[group]:
            rate = _to_datetime(sample, format=fmt).notna().mean()
            if rate > best_rate + 1e-9:  # strictly better: earlier groups (day first) win ties
                best_rate, best_fmt, best_group = rate, fmt, group
    dayfirst = best_group != "month_first" and preference != "month_first"
    if best_fmt is not None and best_rate >= 0.6:
        parsed = _naive(_to_datetime(text, format=best_fmt), tz)
        label = _FORMAT_NAMES[best_group]
    else:
        parsed = pd.Series(pd.NaT, index=s.index, dtype="datetime64[us]")
        label = "mixed formats"
    rest = parsed.isna() & text.notna()
    if rest.any():  # rows written in another format
        parsed = parsed.copy()
        parsed[rest] = _naive(_to_datetime(text[rest], format="mixed", dayfirst=dayfirst), tz)
    return _naive(parsed), label


# ------------------------------------------------------ value normalisation
_PAYMENT_RULES = [
    ("COD", r"\bcod\b|cash on delivery|\bcash\b|pay on delivery|\bpod\b|postpaid"),
    # gateways that take several methods ("Razorpay Secure (UPI, Cards, Wallets)") are prepaid, not UPI
    ("Prepaid (other)", r"razorpay|\bpayu\b|cashfree|ccavenue|stripe|paypal|gokwik|shopflo|juspay|instamojo"),
    ("UPI", r"upi|gpay|google ?pay|phone ?pe|\bbhim\b"),
    ("EMI / Pay later", r"\bemi\b|bnpl|pay ?later|\bsimpl\b|lazy ?pay|zest"),
    ("Credit card", r"credit"),
    ("Debit card", r"debit"),
    ("Card", r"card|visa|master|rupay|amex"),
    ("Net banking", r"net ?bank|internet bank|\bnb\b"),
    ("Wallet", r"wallet|paytm|amazon ?pay|mobikwik|freecharge|airtel"),
    ("Voucher / gift card", r"voucher|gift|coupon"),
    ("Boleto", r"boleto"),
    ("Prepaid (other)", r"prepaid|online|razorpay|payu|ccavenue|stripe|paypal|cashfree"),
]
_STATUS_RULES = [
    ("Returned", r"\brto\b|return|reject|refund|undeliver|not delivered|\brts\b|failed deliver|deliver\w* failed"),
    ("Cancelled", r"cancel|unavailable|\bvoid|declined|payment failed|\bfailed\b"),
    ("Lost / damaged", r"\blost\b|damage"),
    ("In transit", r"out for delivery"),
    # before "Delivered": "unfulfilled" contains "fulfil", "ready to ship" contains "ship"
    ("Processing", r"unfulfil|not fulfil|partially fulfil|unshipped|not shipped|ready to ship|to be shipped"),
    ("Delivered", r"deliver|complete|fulfil|success|\bclosed\b"),
    ("In transit", r"transit|ship|dispatch|picked|manifest"),
    ("Processing", r"pending|process|placed|confirm|created|approved|invoiced|\bnew\b|pack|ready|hold|await|authori"),
]


def _apply_rules(value: str, rules) -> str | None:
    text = re.sub(r"[_\-/]+", " ", value.lower())
    for label, pattern in rules:
        if re.search(pattern, text):
            return label
    return None


def normalise_payment(value) -> str | None:
    if value is None:
        return None
    return _apply_rules(value, _PAYMENT_RULES) or str(value).replace("_", " ").strip().capitalize()


def normalise_status(value) -> str | None:
    if value is None:
        return None
    return _apply_rules(value, _STATUS_RULES) or "Other"


def normalise_customer(value) -> str | None:
    """Unify phone numbers ('+91 98765-43210' == '9876543210') and e-mail case."""
    if value is None:
        return None
    v = str(value).strip()
    if "@" in v:
        return v.lower()
    digits = re.sub(r"[\s\-+()]", "", v)
    if digits.isdigit() and len(digits) >= 10:
        return digits[-10:]
    if re.fullmatch(r"\d+\.0", v):  # IDs read as numbers by Excel: 12345.0
        return v[:-2]
    return v


def _map_unique(s: pd.Series, func) -> pd.Series:
    uniq = pd.unique(s.dropna())
    lookup = {v: func(v) for v in uniq}
    return s.map(lambda v: None if v is None else lookup.get(v))


def _value_map(raw: pd.Series, normalised: pd.Series, name: str) -> pd.DataFrame:
    df = pd.DataFrame({"value in file": raw, name: normalised}).dropna(subset=["value in file"])
    return (df.groupby(["value in file", name], dropna=False).size().rename("rows").reset_index()
            .sort_values("rows", ascending=False, ignore_index=True))


# ------------------------------------------------------------------ prepare
ORDER_LEVEL_FIELDS = ("order_date", "customer_id", "state", "city", "pincode", "payment", "status", "channel",
                      "promised_date", "delivered_date", "rating")


def fill_within_orders(raw: pd.DataFrame, mapping: dict[str, str]) -> tuple[pd.DataFrame, int]:
    """Some exports (Shopify, many plugins) write the order's details (date, customer, address,
    payment, status) only on its first row. Copy them onto the order's other rows; never overwrite."""
    if "order_id" not in mapping:
        return raw, 0
    ids = clean_text(raw[mapping["order_id"]])
    has_id = ids.notna()
    if not ids[has_id].duplicated().any():
        return raw, 0
    cols = list(dict.fromkeys(mapping[f] for f in ORDER_LEVEL_FIELDS if f in mapping and mapping[f] != mapping["order_id"]))
    raw = raw.copy()
    filled = pd.Series(False, index=raw.index)
    for c in cols:
        vals = raw[c]
        blank = vals.isna() | vals.astype("string").str.strip().str.lower().isin(_NULLS).fillna(True)
        need = blank & has_id
        if not need.any():
            continue
        first = vals.where(~blank)[has_id].groupby(ids[has_id]).transform("first").reindex(raw.index)
        fill = need & first.notna()
        if fill.any():
            raw.loc[fill, c] = first[fill]
            filled |= fill
    return raw, int(filled.sum())


def _row_ids(raw: pd.DataFrame) -> pd.Series:
    return pd.Series([f"row-{i}" for i in raw.index], index=raw.index, dtype=object)


def prepare(raw: pd.DataFrame, mapping: dict[str, str], settings: Settings = Settings(),
            today: date | None = None) -> Prepared:
    """Raw upload + column mapping -> standard order-line table + data-quality report."""
    mapping = {k: v for k, v in mapping.items() if v and v in raw.columns}
    if "order_date" not in mapping:
        raise DataError("Choose the column that holds the order date.")
    if "amount" not in mapping and "unit_price" not in mapping:
        raise DataError("Choose the column with the amount paid (or a unit price column).")
    today = today or date.today()
    n_read = len(raw)
    quality: list[dict] = [{"check": "Rows in the file", "rows": n_read, "note": ""}]
    raw, n_filled = fill_within_orders(raw, mapping)
    if n_filled:
        quality.append({"check": "Order details copied from the order's first row", "rows": n_filled,
                        "note": "Date, customer, address, payment or status was only on the first row of each order"})
    out = pd.DataFrame(index=raw.index)
    tz = "Asia/Kolkata" if settings.market == "India" else None

    # dates
    out["order_ts"], fmt_used = parse_dates(raw[mapping["order_date"]], settings.date_format, tz)

    # money
    qty = parse_number(raw[mapping["quantity"]]) if "quantity" in mapping else pd.Series(1.0, index=raw.index)
    qty = qty.fillna(1.0)
    discount = parse_number(raw[mapping["discount"]]).abs() if "discount" in mapping else None
    if "amount" in mapping:
        amount = parse_number(raw[mapping["amount"]])
    else:
        amount = parse_number(raw[mapping["unit_price"]]) * qty - (discount.fillna(0) if discount is not None else 0)
    out["quantity"] = qty
    out["discount"] = discount.fillna(0.0) if discount is not None else 0.0

    # orders
    if "order_id" in mapping:
        ids = clean_text(raw[mapping["order_id"]]).map(lambda v: v[:-2] if v and re.fullmatch(r"\d+\.0", v) else v)
        out["order_id"] = ids.where(ids.notna(), _row_ids(raw))
    else:
        out["order_id"] = _row_ids(raw)
    if settings.amount_level == "order" and "order_id" in mapping:
        amount = amount.where(~out["order_id"].duplicated(), 0.0)
    out["amount"] = amount

    # remove rows that cannot be analysed
    keep = pd.Series(True, index=raw.index)

    def drop(mask: pd.Series, check: str, note: str = "") -> None:
        nonlocal keep
        mask = mask & keep
        if mask.any():
            quality.append({"check": check, "rows": int(mask.sum()), "note": note})
        keep &= ~mask

    bad_date = out["order_ts"].isna()
    examples = ", ".join(f"'{v}'" for v in raw.loc[bad_date, mapping["order_date"]].dropna().astype(str).unique()[:3])
    drop(bad_date, "Removed: order date missing or unreadable", f"e.g. {examples}" if examples else "")
    drop((out["order_ts"] < pd.Timestamp(1990, 1, 1)) | (out["order_ts"] > pd.Timestamp(today) + pd.Timedelta(days=366)),
         "Removed: order date before 1990 or more than a year ahead")
    drop(out["amount"].isna(), "Removed: amount missing or not a number")
    drop(out["amount"] < 0, "Removed: negative amount", "Refund or return rows; returns are measured from the status column")
    drop(raw[list(dict.fromkeys(mapping.values()))].duplicated(), "Removed: exact duplicate rows", "Same values in every matched column")
    if not keep.any():
        reasons = "; ".join(f"{q['check'].removeprefix('Removed: ')} ({q['rows']:,} rows)" for q in quality[1:])
        raise DataError("No rows left after cleaning. " + (f"Removed: {reasons}. " if reasons else "")
                        + "Check that the date and amount columns are the right ones.")
    raw, out = raw[keep], out[keep].copy()

    # optional fields
    value_maps: dict[str, pd.DataFrame] = {}
    india_market = settings.market == "India"

    out["customer_id"] = _map_unique(clean_text(raw[mapping["customer_id"]]), normalise_customer) \
        if "customer_id" in mapping else None
    contacts: dict[str, str] = {}
    if "customer_id" in mapping and settings.privacy:
        # codes numbered by first order date, so they do not depend on how the file is sorted
        by_date = out["customer_id"].loc[out["order_ts"].sort_values(kind="stable").index]
        coded, contacts = pseudonymise(by_date)
        out["customer_id"] = coded.reindex(out.index)
    out["category"] = tidy_label(raw[mapping["category"]]).fillna("(not set)") if "category" in mapping else None
    out["product"] = clean_text(raw[mapping["product"]]).fillna("(not set)") if "product" in mapping else None
    out["channel"] = tidy_label(raw[mapping["channel"]]) if "channel" in mapping else None

    # geography
    pins = clean_text(raw[mapping["pincode"]]).map(
        lambda v: None if v is None else re.sub(r"\D", "", v.split(".")[0]) or None) if "pincode" in mapping \
        else pd.Series(None, index=raw.index, dtype=object)
    out["pincode"] = pins
    if india_market:
        raw_state = clean_text(raw[mapping["state"]]) if "state" in mapping else pd.Series(None, index=raw.index, dtype=object)
        codes = _map_unique(raw_state, india.state_code)
        from_pin = codes.isna() & pins.notna()
        codes = codes.where(~from_pin, _map_unique(pins.where(from_pin), india.state_from_pin))
        out["state"] = codes.map(lambda c: india.STATE_NAME.get(c) if c else None)
        out["region"] = out["state"].map(lambda n: india.STATE_ZONE.get(n) if n else None)
        filled = int((from_pin & codes.notna()).sum())
        if filled:
            quality.append({"check": "State filled in from the PIN code", "rows": filled, "note": "Approximate for a few border PIN codes"})
        unknown = raw_state.notna() & codes.isna()
        if unknown.any():
            top = raw_state[unknown].value_counts().head(4)
            quality.append({"check": "State not recognised (left blank)", "rows": int(unknown.sum()),
                            "note": ", ".join(f"'{k}'" for k in top.index)})
        if "state" in mapping:
            value_maps["state"] = _value_map(raw_state, out["state"], "state")
        if "city" in mapping:
            cities = _map_unique(clean_text(raw[mapping["city"]]), india.clean_city)
            out["city"] = cities
            out["city_tier"] = _map_unique(cities, india.city_tier)
        else:
            out["city"], out["city_tier"] = None, None
    else:
        out["state"] = tidy_label(raw[mapping["state"]]) if "state" in mapping else None
        out["region"] = None
        out["city"] = tidy_label(raw[mapping["city"]]) if "city" in mapping else None
        out["city_tier"] = None

    # payment and status
    if "payment" in mapping:
        raw_pay = clean_text(raw[mapping["payment"]])
        out["payment"] = _map_unique(raw_pay, normalise_payment)
        value_maps["payment"] = _value_map(raw_pay, out["payment"], "payment method")
    else:
        out["payment"] = None
    if "status" in mapping:
        raw_status = clean_text(raw[mapping["status"]])
        out["outcome"] = _map_unique(raw_status, normalise_status).fillna("Other")
        value_maps["status"] = _value_map(raw_status, out["outcome"], "outcome")
    else:
        out["outcome"] = "Delivered"  # no status column: every order counts
    out["failed"] = out["outcome"].isin(FAILED_OUTCOMES)

    # delivery and ratings
    for key, target in (("promised_date", "promised_ts"), ("delivered_date", "delivered_ts")):
        if key in mapping:
            out[target], _ = parse_dates(raw[mapping[key]], settings.date_format, tz)
        else:
            out[target] = pd.Series(pd.NaT, index=out.index, dtype="datetime64[us]")
    bad_delivery = out["delivered_ts"].notna() & (out["delivered_ts"] < out["order_ts"].dt.normalize())
    if bad_delivery.any():
        quality.append({"check": "Delivery date before order date (ignored)", "rows": int(bad_delivery.sum()), "note": ""})
        out.loc[bad_delivery, "delivered_ts"] = pd.NaT
    if "rating" in mapping:
        r = raw[mapping["rating"]]
        rating = _as_float(r) if pd.api.types.is_numeric_dtype(r) else _as_float(
            r.astype("string").str.extract(r"(\d+(?:\.\d+)?)", expand=False))
        outside = rating.notna() & ~rating.between(1, 5)
        if outside.any():
            quality.append({"check": "Rating outside 1–5 (ignored)", "rows": int(outside.sum()), "note": ""})
        out["rating"] = rating.where(~outside)
    else:
        out["rating"] = np.nan

    lines = out.reset_index(drop=True)
    n_orders = lines["order_id"].nunique()
    quality.append({"check": "Rows analysed", "rows": len(lines), "note": f"{n_orders:,} orders"})
    quality.append({"check": "Order date format", "rows": None, "note": fmt_used})

    def coverage(name: str) -> float:
        return float(lines[name].notna().mean()) if name in lines and len(lines) else 0.0

    for name, label in (("customer_id", "Customer ID"), ("state", "State"), ("city", "City"), ("payment", "Payment method")):
        if name in mapping or lines[name].notna().any():
            quality.append({"check": f"{label} filled in", "rows": int(lines[name].notna().sum()),
                            "note": f"{coverage(name):.0%} of rows"})

    has_time = bool(((lines["order_ts"].dt.hour + lines["order_ts"].dt.minute) > 0).mean() > 0.2)
    delivered = lines["delivered_ts"].notna()
    has = {
        "customer": coverage("customer_id") >= 0.5,
        "category": "category" in mapping,
        "product": "product" in mapping,
        "state": coverage("state") >= 0.3,
        "region": india_market and coverage("state") >= 0.3,
        "city": coverage("city") >= 0.3,
        "tier": india_market and coverage("city") >= 0.3,
        "payment": coverage("payment") >= 0.3,
        "status": "status" in mapping,
        "channel": coverage("channel") >= 0.3,
        "delivery": int(delivered.sum()) >= 30,
        "promise": int((delivered & lines["promised_ts"].notna()).sum()) >= 30,
        "rating": int(lines["rating"].notna().sum()) >= 30,
        "discount": "discount" in mapping,
        "time": has_time,
        "india": india_market,
    }
    if contacts:
        quality.append({"check": "Customer IDs replaced by codes", "rows": len(contacts),
                        "note": "Phone numbers, e-mails and names are not shown or shared; see 'Your data'"})
    return Prepared(lines=lines, settings=settings, mapping=mapping, quality=pd.DataFrame(quality),
                    value_maps=value_maps, has=has, date_format_used=fmt_used, contacts=contacts)


def filter_lines(lines: pd.DataFrame, start: date | None = None, end: date | None = None,
                 states: list[str] | None = None, categories: list[str] | None = None) -> pd.DataFrame:
    """Keep lines inside [start, end] (inclusive), and in the chosen states / categories."""
    mask = pd.Series(True, index=lines.index)
    if start is not None:
        mask &= lines["order_ts"] >= pd.Timestamp(start)
    if end is not None:
        mask &= lines["order_ts"] < pd.Timestamp(end) + pd.Timedelta(days=1)
    if states:
        mask &= lines["state"].isin(states)
    if categories:
        mask &= lines["category"].isin(categories)
    return lines[mask]
