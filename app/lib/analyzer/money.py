"""Currency formatting. Indian rupees use lakh / crore and Indian digit grouping
(₹12,34,567); other currencies use K / M / B."""
import math

CURRENCIES = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "AED": "AED ",
    "BRL": "R$ ",
    "OTHER": "",
}
CURRENCY_LABELS = {
    "INR": "₹ Indian rupee", "USD": "$ US dollar", "EUR": "€ Euro", "GBP": "£ British pound",
    "AED": "AED UAE dirham", "BRL": "R$ Brazilian real", "OTHER": "Other / no symbol",
}


def _bad(value) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def group_indian(n: int) -> str:
    """1234567 -> '12,34,567'"""
    sign = "-" if n < 0 else ""
    s = str(abs(int(n)))
    if len(s) <= 3:
        return sign + s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return sign + ",".join(parts) + "," + tail


def money(value, currency: str = "INR", decimals: int = 1) -> str:
    """Compact amount: ₹1.24 Cr, ₹38.6 L, ₹12,450, ₹845 / $1.2M, $845."""
    if _bad(value):
        return "–"
    if value < 0:  # -₹60,224 / -$60.2K rather than ₹-60,224
        return "-" + money(-value, currency, decimals)
    sym = CURRENCIES.get(currency, "")
    a = abs(value)
    if currency == "INR":
        if a >= 1e7:
            places = decimals + 1 if a < 1e8 else decimals if a < 1e9 else 0
            return f"{sym}{value / 1e7:,.{places}f} Cr"
        if a >= 1e5:
            return f"{sym}{value / 1e5:.{decimals}f} L"
        return f"{sym}{group_indian(round(value))}"
    # (show from, divide by, suffix): amounts under 10,000 are short enough to print in full
    units = ((1e9, 1e9, "B"), (1e6, 1e6, "M"), (1e4, 1e3, "K"))
    for i, (start, div, suffix) in enumerate(units):
        if a >= start:
            if i > 0 and round(a / div, decimals) >= 1000:  # 999,960 -> $1.0M, not $1,000.0K
                start, div, suffix = units[i - 1]
            return f"{sym}{value / div:,.{decimals}f}{suffix}"
    return f"{sym}{value:,.0f}"


def money_exact(value, currency: str = "INR") -> str:
    """Whole amount with grouping: ₹12,34,567 / $1,234,567."""
    if _bad(value):
        return "–"
    if value < 0:
        return "-" + money_exact(-value, currency)
    sym = CURRENCIES.get(currency, "")
    if currency == "INR":
        return f"{sym}{group_indian(round(value))}"
    return f"{sym}{value:,.0f}"


def axis_unit(max_abs: float, currency: str = "INR") -> tuple[float, str]:
    """(divisor, label) so chart axes read '₹ lakh' or '$ thousand' instead of long numbers."""
    sym = CURRENCIES.get(currency, "").strip()
    if currency == "INR":
        steps = ((1e7, "₹ crore"), (1e5, "₹ lakh"), (1e3, "₹ thousand"))
    else:
        steps = ((1e9, f"{sym} billion".strip()), (1e6, f"{sym} million".strip()), (1e3, f"{sym} thousand".strip()))
    for div, label in steps:
        if max_abs >= div * 2:
            return div, label
    return 1.0, sym or "amount"
