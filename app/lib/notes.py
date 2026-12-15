"""The sentences under the charts, written from the filtered numbers.

Every claim is checked against the selection before it is made. When a filter
leaves too few orders to support one, the sentence says so or is left out
(None), so the text can never contradict the chart above it.
"""
import pandas as pd

from lib.theme import brl, num, pct

MIN_LATE = 30    # late orders needed before judging how they are rated
MIN_MONTH = 30   # orders a month needs before its late rate or rating is compared
MIN_HOURS = 200  # orders needed before describing the shape of the week


def plural(n: int, one: str, many: str | None = None) -> str:
    """plural(1, "row") -> "1 row", plural(1200, "row") -> "1,200 rows" """
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


# ---------------------------------------------------------------- delivery
def delivery_promise(s: pd.Series, buckets: pd.DataFrame) -> str | None:
    """s = delivery_summary, buckets = delivery_buckets."""
    is_late = buckets["bucket"].astype(str).str.contains("late")
    kept, late = buckets[~is_late], buckets[is_late]
    out = []
    if pd.notna(s.avg_days_early):
        text = f"On-time orders arrive {s.avg_days_early:.0f} days before the promised date on average"
        if len(kept) and kept["avg_review"].min() >= 4:
            text += ", and reviews stay above 4 ★ while the promise is kept"
        out.append(text + ".")
    n_late = int(late["orders"].sum())
    if n_late == 0:
        out.append("No order in this selection arrived late.")
    elif n_late < MIN_LATE:
        out.append(f"Only {plural(n_late, 'order')} arrived late: too few to judge how lateness affects reviews.")
    elif s.review_late < s.review_on_time:
        text = f"Once a delivery is late, the average review drops from {s.review_on_time:.2f} to {s.review_late:.2f} ★"
        very = late[~late["bucket"].astype(str).str.startswith("1–3")]
        if len(very) and (very["bad_review_rate"] > 0.5).all():
            text += "; past 4 days late, most reviews are 1–2 stars"
        out.append(text + ". **Keeping the promise matters more than raw speed.**")
    return " ".join(out) or None


def routes(df: pd.DataFrame, all_states: bool) -> str | None:
    if len(df) != 2:
        return None
    by_route = df.set_index("route")
    same, other = by_route.loc["Seller in same state"], by_route.loc["Seller in another state"]
    text = (f"Same-state orders arrive in **{same.avg_delivery_days:.1f} days** vs **{other.avg_delivery_days:.1f}**, "
            f"and are late **{pct(same.late_rate)}** of the time vs **{pct(other.late_rate)}**.")
    if all_states and same.avg_delivery_days < other.avg_delivery_days:
        text += (" Recruiting sellers outside São Paulo (or regional warehouses) would cut delivery times for the "
                 "North and Northeast.")
    return text


def late_months(monthly: pd.DataFrame) -> str | None:
    """Names the months with the most late deliveries, if reviews really dipped with them."""
    m = monthly[monthly["orders"] >= MIN_MONTH]
    if len(m) < 6 or m["late_rate"].nunique() < 2 or m["avg_review"].nunique() < 2:
        return None
    if m["late_rate"].corr(m["avg_review"]) > -0.5:
        return None
    worst = m.nlargest(3, "late_rate").sort_values("month")["month"]
    return (f"Read it with the chart above: the months with the most late deliveries ({_join([f'{d:%b %Y}' for d in worst])}) "
            "line up with lower review scores.")


# ---------------------------------------------------------------- sales
def black_friday(monthly: pd.DataFrame) -> str | None:
    by_month = monthly.set_index(monthly["month"].dt.strftime("%Y-%m"))
    if "2017-11" not in by_month.index or pd.isna(by_month.loc["2017-11", "gmv_mom_growth"]):
        return None
    text = f"November 2017 is Black Friday: revenue moved **{by_month.loc['2017-11', 'gmv_mom_growth']:+.0%}** in one month"
    if "2017-12" in by_month.index and by_month.loc["2017-12", "gmv"] < by_month.loc["2017-11", "gmv"]:
        text += " and fell back in December"
    text += "."
    year = by_month.loc["2018-01":"2018-08", "gmv"]
    if len(year) == 8 and year.std() / year.mean() < 0.1:
        text += " After that, monthly revenue levelled off through 2018."
    return text


def shopping_times(weekday_hour: pd.DataFrame) -> str | None:
    if weekday_hour.empty:
        return None
    top = weekday_hour.loc[weekday_hour["orders"].idxmax()]
    text = f"Busiest hour: **{top.weekday} {int(top.hour):02d}:00**."
    total = weekday_hour["orders"].sum()
    if total < MIN_HOURS:
        return text
    daytime = weekday_hour.loc[weekday_hour["hour"].between(10, 21), "orders"].sum() / total
    quiet = weekday_hour.groupby("weekday", observed=True)["orders"].sum().idxmin()
    return (f"{text} {daytime:.0%} of orders come in between 10:00 and 22:00, and {quiet} is the quietest day: "
            "a guide for when to send campaigns and staff customer support.")


def instalments(card: pd.DataFrame) -> str | None:
    if len(card) < 2 or not card.iloc[0].installments.startswith("1 "):
        return None
    full, split = card.iloc[0], card.iloc[-1]
    if split.aov <= full.aov:
        return None
    return (f"Customers who split a credit-card payment into {split.installments} instalments spend "
            f"**{brl(split.aov)}** per order, {split.aov / full.aov:.1f}× those who pay in full ({brl(full.aov)}). "
            "Interest-free instalments are a lever for bigger baskets.")


# ---------------------------------------------------------------- customers + sellers
def repeat_headline(rep: pd.Series) -> str:
    if not rep.repeat_customers:
        return (f"**No repeat customers.** In this selection, none of the "
                f"{plural(int(rep.customers), 'customer')} ordered more than once.")
    head = "Almost nobody comes back." if rep.repeat_rate < 0.1 else "Some customers come back."
    tail = " Growth depends on winning new customers." if rep.repeat_rate < 0.1 else ""
    only = "Only " if rep.repeat_rate < 0.1 else ""
    return f"**{head}** {only}**{pct(rep.repeat_rate)}** of {num(rep.customers)} customers ordered more than once.{tail}"


def same_day_repeats(rep: pd.Series) -> str | None:
    if not rep.repeat_customers or pd.isna(rep.same_day_repeat_share):
        return None
    return (f"Of repeat customers, **{pct(rep.same_day_repeat_share)}** placed their second order on the same day as "
            "the first, often a split basket rather than a true return visit.")


def flagged_sellers(n: int, min_orders: int, below: float) -> str:
    if n == 0:
        return f"No seller with at least {min_orders} orders is rated under {below} ★ in this selection."
    if n == 1:
        return (f"The **1** high-volume seller rated under {below} ★ is the first one for the seller success team to "
                "coach: their customers are also Olist's customers.")
    return (f"The **{n}** high-volume sellers rated under {below} ★ are the first ones for the seller success team to "
            "coach: their customers are also Olist's customers.")
