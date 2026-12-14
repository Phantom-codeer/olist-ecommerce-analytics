"""Turn analysis results into ranked, plain-English recommendations.

Each rule checks one business question, only fires when there is enough data
to say something (minimum order counts), states the evidence with numbers,
and says what to do. Money estimates are rough, conservative and labelled as
such: they exist to rank the actions, not to promise results.
"""
import math
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from . import india
from .metrics import Results, items_for_share
from .money import money
from .prepare import Prepared

PRIORITIES = {"High": 0, "Medium": 1, "Low": 2}
KINDS = ["action", "strength", "data"]


@dataclass
class Insight:
    key: str
    area: str
    priority: str          # High | Medium | Low
    title: str
    finding: str
    action: str
    impact: float | None = None    # rough money per year, used for ranking
    impact_note: str = ""
    kind: str = "action"           # action | strength | data


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def _pct(x, d: int = 1) -> str:
    return f"{x * 100:.{d}f}%" if _ok(x) else "–"


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class _Ctx:
    def __init__(self, r: Results, prep: Prepared, profit=None):
        self.r, self.prep, self.profit = r, prep, profit
        self.cur = r.currency
        self.india = r.has.get("india", False)
        days = (r.end - r.start).days + 1
        self.per_year = 365 / max(days, 30)
        self.aov = r.kpis.get("aov") or 0.0

    def m(self, v) -> str:
        return money(v, self.cur)

    def yearly(self, v) -> str:
        return f"≈ {self.m(v)} a year" if _ok(v) else ""


# ------------------------------------------------------------------ rules
def _cod_rto(c: _Ctx):
    t = c.r.cod_vs_prepaid
    if t is None or not c.r.has.get("status"):
        return None
    t = t.set_index("name")
    if not {"COD", "Prepaid"} <= set(t.index) or t.loc["COD", "orders"] < 50 or t.loc["Prepaid", "orders"] < 50:
        return None
    cod, pre = t.loc["COD"], t.loc["Prepaid"]
    gap = cod.failed_rate - pre.failed_rate
    if gap < 0.05 or cod.failed_rate < 1.5 * pre.failed_rate:
        return None
    saved_orders = 0.25 * cod.orders * gap * c.per_year
    impact = saved_orders * c.aov
    nudge = ("a small prepaid discount or UPI cashback (₹25–50), confirm COD orders on WhatsApp or by an IVR call "
             "before dispatch, and add a COD fee or switch off COD for PIN codes and customers with repeated RTOs"
             if c.india else
             "a small prepaid discount, confirm cash-on-delivery orders by message before dispatch, and stop "
             "offering it to addresses with repeated refusals")
    return Insight(
        "cod_rto", "Payments & returns", "High" if cod.order_share >= 0.2 and gap >= 0.1 else "Medium",
        f"Cash-on-delivery orders fail {cod.failed_rate / max(pre.failed_rate, 1e-9):.1f}× as often as prepaid ones",
        f"{_pct(cod.failed_rate)} of COD orders were cancelled or returned to origin (RTO), against "
        f"{_pct(pre.failed_rate)} of prepaid orders. COD is {_pct(cod.order_share, 0)} of all orders. Every failed "
        f"COD order costs shipping both ways and locks up stock.",
        f"Move customers to paying upfront: {nudge}.",
        impact, f"If a quarter of COD orders moved to prepaid and failed at the prepaid rate: about "
                f"{saved_orders:,.0f} more delivered orders, {c.yearly(impact)}.")


def _failure_hotspots(c: _Ctx):
    s, k = c.r.states, c.r.kpis
    if s is None or not c.r.has.get("status") or not _ok(k.get("failed_rate")):
        return None
    overall = k["failed_rate"]
    min_orders = max(50, 0.01 * k["orders"])
    hot = s[(s["orders"] >= min_orders) & (s["failed_rate"] >= 1.4 * overall) & (s["failed_rate"] >= overall + 0.05)].copy()
    if hot.empty:
        return None
    hot["excess"] = hot["orders"] * (hot["failed_rate"] - overall)
    hot = hot.sort_values("excess", ascending=False).head(3)
    excess = hot["excess"].sum() * c.per_year
    parts = [f"{row['name']} {_pct(row['failed_rate'])} ({int(row['orders']):,} orders)" for _, row in hot.iterrows()]
    total_failed = k["orders"] * overall
    return Insight(
        "state_failures", "Payments & returns", "High" if hot["excess"].sum() >= 0.08 * total_failed else "Medium",
        f"Failed orders cluster in {_join(list(hot['name']))}",
        f"Cancelled + returned orders: {'; '.join(parts)}, against {_pct(overall)} overall.",
        "Review courier performance and serviceability for these states, ask for prepaid (or confirm by phone) on "
        "high-risk PIN codes, and check whether delivery promises there are realistic.",
        excess * c.aov, f"Bringing them to the average would save about {excess:,.0f} orders, {c.yearly(excess * c.aov)}.")


def _category_returns(c: _Ctx):
    cats, k = c.r.categories, c.r.kpis
    if cats is None or not c.r.has.get("status") or not _ok(k.get("return_rate")) or k["return_rate"] <= 0:
        return None
    overall = k["return_rate"]
    bad = cats[(cats["orders"] >= 100) & (cats["return_rate"] >= 1.2 * overall) & (cats["return_rate"] >= overall + 0.02)]
    if bad.empty:
        return None
    bad = bad.sort_values("net_revenue", ascending=False).head(3)
    parts = [f"{row['name']} {_pct(row['return_rate'])}" for _, row in bad.iterrows()]
    excess = sum(row["orders"] * (row["return_rate"] - overall) * row["net_revenue"] / max(row["orders"], 1)
                 for _, row in bad.iterrows()) * c.per_year
    return Insight(
        "category_returns", "Products", "Medium",
        f"{_join(list(bad['name']))} {'is' if len(bad) == 1 else 'are'} returned more than the rest",
        f"Return rate: {', '.join(parts)}, against {_pct(overall)} across the store.",
        "Fix the reasons customers send these back: size charts and fit notes for apparel and footwear, real "
        "photos and videos, honest descriptions, and a quality check on the products with the most returns.",
        excess, f"Bringing them to the store average would keep {c.yearly(excess)} of sales.")


def _delivery_rating(c: _Ctx):
    d = c.r.delivery_summary
    if not d or not _ok(d.get("rating_late")) or not _ok(d.get("rating_on_time")) or (d.get("late_orders") or 0) < 30:
        return None
    gap = d["rating_on_time"] - d["rating_late"]
    if gap < 0.4:
        return None
    finding = (f"{_pct(d['late_rate'])} of deliveries arrived after the promised date. They average "
               f"{d['rating_late']:.2f}★ against {d['rating_on_time']:.2f}★ on time, and account for "
               f"{_pct(d['late_share_of_bad_ratings'], 0)} of all 1–2★ ratings.")
    impact, note = None, ""
    lf = c.r.late_first_order
    if lf is not None:
        late = lf[lf["first_order_late"]].iloc[0]
        on = lf[~lf["first_order_late"]].iloc[0]
        if on.repeat_rate > late.repeat_rate:
            finding += (f" Customers whose first order came late ordered again {_pct(late.repeat_rate, 0)} of the "
                        f"time, against {_pct(on.repeat_rate, 0)} when it came on time.")
            lost = late.customers * (on.repeat_rate - late.repeat_rate) * c.per_year
            impact, note = lost * c.aov, f"About {lost:,.0f} customers a year who did not come back: {c.yearly(lost * c.aov)}."
    high = d["late_rate"] >= 0.08 or (d.get("late_share_of_bad_ratings") or 0) >= 0.25
    return Insight(
        "late_delivery", "Delivery", "High" if high else "Medium",
        f"Late deliveries pull ratings down from {d['rating_on_time']:.1f}★ to {d['rating_late']:.1f}★",
        finding,
        "Keep the promise rather than chase speed: set promised dates per region and courier, track couriers "
        "against them, and message the customer (with a small goodwill coupon) before a parcel turns late.",
        impact, note)


def _slow_regions(c: _Ctx):
    table = c.r.regions if c.r.regions is not None else c.r.states
    d = c.r.delivery_summary
    if table is None or not d or not _ok(d.get("median_days")):
        return None
    slow = table[(table["orders"] >= 50) & (table["median_delivery_days"] >= 1.5 * d["median_days"])
                 & (table["late_rate"] >= 1.5 * (d.get("late_rate") or 0))]
    if slow.empty:
        return None
    slow = slow.sort_values("median_delivery_days", ascending=False).head(3)
    parts = [f"{row['name']} {row['median_delivery_days']:.0f} days, {_pct(row['late_rate'], 0)} late"
             for _, row in slow.iterrows()]
    return Insight(
        "slow_regions", "Delivery", "Medium",
        f"Deliveries to {_join(list(slow['name']))} are slow and often late",
        f"Median delivery time: {'; '.join(parts)}. Overall: {d['median_days']:.0f} days, {_pct(d['late_rate'], 0)} late.",
        "Use a courier with a strong local network or a regional warehouse for these areas, and show realistic "
        "delivery dates at checkout for them.")


def _retention(c: _Ctx):
    rep = c.r.repeat
    if not rep or (rep.get("customers") or 0) < 100:
        return None
    use_mature = (rep.get("mature_customers") or 0) >= 200
    rate = rep["repeat_rate_mature"] if use_mature else rep["repeat_rate"]
    basis = "customers who first bought at least 90 days ago" if use_mature else "customers"
    days2 = rep.get("median_days_to_second")
    timing = f" Repeat customers usually come back after about {days2:.0f} days." if _ok(days2) else ""
    per_point = rep["customers"] * 0.01 * c.per_year * c.aov
    action = (f"Automate a second-order journey: a thank-you and review request on delivery, a personal offer around "
              f"day {max(15, int(days2 * 0.8)) if _ok(days2) else 30}, and refill reminders for consumables. "
              f"Start with the high-value newcomers and at-risk big spenders (Customers tab: download the lists).")
    if rate < 0.20:
        return Insight("retention", "Customers", "High", f"Only {_pct(rate, 0)} of customers order again",
                       f"{_pct(rate)} of {basis} placed a second order.{timing} Growth depends on buying new customers.",
                       action, per_point, f"Each extra 1% of customers who come back: {c.yearly(per_point)}.")
    if rate < 0.35:
        return Insight("retention", "Customers", "Medium", f"{_pct(rate, 0)} of customers order again: room to grow",
                       f"{_pct(rate)} of {basis} placed a second order; repeat customers bring "
                       f"{_pct(rep.get('repeat_revenue_share'), 0)} of revenue.{timing}",
                       action, per_point, f"Each extra 1% of customers who come back: {c.yearly(per_point)}.")
    return Insight("retention", "Customers", "Low", f"Strong loyalty: {_pct(rate, 0)} of customers order again",
                   f"{_pct(rate)} of {basis} placed a second order; repeat customers bring "
                   f"{_pct(rep.get('repeat_revenue_share'), 0)} of revenue.{timing}",
                   "Protect it: reward Champions with early access and referral codes, and watch the share of "
                   "repeat revenue every month.", kind="strength")


def _segments(c: _Ctx):
    seg = c.r.segments
    if seg is None or seg.empty:
        return None
    s = seg.set_index("segment")
    picks = [x for x in ("At risk (big spenders)", "High-value newcomers") if x in s.index]
    if not picks:
        return None
    customers = int(s.loc[picks, "customers"].sum())
    share = s.loc[picks, "revenue_share"].sum()
    if share < 0.15 or customers < 30:
        return None
    detail = "; ".join(f"{x}: {int(s.loc[x, 'customers']):,} customers, {_pct(s.loc[x, 'revenue_share'], 0)} of revenue"
                       for x in picks)
    return Insight(
        "segments", "Customers", "Medium",
        f"{customers:,} one-time big spenders are worth targeting now",
        f"{detail}. These customers spent a lot but have bought only once.",
        "Download both lists from the Customers tab. Send high-value newcomers a second-purchase offer within 30 days; "
        "win back at-risk big spenders with a personal offer before they forget the brand.")


def _concentration(c: _Ctx):
    items = c.r.products if c.r.products is not None and len(c.r.products) >= 20 else c.r.categories
    if items is None or len(items) < 8:
        return None
    label = "products" if items is c.r.products else "categories"
    n80 = items_for_share(items, 0.8)
    if n80 / len(items) > 0.3:
        return None
    half = len(items) // 2
    tail = items.iloc[half:]["share"].sum()
    return Insight(
        "concentration", "Products", "Medium",
        f"{n80} of {len(items)} {label} make 80% of revenue",
        f"The top {n80} {label} ({_pct(n80 / len(items), 0)} of the range) bring 80% of revenue; the bottom half "
        f"brings {_pct(tail)}.",
        "Never let the top sellers run out: set reorder points and safety stock for them, especially before the "
        "festive season. Review the long tail for clearance, bundling or delisting." if c.india else
        "Never let the top sellers run out: set reorder points and safety stock for them. Review the long tail for "
        "clearance, bundling or delisting.")


def _top_customers(c: _Ctx):
    rep = c.r.repeat
    if not rep or (rep.get("customers") or 0) < 200 or not _ok(rep.get("top10_share")) or rep["top10_share"] < 0.4:
        return None
    return Insight(
        "top_customers", "Customers", "Low",
        f"The top 10% of customers bring {_pct(rep['top10_share'], 0)} of revenue",
        f"Revenue leans on a small group: {int(rep['customers'] * 0.1):,} customers.",
        "Treat them as VIPs: priority support, early access to sales, and a personal check-in if they stop ordering.")


def _trend(c: _Ctx):
    m = c.r.full_months
    if len(m) < 6:
        return None
    last3 = m.tail(3)
    if len(m) >= 15:
        prev = m[m["month"].isin(last3["month"] - pd.DateOffset(years=1))]
        basis = "the same months a year earlier"
    else:
        prev = m.iloc[-6:-3]
        basis = "the three months before"
    if len(prev) < 3 or prev["net_revenue"].sum() <= 0:
        return None
    g = last3["net_revenue"].sum() / prev["net_revenue"].sum() - 1
    og = last3["valid_orders"].sum() / max(prev["valid_orders"].sum(), 1) - 1
    aov_now = last3["net_revenue"].sum() / max(last3["valid_orders"].sum(), 1)
    aov_then = prev["net_revenue"].sum() / max(prev["valid_orders"].sum(), 1)
    span = f"{last3['month'].iloc[0]:%b %Y}–{last3['month'].iloc[-1]:%b %Y}"
    finding = (f"Net revenue in {span} was {c.m(last3['net_revenue'].sum())}, {g:+.0%} vs {basis}. "
               f"Orders {og:+.0%}, average order value {aov_now / aov_then - 1:+.0%}.")
    if g <= -0.10:
        return Insight("trend", "Growth", "High", f"Revenue is down {abs(g):.0%} vs {basis}", finding,
                       "Find where it fell: filter by state, category and channel above. Check stock-outs on "
                       "bestsellers, price changes, ad spend and delivery problems in the same months.")
    if g >= 0.10:
        return Insight("trend", "Growth", "Low", f"Revenue is up {g:.0%} vs {basis}", finding,
                       "Keep funding what is working, and make sure stock and courier capacity grow with demand.",
                       kind="strength")
    return Insight("trend", "Growth", "Low", f"Revenue is flat ({g:+.0%}) vs {basis}", finding,
                   "Growth has stalled: test a new acquisition channel, launch products in the top categories, or "
                   "lift repeat purchases (see Customers).")


def _festive(c: _Ctx):
    f = c.r.festive
    if f is None or f.empty:
        return None
    row = f.iloc[-1]
    if not _ok(row["uplift"]) or row["uplift"] < 1.3:
        return None
    nxt = india.next_diwali(max(c.r.end, date.today()))
    plan = (f"Plan for Diwali on {nxt:%d %b %Y}: build stock of bestsellers 6–8 weeks before "
            f"(by {nxt - timedelta(days=56):%d %b}), book extra courier capacity, start campaigns when the big "
            f"online sales open, and push prepaid offers to keep RTO down." if nxt else
            "Build stock 6–8 weeks before Diwali, book extra courier capacity and push prepaid offers.")
    share = f", {_pct(row['share_of_12_months'], 0)} of that year's revenue" if _ok(row["share_of_12_months"]) else ""
    return Insight(
        "festive", "Seasonality", "High" if _ok(row["share_of_12_months"]) and row["share_of_12_months"] >= 0.15 else "Medium",
        f"The festive season sells {row['uplift']:.1f}× a normal day",
        f"In {int(row['year'])}, the {int(row['festive_days'])} days up to Diwali ({row['diwali']:%d %b}) brought "
        f"{c.m(row['festive_revenue'])}{share}: {c.m(row['festive_per_day'])} a day against "
        f"{c.m(row['normal_per_day'])} on normal days.",
        plan)


def _tiers(c: _Ctx):
    t, trend = c.r.tiers, c.r.tier_trend
    if t is None or trend is None or trend.empty:
        return None
    tt = trend.set_index("name")
    small = [x for x in ("Tier 2", "Tier 3") if x in tt.index]
    if not small:
        return None
    first, second = tt.loc[small, "first_half_share"].sum(), tt.loc[small, "second_half_share"].sum()
    if second - first < 0.03:
        return None
    tb = t.set_index("name")
    extra = ""
    if "Tier 1" in tb.index and "Tier 3" in tb.index:
        extra = (f" Tier 3 orders use COD {_pct(tb.loc['Tier 3', 'cod_share'], 0)} of the time (Tier 1: "
                 f"{_pct(tb.loc['Tier 1', 'cod_share'], 0)}) and fail {_pct(tb.loc['Tier 3', 'failed_rate'], 0)} of the "
                 f"time (Tier 1: {_pct(tb.loc['Tier 1', 'failed_rate'], 0)}).")
    return Insight(
        "tiers", "Geography", "Medium",
        f"Tier 2 and 3 cities are growing: {_pct(first, 0)} → {_pct(second, 0)} of revenue",
        f"Comparing the first and second half of the period.{extra}",
        "Lean into the growth: ads and product pages in regional languages, vernacular customer support, couriers "
        "that are strong beyond the metros, and COD kept but guarded by confirmation calls.")


def _channels(c: _Ctx):
    ch, k = c.r.channels, c.r.kpis
    if ch is None or not c.r.has.get("status") or len(ch) < 2:
        return None
    overall = k["failed_rate"]
    bad = ch[(ch["orders"] >= 50) & (ch["failed_rate"] >= 1.3 * overall) & (ch["failed_rate"] >= overall + 0.04)]
    if bad.empty:
        return None
    row = bad.sort_values("failed_rate", ascending=False).iloc[0]
    return Insight(
        "channels", "Channels", "Medium",
        f"Orders from {row['name']} fail more often",
        f"{_pct(row['failed_rate'])} of {row['name']} orders were cancelled or returned (overall {_pct(overall)}); "
        f"{_pct(row['cod_share'], 0)} of them were COD.",
        f"Confirm {row['name']} orders before dispatch and give prepaid-only offers on that channel.")


def _payment_aov(c: _Ctx):
    p = c.r.payments
    if p is None or not c.aov:
        return None
    big = p[(p["orders"] >= 30) & (p["aov"] >= 1.5 * c.aov)]
    if big.empty:
        return None
    row = big.sort_values("aov", ascending=False).iloc[0]
    tip = ("Promote no-cost EMI and card offers on high-ticket products" if c.india else
           "Promote instalment and card offers on high-ticket products")
    return Insight(
        "payment_aov", "Payments & returns", "Low",
        f"{row['name']} orders are worth {row['aov'] / c.aov:.1f}× the average order",
        f"Average order value with {row['name']}: {c.m(row['aov'])}, against {c.m(c.aov)} overall.",
        f"{tip}, and show the monthly price next to the full price.")


def _discounts(c: _Ctx):
    d = c.r.discount
    if not d or not _ok(d.get("discount_rate")) or d["discount_rate"] < 0.05:
        return None
    gross = (d["net_revenue"] or 0) + (d["discount"] or 0)
    two_pts = gross * 0.02 * c.per_year
    lift = ""
    if _ok(d.get("aov_discounted")) and _ok(d.get("aov_full_price")) and d["aov_full_price"]:
        lift = (f" Discounted orders average {c.m(d['aov_discounted'])} against {c.m(d['aov_full_price'])} at full "
                f"price.")
    return Insight(
        "discounts", "Pricing", "Medium" if d["discount_rate"] >= 0.10 else "Low",
        f"Discounts take {_pct(d['discount_rate'])} of gross sales",
        f"{_pct(d['share_discounted'], 0)} of orders used a discount.{lift}",
        "Test smaller discounts against free gifts or bundles, and aim discounts at new and lapsing customers "
        "instead of everyone.",
        two_pts, f"Every 2 points of discount saved: {c.yearly(two_pts)} (if volumes hold).")


def _basket(c: _Ctx):
    ov = c.r.order_values
    if not ov or not _ok(ov.get("median")) or c.r.kpis.get("valid_orders", 0) < 100:
        return None
    step = 50 if c.cur == "INR" else 5
    threshold = math.ceil(ov["median"] * 1.25 / step) * step
    return Insight(
        "basket", "Pricing", "Low",
        f"Half of all orders are under {c.m(ov['median'])}",
        f"Middle 50% of orders: {c.m(ov['p25'])} to {c.m(ov['p75'])}.",
        f"Test a free-shipping threshold or a 'complete the look' bundle at about {c.m(threshold)}, so customers "
        f"have a reason to add one more item.")


def _timing(c: _Ctx):
    w = c.r.weekday
    if w is None or len(w) < 7 or c.r.kpis.get("orders", 0) < 200:
        return None
    best, worst = w.loc[w["orders_per_day"].idxmax()], w.loc[w["orders_per_day"].idxmin()]
    if best.orders_per_day < 1.08 * worst.orders_per_day and c.r.heatmap is None:
        return None
    names = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday", "Fri": "Friday",
             "Sat": "Saturday", "Sun": "Sunday"}
    title = f"{names[best.weekday]} is the busiest day"
    finding = (f"{names[best.weekday]}s average {best.orders_per_day:.0f} orders, {names[worst.weekday]}s "
               f"{worst.orders_per_day:.0f}.")
    if c.r.heatmap is not None:
        hours = c.r.heatmap.groupby("hour")["orders"].sum()
        peak = int(hours.idxmax())
        title += f"; orders peak around {peak}:00"
        finding += f" The busiest hour is {peak}:00–{peak + 1}:00."
    return Insight("timing", "Marketing", "Low", title, finding,
                   "Send campaigns and push notifications an hour before the peak, run flash sales on the busiest "
                   "day, and use quiet days for site changes.")


def _data_gaps(c: _Ctx) -> list[Insight]:
    out = []
    has, prep = c.r.has, c.prep
    missing = []
    for flag, text in (("customer", "a customer ID, phone or e-mail column: repeat purchases, RFM segments and cohorts"),
                       ("status", "an order status column: cancellations, returns and RTO"),
                       ("payment", "the payment method: COD vs prepaid"),
                       ("promise", "promised and delivered dates: late deliveries"),
                       ("rating", "a rating column: what drives satisfaction"),
                       ("category", "the product category: which ranges sell and get returned"),
                       ("state", "the delivery state or PIN code: regional performance"),
                       ("city", "the delivery city: Tier 1 / 2 / 3 comparison" if c.india else "the delivery city")):
        if not has.get(flag):
            missing.append(text)
    if missing:
        out.append(Insight("data_gaps", "Your data", "Low", "Add these columns to get more answers",
                           "Not found in this file: " + "; ".join(missing) + ".",
                           "Export them from your store, marketplace or courier panel and upload again.", kind="data"))
    q = prep.quality
    read = q.loc[q["check"] == "Rows in the file", "rows"]
    removed = q[q["check"].str.startswith("Removed")]["rows"].sum()
    if len(read) and read.iloc[0] and removed / read.iloc[0] >= 0.05:
        out.append(Insight("data_quality", "Your data", "Medium",
                           f"{removed / read.iloc[0]:.0%} of rows could not be used",
                           "See the data check for reasons (unreadable dates, missing amounts, duplicates).",
                           "Fix the column matching or the date format above, or clean the export at the source.",
                           kind="data"))
    if (c.r.kpis.get("valid_orders") or 0) < 300:
        out.append(Insight("small_sample", "Your data", "Low", "Small sample: read comparisons with care",
                           f"Only {int(c.r.kpis.get('valid_orders') or 0):,} successful orders in the selection.",
                           "Widen the date range or upload more history before acting on small differences.",
                           kind="data"))
    return out


# ------------------------------------------------------------ profit rules
# Only run when the seller has entered their own costs (the app passes `profit` then).
def _profit_margin(c: _Ctx):
    t = c.profit.totals
    if not _ok(t.get("margin")) or t["revenue"] <= 0 or t["margin"] >= 0.05:
        return None
    costs = {"product cost": t["product_cost"], "shipping": t["shipping_cost"], "payment and COD fees": t["fees"],
             "returns and RTO": t["failed_cost"], "ads": t["ads"], "marketplace fees": t["marketplace_cost"]}
    top = sorted(costs.items(), key=lambda kv: -kv[1])[:2]
    loss = t["profit"] < 0
    return Insight(
        "profit_margin", "Profit", "High" if loss else "Medium",
        (f"You lose {c.m(-t['profit'] * t['per_year'])} a year after costs" if loss else
         f"Only {_pct(t['margin'])} of revenue is left as profit"),
        (f"Revenue was {c.m(t['revenue'])} and costs came to {c.m(t['revenue'] - t['profit'])}: a loss of "
         f"{c.m(-t['profit'])} in this period." if loss else
         f"From {c.m(t['revenue'])} of revenue, {c.m(t['profit'])} is left after product cost, shipping, fees, "
         f"returns and ads ({_pct(t['margin'])}).")
        + f" The biggest costs: {top[0][0]} ({c.m(top[0][1])}) and {top[1][0]} ({c.m(top[1][1])}).",
        "Raise prices or the free-shipping threshold, cut the costliest line above, and stop pushing products "
        "that lose money (see the Profit tab).",
        abs(t["profit"]) * t["per_year"], "Based on the costs you entered.")


def _profit_returns(c: _Ctx):
    t = c.profit.totals
    if not _ok(t.get("failed_cost_share")) or t["failed_cost_share"] < 0.04:
        return None
    yearly = t["failed_cost"] * t["per_year"]
    return Insight(
        "profit_returns", "Profit", "High" if t["failed_cost_share"] >= 0.08 else "Medium",
        f"Returned and RTO orders cost you {c.m(yearly)} a year",
        f"Orders that came back or got lost cost {c.m(t['failed_cost'])} in this period: shipping both ways and goods "
        f"that could not be sold again. That is {_pct(t['failed_cost_share'])} of revenue.",
        "Confirm COD orders before dispatch, block PIN codes and customers with repeated RTOs, and fix the "
        "products with the highest return rates (Products tab).",
        yearly * 0.3, "If a third of this cost were avoided.")


def _profit_cod(c: _Ctx):
    bp = c.profit.by_payment
    if bp is None:
        return None
    bp = bp.set_index("name")
    if not {"COD", "Prepaid"} <= set(bp.index) or bp.loc["COD", "orders"] < 50 or bp.loc["Prepaid", "orders"] < 50:
        return None
    cod, pre = bp.loc["COD", "per_order_placed"], bp.loc["Prepaid", "per_order_placed"]
    gap = pre - cod
    if gap <= 0 or gap < 0.03 * c.aov:
        return None
    yearly = 0.25 * bp.loc["COD", "orders"] * gap * c.profit.totals["per_year"]
    return Insight(
        "cod_profit", "Profit", "High" if cod <= 0 else "Medium",
        f"Each COD order earns {c.m(cod)}, each prepaid order {c.m(pre)}",
        f"After costs, including the orders that came back, a COD order placed leaves {c.m(cod)} and a prepaid "
        f"order {c.m(pre)}. COD is {int(bp.loc['COD', 'orders']):,} of "
        f"{int(bp['orders'].sum()):,} orders in this period.",
        "Give a small discount for paying upfront and add a COD fee: even a part of the gap pays for it.",
        yearly, "If a quarter of COD orders moved to prepaid.")


def _profit_categories(c: _Ctx):
    cats = c.profit.by_category
    if cats is None or cats.empty or c.profit.totals["revenue"] <= 0:
        return None
    losing = cats[(cats["contribution"] < 0) & (cats["revenue"] >= 0.02 * c.profit.totals["revenue"])]
    if losing.empty:
        return None
    names = list(losing["name"].head(3))
    lost = -losing["contribution"].sum()
    return Insight(
        "category_losses", "Profit", "High" if lost >= 0.03 * c.profit.totals["revenue"] else "Medium",
        f"{_join(names)} {'loses' if len(names) == 1 else 'lose'} money after costs",
        "After product cost, shipping, fees and returns: " + "; ".join(
            f"{row['name']} {c.m(row['contribution'])} on {c.m(row['revenue'])} of sales" for _, row in
            losing.head(3).iterrows()) + ".",
        "Raise their prices, bundle them with profitable products, set a minimum order value, or stop "
        "advertising them.",
        lost * c.profit.totals["per_year"], "Their losses over a year.")


PROFIT_RULES = [_profit_margin, _profit_returns, _profit_cod, _profit_categories]

RULES = [_cod_rto, _failure_hotspots, _category_returns, _delivery_rating, _slow_regions, _retention, _segments,
         _concentration, _top_customers, _trend, _festive, _tiers, _channels, _payment_aov, _discounts, _basket,
         _timing]


def build_insights(r: Results, prep: Prepared, profit=None) -> list[Insight]:
    """Run every rule and return the insights, most urgent and most valuable first.
    `profit` (a ProfitResult from the seller's own costs) adds the profit rules."""
    c = _Ctx(r, prep, profit)
    rules = RULES + (PROFIT_RULES if profit is not None else [])
    found = [i for i in (rule(c) for rule in rules) if i is not None]
    found += _data_gaps(c)
    return sorted(found, key=lambda i: (KINDS.index(i.kind), PRIORITIES[i.priority], -(i.impact or 0)))


def insights_frame(items: list[Insight], currency: str) -> pd.DataFrame:
    return pd.DataFrame([{
        "priority": i.priority, "area": i.area, "type": {"action": "Action", "strength": "Going well", "data": "Data"}[i.kind],
        "headline": i.title, "what we found": i.finding, "what to do": i.action,
        "estimated value per year": round(i.impact) if _ok(i.impact) else None, "estimate basis": i.impact_note,
    } for i in items])
