"""Keep customers' personal details out of the analysis.

- Customer IDs (phone numbers, e-mails, names) become short codes such as C00042.
  The analysis, the screens and every shareable download use the codes only.
- The code -> real contact lookup stays in memory with the prepared data, so a
  seller can still download a campaign list with real contacts for their own use.
- Previews of the raw file mask anything that looks like an e-mail or a phone number, and
  columns whose name says they hold a person's name or address.
"""
import re

import pandas as pd

_EMAIL = re.compile(r"^([^@\s]{1,2})[^@\s]*(@[^@\s]+)$")
_PHONE = re.compile(r"^\+?[\d\s\-()]{10,}$")


def pseudonymise(ids: pd.Series) -> tuple[pd.Series, dict[str, str]]:
    """Replace each distinct customer ID with a code, numbered in order of first appearance.

    Returns the coded series and {code: original}. Sequential codes cannot be reversed
    without the lookup (unlike a plain hash of a phone number, which can be brute-forced).
    """
    uniq = pd.unique(ids.dropna())
    width = max(5, len(str(len(uniq))))
    codes = {orig: f"C{n:0{width}d}" for n, orig in enumerate(uniq, start=1)}
    coded = ids.map(lambda v: None if v is None or v != v else codes.get(v))
    return coded, {code: orig for orig, code in codes.items()}


def contact_kind(contacts: dict[str, str]) -> str:
    """'e-mail', 'phone' or 'customer ID': what the real values mostly are."""
    sample = list(contacts.values())[:500]
    if not sample:
        return "customer ID"
    emails = sum("@" in str(v) for v in sample)
    phones = sum(str(v).isdigit() and len(str(v)) >= 10 for v in sample)
    if emails >= len(sample) / 2:
        return "e-mail"
    if phones >= len(sample) / 2:
        return "phone"
    return "customer ID"


_EMBEDDED = re.compile(r"[^@\s,;:<>()]+@[^@\s,;:<>()]+\.[a-z]{2,}|(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)",
                       re.I)


def mask_value(value):
    """'priya.sharma@gmail.com' -> 'pr•••@gmail.com', '+91 98765 43210' -> '98•••••210'; e-mails and
    Indian mobile numbers inside longer text are masked too."""
    if not isinstance(value, str):
        return value
    v = value.strip()
    m = _EMAIL.match(v)
    if m:
        return f"{m.group(1)}•••{m.group(2)}"
    if _PHONE.match(v):
        digits = re.sub(r"\D", "", v)
        if len(digits) >= 10:
            digits = digits[-10:]
            return f"{digits[:2]}•••••{digits[-3:]}"
    if _EMBEDDED.search(v):
        return _EMBEDDED.sub(lambda mm: mask_value(mm.group(0).strip()), v)
    return value


_PERSONAL_COL = re.compile(r"name|address|street|addr|landmark|phone|mobile|e-?mail|contact", re.I)
_NOT_PERSONAL = re.compile(r"product|item|sku|category|method|company|store|shop|vendor|title|file|campaign|"
                           r"courier|carrier|shipping method|lineitem|discount|coupon", re.I)


def is_personal_column(name) -> bool:
    """'Billing Name', 'Shipping Address1', 'Customer Phone' -> True; 'Lineitem name', 'Product Name' -> False."""
    text = str(name)
    return bool(_PERSONAL_COL.search(text)) and not _NOT_PERSONAL.search(text)


def _mask_text(value):
    if value is None or value != value or str(value).strip() == "":
        return value
    v = str(value).strip()
    return v[:1] + "•••"


def mask_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Copy of `df` for previews: e-mails and phone numbers masked everywhere (also phone numbers stored
    as numbers), and name / address columns cut to their first letter."""
    out = df.copy()
    for col in out.columns:
        s = out[col]
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            whole = s.dropna()
            whole = whole[whole == whole.round()]
            if len(whole) and (is_personal_column(col) or whole.between(6e9, 1e11 - 1).mean() > 0.5):
                out[col] = s.map(lambda v: mask_value(str(int(v))) if v == v and v == round(v) else v)
        elif s.dtype == object or pd.api.types.is_string_dtype(s):
            masked = s.map(mask_value)
            if is_personal_column(col):
                same = masked.astype("string").fillna("") == s.astype("string").fillna("")
                masked = masked.where(~same, s.map(_mask_text))
            out[col] = masked
    return out
