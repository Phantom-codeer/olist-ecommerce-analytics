"""Every number in the dashboard comes from one of these SQL queries.

Each function takes the current Filters, prepends the f_items / f_orders CTEs
from filters.scoped_ctes(), and returns a pandas DataFrame. Results are cached
per filter combination, so moving between pages is instant.
"""
import pandas as pd
import streamlit as st

from lib.db import query
from lib.filters import Filters, scoped_ctes


def _run(f: Filters, body: str) -> pd.DataFrame:
    ctes, params = scoped_ctes(f)
    return query(ctes + body, params)


# ------------------------------------------------------------------ overview
@st.cache_data(show_spinner=False)
def kpis(f: Filters) -> pd.Series:
    return _run(f, """
        SELECT
            count(*)                                   AS orders,
            sum(gmv)                                   AS gmv,
            count(DISTINCT customer_unique_id)         AS customers,
            sum(gmv) / nullif(count(*), 0)             AS aov,
            avg(review_score)                          AS avg_review,
            avg(CASE WHEN review_score <= 2 THEN 1.0 ELSE 0 END) FILTER (WHERE review_score IS NOT NULL) AS bad_review_rate,
            avg(CASE WHEN is_late THEN 1.0 ELSE 0 END) FILTER (WHERE is_delivered) AS late_rate,
            median(delivery_days)                      AS median_delivery_days,
            sum(freight_value) / nullif(sum(order_value), 0) AS freight_share
        FROM f_orders
    """).iloc[0]


@st.cache_data(show_spinner=False)
def monthly(f: Filters) -> pd.DataFrame:
    df = _run(f, """
        SELECT
            purchase_month                                        AS month,
            count(*)                                              AS orders,
            sum(gmv)                                              AS gmv,
            count(DISTINCT customer_unique_id)                    AS customers,
            sum(gmv) / count(*)                                   AS aov,
            avg(review_score)                                     AS avg_review,
            avg(CASE WHEN is_late THEN 1.0 ELSE 0 END) FILTER (WHERE is_delivered) AS late_rate,
            count(*) FILTER (WHERE customer_order_seq = 1)        AS new_customer_orders,
            count(*) FILTER (WHERE customer_order_seq > 1)        AS returning_customer_orders
        FROM f_orders
        GROUP BY purchase_month
        ORDER BY purchase_month
    """)
    # A filter can leave months without orders; only compare a month with the one right before it.
    index = df["month"].dt.year * 12 + df["month"].dt.month
    df["gmv_mom_growth"] = df["gmv"].pct_change().where(index.diff() == 1)
    return df


@st.cache_data(show_spinner=False)
def categories(f: Filters) -> pd.DataFrame:
    return _run(f, """
        , cat AS (
            SELECT category, count(DISTINCT order_key) AS orders, count(*) AS items,
                   sum(item_value) AS gmv, avg(price) AS avg_price
            FROM f_items GROUP BY category
        ),
        quality AS (
            SELECT i.category, avg(o.review_score) AS avg_review,
                   avg(CASE WHEN o.is_late THEN 1.0 ELSE 0 END) FILTER (WHERE o.is_delivered) AS late_rate
            FROM (SELECT DISTINCT category, order_key FROM f_items) i
            JOIN f_orders o USING (order_key)
            GROUP BY i.category
        )
        SELECT c.*, q.avg_review, q.late_rate,
               c.gmv / sum(c.gmv) OVER ()                                   AS gmv_share,
               sum(c.gmv) OVER (ORDER BY c.gmv DESC, c.category) / sum(c.gmv) OVER () AS cumulative_share
        FROM cat c JOIN quality q USING (category)
        ORDER BY c.gmv DESC
    """)


@st.cache_data(show_spinner=False)
def states(f: Filters) -> pd.DataFrame:
    return _run(f, """
        SELECT
            o.customer_state AS state, s.state_name, s.region, s.lat, s.lng,
            count(*)                                   AS orders,
            sum(o.gmv)                                 AS gmv,
            count(DISTINCT o.customer_unique_id)       AS customers,
            avg(o.delivery_days)                       AS avg_delivery_days,
            avg(CASE WHEN o.is_late THEN 1.0 ELSE 0 END) FILTER (WHERE o.is_delivered) AS late_rate,
            avg(o.review_score)                        AS avg_review,
            sum(o.freight_value) / sum(o.order_value)  AS freight_share
        FROM f_orders o
        JOIN states s ON s.state = o.customer_state
        GROUP BY ALL
        ORDER BY gmv DESC
    """)


# ------------------------------------------------------------------- sales
@st.cache_data(show_spinner=False)
def weekday_hour(f: Filters) -> pd.DataFrame:
    return _run(f, """
        SELECT isodow(purchase_ts) AS weekday_number, dayname(purchase_ts) AS weekday,
               hour(purchase_ts) AS hour, count(*) AS orders
        FROM f_orders
        GROUP BY ALL
        ORDER BY weekday_number, hour
    """)


@st.cache_data(show_spinner=False)
def payments(f: Filters) -> pd.DataFrame:
    return _run(f, """
        SELECT
            CASE main_payment_type
                WHEN 'credit_card' THEN 'Credit card' WHEN 'boleto' THEN 'Boleto (bank slip)'
                WHEN 'voucher' THEN 'Voucher' WHEN 'debit_card' THEN 'Debit card'
                ELSE 'Other' END                                   AS payment_type,
            CASE WHEN installments IS NULL OR installments <= 1 THEN '1 (paid in full)'
                 WHEN installments <= 3 THEN '2–3' WHEN installments <= 6 THEN '4–6'
                 ELSE '7+' END                                     AS installments,
            count(*)                                               AS orders,
            sum(gmv)                                               AS gmv,
            avg(gmv)                                               AS aov
        FROM f_orders
        GROUP BY ALL
        ORDER BY payment_type, installments
    """)


# --------------------------------------------------------------- customers
SEGMENT_ACTIONS = {
    "Champions": "Recent repeat buyers. Reward them: early access, loyalty perks, referral codes.",
    "Loyal (going quiet)": "Bought more than once but not lately. Win back with a personal offer.",
    "High-value newcomers": "Big first order, still recent. Push a second purchase within 30 days.",
    "At risk (big spenders)": "Spent a lot once, long ago. Highest-value win-back target.",
    "Recent one-timers": "New, small first order. Onboarding emails and cross-sell suggestions.",
    "Needs attention": "One small order, fading. Low-cost reminders and bestseller emails.",
    "Hibernating": "One small order, long ago. Include only in cheap broad campaigns.",
}
SEGMENT_ORDER = list(SEGMENT_ACTIONS)


@st.cache_data(show_spinner=False)
def rfm_customers(f: Filters) -> pd.DataFrame:
    """One row per customer with R, F, M and a segment (same rules as sql/analysis/06_rfm_segments.sql).
    Recency is measured from the day after the last purchase in the selected period."""
    return _run(f, """
        , stats AS (
            SELECT customer_unique_id,
                   arg_max(customer_state, purchase_ts) AS state,
                   max(purchase_date) AS last_purchase,
                   count(*) AS frequency,
                   sum(gmv) AS monetary
            FROM f_orders GROUP BY customer_unique_id
        ),
        scored AS (
            SELECT *,
                   date_diff('day', last_purchase, (SELECT max(purchase_date) + 1 FROM f_orders)) AS recency_days,
                   ntile(5) OVER (ORDER BY last_purchase ASC, customer_unique_id) AS r_score,
                   ntile(5) OVER (ORDER BY monetary ASC, customer_unique_id)      AS m_score
            FROM stats
        )
        SELECT customer_unique_id, state, last_purchase, recency_days, frequency,
               round(monetary, 2) AS monetary, r_score, m_score,
               CASE
                   WHEN frequency >= 2 AND r_score >= 4 THEN 'Champions'
                   WHEN frequency >= 2                  THEN 'Loyal (going quiet)'
                   WHEN m_score = 5 AND r_score >= 3    THEN 'High-value newcomers'
                   WHEN m_score >= 4 AND r_score <= 2   THEN 'At risk (big spenders)'
                   WHEN r_score >= 4                    THEN 'Recent one-timers'
                   WHEN r_score = 3                     THEN 'Needs attention'
                   ELSE                                      'Hibernating'
               END AS segment
        FROM scored
    """)


@st.cache_data(show_spinner=False)
def cohorts(f: Filters) -> pd.DataFrame:
    """Retention by first-purchase month. The cohort is set by each customer's first
    order in their whole history, so returning customers are never counted as new."""
    return _run(f, """
        , activity AS (
            SELECT DISTINCT customer_unique_id, customer_first_month AS cohort_month,
                   date_diff('month', customer_first_month, purchase_month) AS months_since_first
            FROM f_orders
            WHERE customer_first_month >= (SELECT min(purchase_month) FROM f_orders)
        ),
        sizes AS (
            SELECT cohort_month, count(*) AS cohort_customers
            FROM activity WHERE months_since_first = 0 GROUP BY cohort_month
        )
        SELECT a.cohort_month, s.cohort_customers, a.months_since_first,
               count(*) AS active_customers,
               count(*) / s.cohort_customers AS retention
        FROM activity a JOIN sizes s USING (cohort_month)
        GROUP BY a.cohort_month, s.cohort_customers, a.months_since_first
        ORDER BY a.cohort_month, a.months_since_first
    """)


@st.cache_data(show_spinner=False)
def repeat_stats(f: Filters) -> pd.Series:
    return _run(f, """
        , per_customer AS (
            SELECT customer_unique_id, count(*) AS orders,
                   list_sort(list(purchase_ts)) AS ts
            FROM f_orders GROUP BY customer_unique_id
        )
        SELECT
            count(*)                                          AS customers,
            count(*) FILTER (WHERE orders >= 2)               AS repeat_customers,
            count(*) FILTER (WHERE orders >= 2) / count(*)    AS repeat_rate,
            median(date_diff('day', ts[1], ts[2])) FILTER (WHERE orders >= 2) AS median_days_to_second,
            avg(CASE WHEN date_diff('day', ts[1], ts[2]) = 0 THEN 1.0 ELSE 0 END) FILTER (WHERE orders >= 2)
                                                              AS same_day_repeat_share
        FROM per_customer
    """).iloc[0]


# ---------------------------------------------------------------- delivery
DELAY_BUCKETS = """
    CASE
        WHEN delay_days <= -15 THEN '15+ days early'
        WHEN delay_days <= -8  THEN '8–14 days early'
        WHEN delay_days <= -1  THEN '1–7 days early'
        WHEN delay_days = 0    THEN 'On the day'
        WHEN delay_days <= 3   THEN '1–3 days late'
        WHEN delay_days <= 7   THEN '4–7 days late'
        WHEN delay_days <= 14  THEN '8–14 days late'
        ELSE                        '15+ days late'
    END
"""
DELAY_ORDER = ["15+ days early", "8–14 days early", "1–7 days early", "On the day",
               "1–3 days late", "4–7 days late", "8–14 days late", "15+ days late"]


@st.cache_data(show_spinner=False)
def delivery_buckets(f: Filters) -> pd.DataFrame:
    df = _run(f, f"""
        SELECT {DELAY_BUCKETS} AS bucket,
               count(*) AS orders,
               avg(review_score) AS avg_review,
               avg(CASE WHEN review_score <= 2 THEN 1.0 ELSE 0 END) AS bad_review_rate
        FROM f_orders
        WHERE is_delivered AND review_score IS NOT NULL
        GROUP BY bucket
    """)
    df["share"] = df["orders"] / df["orders"].sum()
    df["bucket"] = pd.Categorical(df["bucket"], DELAY_ORDER, ordered=True)
    return df.sort_values("bucket").reset_index(drop=True)


@st.cache_data(show_spinner=False)
def review_mix(f: Filters) -> pd.DataFrame:
    return _run(f, """
        SELECT CASE WHEN is_late THEN 'Late' ELSE 'On time or early' END AS delivery,
               review_score, count(*) AS orders,
               count(*) / sum(count(*)) OVER (PARTITION BY is_late) AS share
        FROM f_orders
        WHERE is_delivered AND review_score IS NOT NULL
        GROUP BY is_late, review_score
        ORDER BY delivery, review_score
    """)


@st.cache_data(show_spinner=False)
def delivery_summary(f: Filters) -> pd.Series:
    return _run(f, """
        SELECT
            count(*)                                         AS delivered_orders,
            median(delivery_days)                            AS median_delivery_days,
            avg(promised_days)                               AS avg_promised_days,
            avg(CASE WHEN is_late THEN 1.0 ELSE 0 END)       AS late_rate,
            avg(review_score) FILTER (WHERE is_late)         AS review_late,
            avg(review_score) FILTER (WHERE NOT is_late)     AS review_on_time,
            -avg(delay_days) FILTER (WHERE NOT is_late)      AS avg_days_early
        FROM f_orders
        WHERE is_delivered
    """).iloc[0]


@st.cache_data(show_spinner=False)
def routes(f: Filters) -> pd.DataFrame:
    return _run(f, """
        , route AS (
            SELECT order_key, bool_and(seller_state = customer_state) AS same_state
            FROM f_items GROUP BY order_key
        )
        SELECT CASE WHEN r.same_state THEN 'Seller in same state' ELSE 'Seller in another state' END AS route,
               count(*) AS orders,
               avg(o.delivery_days) AS avg_delivery_days,
               avg(CASE WHEN o.is_late THEN 1.0 ELSE 0 END) AS late_rate,
               avg(o.review_score) AS avg_review,
               sum(o.freight_value) / sum(o.order_value) AS freight_share
        FROM f_orders o JOIN route r USING (order_key)
        WHERE o.is_delivered
        GROUP BY ALL
        ORDER BY route DESC
    """)


# ----------------------------------------------------------------- sellers
@st.cache_data(show_spinner=False)
def sellers(f: Filters) -> pd.DataFrame:
    return _run(f, """
        , s AS (
            SELECT seller_id, any_value(seller_state) AS seller_state,
                   count(DISTINCT order_key) AS orders, sum(item_value) AS gmv,
                   count(DISTINCT category) AS categories
            FROM f_items GROUP BY seller_id
        ),
        q AS (
            SELECT i.seller_id, avg(o.review_score) AS avg_review,
                   avg(CASE WHEN o.is_late THEN 1.0 ELSE 0 END) FILTER (WHERE o.is_delivered) AS late_rate,
                   avg(o.delivery_days) AS avg_delivery_days
            FROM (SELECT DISTINCT seller_id, order_key FROM f_items) i
            JOIN f_orders o USING (order_key)
            GROUP BY i.seller_id
        )
        SELECT s.*, q.avg_review, q.late_rate, q.avg_delivery_days,
               row_number() OVER (ORDER BY s.gmv DESC, s.seller_id) AS gmv_rank
        FROM s JOIN q USING (seller_id)
        ORDER BY s.gmv DESC
    """)
