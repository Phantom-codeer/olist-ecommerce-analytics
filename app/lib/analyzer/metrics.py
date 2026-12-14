"""Every analysis of an uploaded file, written in SQL and run on an in-memory DuckDB.

Definitions (also shown in the app):
- Net revenue: amount of orders that were not cancelled, returned (RTO) or lost.
- Failed orders: cancelled + returned/RTO + lost or damaged, as a share of all orders.
- Return rate: returned orders as a share of orders that were not cancelled.
- AOV: net revenue / orders that did not fail.
- Customer metrics use orders that did not fail.
"""
from dataclasses import dataclass, field
from datetime import date

import duckdb
import numpy as np
import pandas as pd

from . import india
from .prepare import OUTCOME_ORDER, DataError, Prepared, Settings

SEGMENT_ACTIONS = {
    "Champions": "Recent repeat buyers. Reward them: early access, loyalty points, referral codes.",
    "Loyal (going quiet)": "Bought more than once but not lately. Win back with a personal offer on WhatsApp / e-mail.",
    "High-value newcomers": "Big first order, still recent. Push a second purchase within 30 days.",
    "At risk (big spenders)": "Spent a lot once, long ago. Highest-value win-back target.",
    "Recent one-timers": "New, small first order. Onboarding messages and cross-sell suggestions.",
    "Needs attention": "One small order, fading. Low-cost reminders and bestseller messages.",
    "Hibernating": "One small order, long ago. Include only in cheap broad campaigns.",
}
SEGMENT_ORDER = list(SEGMENT_ACTIONS)
DELAY_ORDER = ["15+ days early", "8–14 days early", "1–7 days early", "On the day",
               "1–3 days late", "4–7 days late", "8–14 days late", "15+ days late"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_TEXT_COLS = ["order_id", "customer_id", "category", "product", "channel", "pincode", "state", "region",
              "city", "city_tier", "payment", "outcome"]


@dataclass
class Results:
    settings: Settings
    has: dict
    start: date
    end: date
    kpis: dict
    monthly: pd.DataFrame
    weekday: pd.DataFrame
    orders: pd.DataFrame                       # one row per order (for downloads)
    order_values: dict = field(default_factory=dict)
    heatmap: pd.DataFrame | None = None
    categories: pd.DataFrame | None = None
    products: pd.DataFrame | None = None
    states: pd.DataFrame | None = None
    regions: pd.DataFrame | None = None
    tiers: pd.DataFrame | None = None
    tier_trend: pd.DataFrame | None = None
    cities: pd.DataFrame | None = None
    payments: pd.DataFrame | None = None
    cod_vs_prepaid: pd.DataFrame | None = None
    outcomes: pd.DataFrame | None = None
    channels: pd.DataFrame | None = None
    delivery: pd.DataFrame | None = None
    delivery_summary: dict | None = None
    repeat: dict | None = None
    rfm: pd.DataFrame | None = None
    segments: pd.DataFrame | None = None
    cohorts: pd.DataFrame | None = None
    late_first_order: pd.DataFrame | None = None
    festive: pd.DataFrame | None = None
    discount: dict | None = None

    @property
    def currency(self) -> str:
        return self.settings.currency

    @property
    def full_months(self) -> pd.DataFrame:
        return self.monthly[~self.monthly["partial"]]


# ---------------------------------------------------------------- helpers
def _typed(lines: pd.DataFrame) -> pd.DataFrame:
    df = lines.copy()
    for c in _TEXT_COLS:
        df[c] = df[c].astype("string")
    for c in ("amount", "quantity", "discount", "rating"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    for c in ("order_ts", "promised_ts", "delivered_ts"):
        df[c] = pd.to_datetime(df[c]).astype("datetime64[us]")
    df["failed"] = df["failed"].astype(bool)
    return df


def _q(con, sql: str, **params) -> pd.DataFrame:
    return con.execute(sql, params or None).df() if params else con.execute(sql).df()


def _pareto(df: pd.DataFrame, value: str = "net_revenue") -> pd.DataFrame:
    df = df.sort_values(value, ascending=False, ignore_index=True)
    total = df[value].sum()
    df["share"] = df[value] / total if total else 0.0
    df["cum_share"] = df["share"].cumsum()
    df.insert(0, "rank", np.arange(1, len(df) + 1))
    return df


def items_for_share(df: pd.DataFrame, share: float = 0.8) -> int:
    """How many top rows (sorted by revenue) it takes to reach `share` of revenue."""
    if df is None or df.empty:
        return 0
    return int(min(len(df), (df["cum_share"] < share - 1e-9).sum() + 1))


_BREAKDOWN = """
    SELECT {dim} AS name,
           count(*) AS orders,
           count(*) FILTER (WHERE NOT failed) AS valid_orders,
           sum(net_value) AS net_revenue,
           sum(net_value) / nullif(count(*) FILTER (WHERE NOT failed), 0) AS aov,
           count(DISTINCT customer_id) FILTER (WHERE NOT failed) AS customers,
           avg(failed::INT) AS failed_rate,
           avg(is_cancelled::INT) AS cancel_rate,
           count(*) FILTER (WHERE is_returned) / nullif(count(*) FILTER (WHERE NOT is_cancelled), 0) AS return_rate,
           avg(is_cod::INT) AS cod_share,
           avg(is_late::INT) AS late_rate,
           median(delivery_days) AS median_delivery_days,
           avg(rating) AS avg_rating
    FROM orders
    WHERE {dim} IS NOT NULL
    GROUP BY 1
    ORDER BY net_revenue DESC, 1
"""


def _breakdown(con, dim: str) -> pd.DataFrame:
    df = _q(con, _BREAKDOWN.format(dim=dim))
    total = df["net_revenue"].sum()
    df["revenue_share"] = df["net_revenue"] / total if total else 0.0
    df["order_share"] = df["orders"] / df["orders"].sum() if len(df) else 0.0
    return df


# ------------------------------------------------------------------- main
def analyze(prep: Prepared, lines: pd.DataFrame | None = None) -> Results:
    """Run every analysis the data supports. `lines` lets the app pass a filtered subset."""
    lines = prep.lines if lines is None else lines
    if lines.empty:
        raise DataError("No orders match these filters.")
    has = prep.has
    con = duckdb.connect()
    try:
        con.register("lines_src", _typed(lines))
        con.execute("CREATE TABLE lines AS SELECT * FROM lines_src")
        con.execute("""
            CREATE TABLE orders AS
            WITH o AS (
                SELECT order_id,
                       min(order_ts)                AS order_ts,
                       any_value(customer_id)       AS customer_id,
                       any_value(state)             AS state,
                       any_value(region)            AS region,
                       any_value(city)              AS city,
                       any_value(city_tier)         AS city_tier,
                       any_value(payment)           AS payment,
                       any_value(channel)           AS channel,
                       bool_and(failed)             AS failed,
                       CASE WHEN bool_and(failed) THEN arg_max(outcome, amount)
                            ELSE arg_max(outcome, amount) FILTER (WHERE NOT failed) END AS outcome,
                       sum(amount)                  AS gross_value,
                       coalesce(sum(amount) FILTER (WHERE NOT failed), 0) AS net_value,
                       sum(quantity)                AS units,
                       sum(discount)                AS discount,
                       count(*)                     AS lines,
                       min(promised_ts)             AS promised_ts,
                       max(delivered_ts)            AS delivered_ts,
                       avg(rating)                  AS rating
                FROM lines
                GROUP BY order_id
            )
            SELECT *,
                   CAST(order_ts AS DATE)                              AS order_date,
                   CAST(date_trunc('month', order_ts) AS DATE)         AS month,
                   outcome = 'Cancelled'                               AS is_cancelled,
                   outcome = 'Returned'                                AS is_returned,
                   CASE WHEN payment IS NULL THEN NULL ELSE payment = 'COD' END AS is_cod,
                   date_diff('day', CAST(order_ts AS DATE), CAST(delivered_ts AS DATE)) AS delivery_days,
                   date_diff('day', CAST(promised_ts AS DATE), CAST(delivered_ts AS DATE)) AS delay_days,
                   CASE WHEN delivered_ts IS NULL OR promised_ts IS NULL THEN NULL
                        ELSE CAST(delivered_ts AS DATE) > CAST(promised_ts AS DATE) END AS is_late
            FROM o
        """)
        start = lines["order_ts"].min().date()
        end = lines["order_ts"].max().date()
        r = Results(settings=prep.settings, has=has, start=start, end=end,
                    kpis=_kpis(con), monthly=_monthly(con, start, end), weekday=_weekday(con, start, end),
                    orders=_q(con, """SELECT order_id, order_date, customer_id, state, region, city, city_tier,
                                             payment, channel, outcome, failed, gross_value, net_value, units,
                                             discount, delivery_days, delay_days, is_late, rating
                                      FROM orders ORDER BY order_ts, order_id"""))
        r.order_values = _q(con, """
            SELECT quantile_cont(net_value, 0.25) AS p25, median(net_value) AS median,
                   quantile_cont(net_value, 0.75) AS p75
            FROM orders WHERE NOT failed""").iloc[0].to_dict()
        if has.get("time"):
            r.heatmap = _q(con, """SELECT isodow(order_ts) AS dow, hour(order_ts) AS hour, count(*) AS orders
                                   FROM orders GROUP BY ALL""")
        if has.get("category"):
            r.categories = _items(con, "category")
        if has.get("product"):
            r.products = _items(con, "product", extra="any_value(category) AS category,")
        if has.get("state"):
            r.states = _breakdown(con, "state")
            if has.get("region"):
                r.states.insert(1, "region", r.states["name"].map(india.STATE_ZONE))
                r.regions = _breakdown(con, "region")
        if has.get("city"):
            r.cities = _breakdown(con, "city").head(30)
        if has.get("tier"):
            r.tiers = _breakdown(con, "city_tier").sort_values("name", ignore_index=True)
            r.tier_trend = _tier_trend(con, start, end)
        if has.get("payment"):
            r.payments = _breakdown(con, "payment")
            r.cod_vs_prepaid = _breakdown(con, "CASE WHEN is_cod THEN 'COD' WHEN NOT is_cod THEN 'Prepaid' END")
        if has.get("status"):
            out = _q(con, "SELECT outcome, count(*) AS orders, sum(gross_value) AS gross_value FROM orders GROUP BY 1")
            out["share"] = out["orders"] / out["orders"].sum()
            out["order"] = out["outcome"].map({o: i for i, o in enumerate(OUTCOME_ORDER)}).fillna(99)
            r.outcomes = out.sort_values("order").drop(columns="order").reset_index(drop=True)
        if has.get("channel"):
            r.channels = _breakdown(con, "channel")
        if has.get("delivery"):
            r.delivery_summary = _delivery_summary(con, has)
        if has.get("promise"):
            r.delivery = _delay_buckets(con)
        if has.get("customer"):
            _customers(con, r, end)
        if has.get("india"):
            r.festive = _festive(r.orders, start, end)
        if has.get("discount"):
            r.discount = _q(con, """
                SELECT sum(discount) FILTER (WHERE NOT failed) AS discount,
                       sum(net_value) AS net_revenue,
                       avg((discount > 0)::INT) FILTER (WHERE NOT failed) AS share_discounted,
                       avg(net_value) FILTER (WHERE NOT failed AND discount > 0) AS aov_discounted,
                       avg(net_value) FILTER (WHERE NOT failed AND discount = 0) AS aov_full_price
                FROM orders""").iloc[0].to_dict()
            d = r.discount
            gross = (d["net_revenue"] or 0) + (d["discount"] or 0)
            d["discount_rate"] = (d["discount"] or 0) / gross if gross else np.nan
        return r
    finally:
        con.close()


def _kpis(con) -> dict:
    return _q(con, """
        SELECT count(*)                                       AS orders,
               count(*) FILTER (WHERE NOT failed)             AS valid_orders,
               sum(gross_value)                               AS gross_value,
               sum(net_value)                                 AS net_revenue,
               sum(net_value) / nullif(count(*) FILTER (WHERE NOT failed), 0) AS aov,
               count(DISTINCT customer_id) FILTER (WHERE NOT failed) AS customers,
               avg(failed::INT)                               AS failed_rate,
               avg(is_cancelled::INT)                         AS cancel_rate,
               count(*) FILTER (WHERE is_returned) / nullif(count(*) FILTER (WHERE NOT is_cancelled), 0) AS return_rate,
               avg(is_cod::INT)                               AS cod_share,
               avg(rating)                                    AS avg_rating,
               avg(is_late::INT)                              AS late_rate,
               median(delivery_days)                          AS median_delivery_days,
               sum(units) FILTER (WHERE NOT failed)           AS units,
               sum(gross_value) - sum(net_value)              AS lost_value
        FROM orders""").iloc[0].to_dict()


def _monthly(con, start: date, end: date) -> pd.DataFrame:
    df = _q(con, """
        WITH firsts AS (
            SELECT customer_id, min(month) AS first_month
            FROM orders WHERE NOT failed AND customer_id IS NOT NULL GROUP BY 1
        )
        SELECT o.month,
               count(*)                                            AS orders,
               count(*) FILTER (WHERE NOT o.failed)                AS valid_orders,
               sum(o.net_value)                                    AS net_revenue,
               sum(o.gross_value)                                  AS gross_value,
               sum(o.net_value) / nullif(count(*) FILTER (WHERE NOT o.failed), 0) AS aov,
               count(DISTINCT o.customer_id) FILTER (WHERE NOT o.failed) AS customers,
               count(DISTINCT o.customer_id) FILTER (WHERE NOT o.failed AND f.first_month = o.month) AS new_customers,
               coalesce(sum(o.net_value) FILTER (WHERE f.first_month < o.month), 0) AS returning_revenue,
               avg(o.failed::INT)                                  AS failed_rate,
               avg(o.is_cod::INT)                                  AS cod_share,
               avg(o.rating)                                       AS avg_rating,
               avg(o.is_late::INT)                                 AS late_rate
        FROM orders o LEFT JOIN firsts f USING (customer_id)
        GROUP BY o.month ORDER BY o.month""")
    months = pd.date_range(pd.Timestamp(start).replace(day=1), pd.Timestamp(end).replace(day=1), freq="MS")
    df["month"] = pd.to_datetime(df["month"])
    df = df.set_index("month").reindex(months).rename_axis("month").reset_index()
    for c in ("orders", "valid_orders", "net_revenue", "gross_value", "customers", "new_customers", "returning_revenue"):
        df[c] = df[c].fillna(0)
    df["returning_customers"] = df["customers"] - df["new_customers"]
    df["mom_growth"] = df["net_revenue"].pct_change().replace([np.inf, -np.inf], np.nan)
    month_end = df["month"] + pd.offsets.MonthEnd(0)
    df["partial"] = ((df["month"] == months[0]) & (pd.Timestamp(start) > df["month"] + pd.Timedelta(days=2))) | \
                    ((df["month"] == months[-1]) & (pd.Timestamp(end) < month_end - pd.Timedelta(days=2)))
    return df


def _weekday(con, start: date, end: date) -> pd.DataFrame:
    df = _q(con, """SELECT isodow(order_ts) AS dow, count(*) AS orders, sum(net_value) AS net_revenue
                    FROM orders GROUP BY 1 ORDER BY 1""")
    days = pd.Series(pd.date_range(start, end, freq="D").day_of_week + 1).value_counts()
    df["days"] = df["dow"].map(days).fillna(1)
    df["orders_per_day"] = df["orders"] / df["days"]
    df["revenue_per_day"] = df["net_revenue"] / df["days"]
    df["weekday"] = df["dow"].map(lambda d: WEEKDAYS[int(d) - 1])
    return df


def _items(con, dim: str, extra: str = "") -> pd.DataFrame:
    df = _q(con, f"""
        SELECT {dim} AS name, {extra}
               count(DISTINCT order_id)                           AS orders,
               coalesce(sum(quantity) FILTER (WHERE NOT failed), 0) AS units,
               coalesce(sum(amount) FILTER (WHERE NOT failed), 0) AS net_revenue,
               avg(failed::INT)                                   AS failed_rate,
               avg(CASE WHEN outcome = 'Cancelled' THEN NULL ELSE (outcome = 'Returned')::INT END) AS return_rate,
               avg(rating)                                        AS avg_rating
        FROM lines GROUP BY {dim}""")
    return _pareto(df)


def _tier_trend(con, start: date, end: date) -> pd.DataFrame:
    """Revenue share of each city tier in the first and second half of the period."""
    mid = pd.Timestamp(start) + (pd.Timestamp(end) - pd.Timestamp(start)) / 2
    df = _q(con, """
        SELECT city_tier AS name,
               CASE WHEN order_ts < $mid THEN 'first_half' ELSE 'second_half' END AS half,
               sum(net_value) AS net_revenue
        FROM orders WHERE city_tier IS NOT NULL GROUP BY ALL""", mid=mid.to_pydatetime())
    wide = df.pivot_table(index="name", columns="half", values="net_revenue", aggfunc="sum").fillna(0)
    for half in ("first_half", "second_half"):
        if half not in wide:
            wide[half] = 0.0
        wide[f"{half}_share"] = wide[half] / wide[half].sum() if wide[half].sum() else np.nan
    return wide.reset_index()


def _delay_buckets(con) -> pd.DataFrame:
    df = _q(con, """
        SELECT CASE WHEN delay_days <= -15 THEN '15+ days early'
                    WHEN delay_days <= -8  THEN '8–14 days early'
                    WHEN delay_days <= -1  THEN '1–7 days early'
                    WHEN delay_days = 0    THEN 'On the day'
                    WHEN delay_days <= 3   THEN '1–3 days late'
                    WHEN delay_days <= 7   THEN '4–7 days late'
                    WHEN delay_days <= 14  THEN '8–14 days late'
                    ELSE '15+ days late' END AS bucket,
               count(*) AS orders,
               avg(rating) AS avg_rating,
               avg((rating <= 2)::INT) AS bad_rating_share
        FROM orders WHERE delay_days IS NOT NULL AND NOT failed
        GROUP BY 1""")
    df["late"] = df["bucket"].str.contains("late")
    df["order"] = df["bucket"].map({b: i for i, b in enumerate(DELAY_ORDER)})
    df["share"] = df["orders"] / df["orders"].sum()
    return df.sort_values("order").drop(columns="order").reset_index(drop=True)


def _delivery_summary(con, has: dict) -> dict:
    return _q(con, """
        SELECT median(delivery_days)                         AS median_days,
               avg(delivery_days)                            AS avg_days,
               avg(is_late::INT)                             AS late_rate,
               count(*) FILTER (WHERE is_late)               AS late_orders,
               avg(rating) FILTER (WHERE is_late)            AS rating_late,
               avg(rating) FILTER (WHERE NOT is_late)        AS rating_on_time,
               avg((rating <= 2)::INT) FILTER (WHERE is_late)     AS bad_share_late,
               avg((rating <= 2)::INT) FILTER (WHERE NOT is_late) AS bad_share_on_time,
               count(*) FILTER (WHERE is_late AND rating <= 2) / nullif(count(*) FILTER (WHERE rating <= 2), 0)
                                                             AS late_share_of_bad_ratings
        FROM orders WHERE delivered_ts IS NOT NULL AND NOT failed""").iloc[0].to_dict()


def _customers(con, r: Results, end: date) -> None:
    con.execute("""
        CREATE TABLE cust AS
        SELECT customer_id,
               any_value(state)      AS state,
               min(order_ts)         AS first_ts,
               max(order_date)       AS last_purchase,
               count(*)              AS frequency,
               sum(net_value)        AS monetary,
               arg_min(is_late, order_ts) AS first_order_late
        FROM orders WHERE NOT failed AND customer_id IS NOT NULL
        GROUP BY customer_id""")
    mature_cutoff = pd.Timestamp(end) - pd.Timedelta(days=90)
    rep = _q(con, """
        WITH ranked AS (
            SELECT customer_id, order_ts, row_number() OVER (PARTITION BY customer_id ORDER BY order_ts, order_id) AS rn
            FROM orders WHERE NOT failed AND customer_id IS NOT NULL
        ),
        gaps AS (
            SELECT date_diff('day', a.order_ts, b.order_ts) AS days_to_second
            FROM ranked a JOIN ranked b ON a.customer_id = b.customer_id AND a.rn = 1 AND b.rn = 2
        ),
        top AS (
            SELECT monetary, ntile(10) OVER (ORDER BY monetary DESC) AS decile FROM cust
        )
        SELECT (SELECT count(*) FROM cust)                                    AS customers,
               (SELECT count(*) FROM cust WHERE frequency >= 2)               AS repeat_customers,
               (SELECT avg((frequency >= 2)::INT) FROM cust)                  AS repeat_rate,
               (SELECT avg((frequency >= 2)::INT) FROM cust WHERE first_ts <= $cutoff) AS repeat_rate_mature,
               (SELECT count(*) FROM cust WHERE first_ts <= $cutoff)          AS mature_customers,
               (SELECT median(days_to_second) FROM gaps)                      AS median_days_to_second,
               (SELECT avg(frequency) FROM cust)                              AS orders_per_customer,
               (SELECT avg(monetary) FROM cust)                               AS revenue_per_customer,
               (SELECT sum(monetary) FILTER (WHERE decile = 1) / nullif(sum(monetary), 0) FROM top) AS top10_share,
               (SELECT sum(monetary) FILTER (WHERE frequency >= 2) / nullif(sum(monetary), 0) FROM cust) AS repeat_revenue_share
        """, cutoff=mature_cutoff.to_pydatetime())
    r.repeat = rep.iloc[0].to_dict()

    r.rfm = _q(con, """
        WITH scored AS (
            SELECT *,
                   date_diff('day', last_purchase, (SELECT max(last_purchase) + 1 FROM cust)) AS recency_days,
                   ntile(5) OVER (ORDER BY last_purchase ASC, customer_id) AS r_score,
                   ntile(5) OVER (ORDER BY monetary ASC, customer_id)      AS m_score
            FROM cust
        )
        SELECT customer_id, state, last_purchase, recency_days, frequency, round(monetary, 2) AS monetary,
               r_score, m_score,
               CASE WHEN frequency >= 2 AND r_score >= 4 THEN 'Champions'
                    WHEN frequency >= 2                  THEN 'Loyal (going quiet)'
                    WHEN m_score = 5 AND r_score >= 3    THEN 'High-value newcomers'
                    WHEN m_score >= 4 AND r_score <= 2   THEN 'At risk (big spenders)'
                    WHEN r_score >= 4                    THEN 'Recent one-timers'
                    WHEN r_score = 3                     THEN 'Needs attention'
                    ELSE 'Hibernating' END AS segment
        FROM scored ORDER BY monetary DESC""")
    seg = (r.rfm.groupby("segment")
           .agg(customers=("customer_id", "size"), revenue=("monetary", "sum"),
                avg_recency_days=("recency_days", "mean"), avg_orders=("frequency", "mean"),
                avg_spend=("monetary", "mean"))
           .reindex(SEGMENT_ORDER).dropna(subset=["customers"]).reset_index())
    seg["customer_share"] = seg["customers"] / seg["customers"].sum()
    seg["revenue_share"] = seg["revenue"] / seg["revenue"].sum() if seg["revenue"].sum() else 0.0
    seg["action"] = seg["segment"].map(SEGMENT_ACTIONS)
    r.segments = seg

    coh = _q(con, """
        WITH firsts AS (
            SELECT customer_id, min(month) AS cohort FROM orders
            WHERE NOT failed AND customer_id IS NOT NULL GROUP BY 1
        ),
        activity AS (
            SELECT DISTINCT o.customer_id, f.cohort, date_diff('month', f.cohort, o.month) AS k
            FROM orders o JOIN firsts f USING (customer_id) WHERE NOT o.failed
        ),
        sizes AS (SELECT cohort, count(*) AS cohort_customers FROM firsts GROUP BY 1)
        SELECT a.cohort, s.cohort_customers, a.k AS months_since_first, count(*) AS active
        FROM activity a JOIN sizes s USING (cohort)
        WHERE a.k BETWEEN 0 AND 12
        GROUP BY a.cohort, s.cohort_customers, a.k""")
    if not coh.empty:
        coh["cohort"] = pd.to_datetime(coh["cohort"])
        sizes = coh.groupby("cohort")["cohort_customers"].first()
        grid = pd.MultiIndex.from_product([sizes.index, range(13)], names=["cohort", "months_since_first"])
        coh = coh.set_index(["cohort", "months_since_first"])["active"].reindex(grid).reset_index()
        coh["cohort_customers"] = coh["cohort"].map(sizes)
        # a cell is observable when cohort month + k is a month that has fully ended
        last_full = pd.Timestamp(end).year * 12 + pd.Timestamp(end).month
        month_no = coh["cohort"].dt.year * 12 + coh["cohort"].dt.month + coh["months_since_first"]
        observable = (month_no < last_full) | (coh["months_since_first"] == 0)
        coh["active"] = coh["active"].fillna(0).where(observable)
        coh["retention"] = coh["active"] / coh["cohort_customers"]
        r.cohorts = coh

    if r.has.get("promise"):
        cutoff = pd.Timestamp(end) - pd.Timedelta(days=60)
        late = _q(con, """
            SELECT first_order_late, count(*) AS customers, avg((frequency >= 2)::INT) AS repeat_rate
            FROM cust WHERE first_order_late IS NOT NULL AND first_ts <= $cutoff
            GROUP BY 1 ORDER BY 1""", cutoff=cutoff.to_pydatetime())
        r.late_first_order = late if len(late) == 2 else None


def _festive(orders: pd.DataFrame, start: date, end: date) -> pd.DataFrame | None:
    """Daily net revenue in each festive window (40 days before Diwali to 2 days after)
    compared with the surrounding normal days (90 days before and 60 days after)."""
    ok = orders[~orders["failed"]]
    if ok.empty:
        return None
    daily = ok.groupby(pd.to_datetime(ok["order_date"]))["net_value"].sum()
    daily = daily.reindex(pd.date_range(start, end, freq="D"), fill_value=0.0)
    windows = {y: india.festive_window(y) for y in india.DIWALI}
    in_any = pd.Series(False, index=daily.index)
    for w in windows.values():
        in_any |= (daily.index >= pd.Timestamp(w[0])) & (daily.index <= pd.Timestamp(w[1]))
    rows = []
    for year, (ws, we) in windows.items():
        ws_t, we_t = pd.Timestamp(ws), pd.Timestamp(we)
        if ws < start or we > end:
            continue
        fest = daily[ws_t:we_t]
        around = daily[ws_t - pd.Timedelta(days=90):we_t + pd.Timedelta(days=60)]
        base = around[~in_any.reindex(around.index)]
        if len(base) < 30:
            continue
        year_start = we_t - pd.Timedelta(days=364)
        share_12m = fest.sum() / daily[year_start:we_t].sum() if year_start >= pd.Timestamp(start) else np.nan
        rows.append({"year": year, "diwali": india.DIWALI[year], "window_start": ws, "window_end": we,
                     "festive_revenue": fest.sum(), "festive_days": len(fest),
                     "festive_per_day": fest.mean(), "normal_per_day": base.mean(),
                     "uplift": fest.mean() / base.mean() if base.mean() else np.nan,
                     "share_of_12_months": share_12m})
    return pd.DataFrame(rows) if rows else None
