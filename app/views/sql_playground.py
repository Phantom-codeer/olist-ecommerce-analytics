"""SQL playground: visitors run their own read-only SQL on the dashboard's data."""
import duckdb
import streamlit as st

from lib.db import query, run_user_sql
from lib.notes import plural
from lib.ui import lazy_csv, panel_head, sheet

EXAMPLES = {
    "Top 10 categories by revenue": """SELECT category,
       count(DISTINCT order_key)      AS orders,
       round(sum(item_value), 2)      AS revenue_brl
FROM order_items
GROUP BY category
ORDER BY revenue_brl DESC
LIMIT 10;""",
    "Monthly revenue with month-over-month growth (LAG)": """WITH monthly AS (
    SELECT purchase_month, sum(order_value) AS revenue
    FROM orders
    WHERE purchase_month BETWEEN DATE '2017-01-01' AND DATE '2018-08-01'
    GROUP BY purchase_month
)
SELECT purchase_month,
       round(revenue, 2) AS revenue_brl,
       round((revenue / lag(revenue) OVER (ORDER BY purchase_month) - 1) * 100, 1) AS growth_pct
FROM monthly
ORDER BY purchase_month;""",
    "Review score: late vs on-time deliveries": """SELECT CASE WHEN is_late THEN 'late' ELSE 'on time' END AS delivery,
       count(*)                         AS orders,
       round(avg(review_score), 2)      AS avg_review,
       round(100.0 * avg((review_score <= 2)::INT), 1) AS pct_1_or_2_stars
FROM orders
WHERE is_delivered
GROUP BY ALL;""",
    "Best seller in each state (window function)": """WITH seller_revenue AS (
    SELECT seller_state, seller_id, sum(item_value) AS revenue
    FROM order_items
    GROUP BY ALL
)
SELECT seller_state, seller_id, round(revenue, 2) AS revenue_brl
FROM seller_revenue
QUALIFY row_number() OVER (PARTITION BY seller_state ORDER BY revenue DESC) = 1
ORDER BY revenue DESC;""",
    "Customers who ordered 3 or more times": """SELECT customer_unique_id,
       count(*)                     AS orders,
       round(sum(order_value), 2)   AS total_spent_brl,
       min(purchase_date)           AS first_order,
       max(purchase_date)           AS last_order
FROM orders
GROUP BY customer_unique_id
HAVING count(*) >= 3
ORDER BY orders DESC, total_spent_brl DESC;""",
    "Revenue by region (join to states)": """SELECT s.region,
       count(*)                        AS orders,
       round(sum(o.order_value), 2)    AS revenue_brl,
       round(avg(o.delivery_days), 1)  AS avg_delivery_days
FROM orders o
JOIN states s ON s.state = o.customer_state
GROUP BY s.region
ORDER BY revenue_brl DESC;""",
}


def _load_example() -> None:
    st.session_state["sql_text"] = EXAMPLES[st.session_state["sql_example"]]
    st.session_state.pop("sql_result", None)


st.session_state.setdefault("sql_example", next(iter(EXAMPLES)))
st.session_state.setdefault("sql_text", EXAMPLES[st.session_state["sql_example"]])

left, right = st.columns([1.7, 1], gap="medium")
with right, sheet():
    panel_head("Tables", "Valid orders only (canceled / unavailable removed). Dialect: DuckDB (PostgreSQL-like).")
    for table, note in (
        ("orders", "one row per order"),
        ("order_items", "one row per item sold; join on order_key"),
        ("states", "27 Brazilian states, region and map position"),
    ):
        with st.expander(f"`{table}` · {note}"):
            schema = query(f"DESCRIBE {table}")[["column_name", "column_type"]]
            st.dataframe(schema, hide_index=True, width="stretch", height=min(35 * len(schema) + 38, 420))

with left, sheet():
    st.selectbox("Start from an example", list(EXAMPLES), key="sql_example", on_change=_load_example)
    st.text_area("SQL", key="sql_text", height=260, label_visibility="collapsed")
    run = st.button("Run query", type="primary", icon=":material/play_arrow:")
    st.caption("Read-only: one SELECT at a time, no file or network access, max 1,000 rows shown, 15-second limit.")

    if run:
        try:
            df, truncated = run_user_sql(st.session_state["sql_text"])
            st.session_state["sql_result"] = (df, truncated)
        except ValueError as err:
            st.session_state.pop("sql_result", None)
            st.warning(str(err))
        except duckdb.InterruptException:
            st.session_state.pop("sql_result", None)
            st.error("The query took longer than 15 seconds and was stopped.")
        except duckdb.Error as err:
            st.session_state.pop("sql_result", None)
            st.error(f"DuckDB error: {err}")

    if "sql_result" in st.session_state:
        df, truncated = st.session_state["sql_result"]
        st.caption(plural(len(df), "row") + (" (first 1,000 shown)" if truncated else ""))
        st.dataframe(df, hide_index=True, width="stretch")
        st.download_button("Download result (CSV)", lazy_csv(df), file_name="query_result.csv", mime="text/csv",
                           on_click="ignore")
