"""About & methodology: how the data was built, so anyone can check the numbers."""
from pathlib import Path

import pandas as pd
import streamlit as st

# After you push the project to GitHub, put your repository link here.
GITHUB_URL = "https://github.com/Phantom-codeer/olist-ecommerce-analytics"

QUALITY_REPORT = Path(__file__).resolve().parents[2] / "reports" / "results" / "data_quality_report.csv"

st.markdown(
    """
**Business problem.** Olist is a Brazilian marketplace that connects small sellers to big online stores.
Leadership wants to know where revenue comes from, why some customers leave bad reviews, and which
customers and sellers to focus on. This app answers those questions from ~100k real orders (Sep 2016 – Sep 2018).
"""
)
if GITHUB_URL:
    st.markdown(f"**Source code, SQL and full write-up:** [{GITHUB_URL}]({GITHUB_URL})")

st.subheader("How the data flows")
st.graphviz_chart(
    """
digraph {
  rankdir=LR; bgcolor="transparent";
  node [shape=box, style="rounded,filled", fillcolor="#e8f1fd", color="#9fc5f7", fontcolor="#1d1d1f", fontname="Inter", fontsize=11];
  edge [color="#6e6e73"];
  raw [label="Kaggle\\n9 raw CSV files\\n(~1.5M rows)"];
  stg [label="DuckDB staging\\ntyped + cleaned\\n(01_staging.sql)"];
  core [label="Star schema\\nfacts + dimensions\\n(02_core_model.sql)"];
  dq [label="19 data quality checks\\n(03_quality_checks.sql)"];
  an [label="12 analysis queries\\n→ reports/results/*.csv"];
  pq [label="Parquet export\\n(~5 MB)"];
  app [label="Streamlit app\\nDuckDB in memory\\n+ Plotly charts"];
  raw -> stg -> core -> dq; core -> an; core -> pq -> app;
}
""",
    width="stretch",
)

st.subheader("Data model")
st.caption("A star schema: two fact tables (orders, items) surrounded by the dimensions they are sliced by.")
st.graphviz_chart(
    """
digraph {
  rankdir=LR; bgcolor="transparent"; nodesep=0.35; ranksep=0.9;
  node [shape=record, style="filled", fillcolor="#ffffff", color="#d2d2d7", fontcolor="#1d1d1f", fontname="Inter", fontsize=12];
  edge [color="#6e6e73", arrowhead=crow];
  dc  [label="dim_customers|customer_unique_id\\l home_state\\l order_count\\l lifetime_value\\l"];
  dst [label="dim_states|state\\l state_name · region\\l lat · lng\\l"];
  fo  [label="fact_orders (1 row per order)|order_key\\l customer_unique_id\\l purchase_ts\\l order_value · freight_value\\l review_score\\l delivery_days · delay_days\\l is_late\\l", fillcolor="#e8f1fd"];
  fi  [label="fact_order_items (1 row per item)|order_key\\l product_id · seller_id\\l category\\l price · freight_value\\l", fillcolor="#e8f1fd"];
  dp  [label="dim_products|product_id\\l category\\l weight · volume\\l"];
  ds  [label="dim_sellers|seller_id\\l seller_state\\l"];
  dc -> fo; dst -> fo; fo -> fi; dp -> fi; ds -> fi;
}
""",
    width="stretch",
)

st.subheader("Metric definitions")
st.dataframe(
    pd.DataFrame(
        [
            ("Revenue (GMV)", "Item price + freight for valid orders. Valid = not canceled/unavailable and has at least one item."),
            ("Orders", "Count of valid orders."),
            ("Customers", "Distinct customer_unique_id. Olist gives every order a new customer_id, so that column cannot count people."),
            ("Avg order value", "Revenue ÷ orders."),
            ("Late delivery", "Delivered after the estimated delivery date shown at checkout (compared by calendar day)."),
            ("Delivery time", "Days from purchase to delivery at the customer's door."),
            ("Review score", "1–5 stars. When an order has several reviews, the latest answer is used."),
            ("Repeat rate", "Share of customers with 2+ valid orders in the selected period."),
            ("RFM segment", "Recency & Monetary quintiles (NTILE 5) + one-time vs repeat. Rules in sql/analysis/06_rfm_segments.sql."),
            ("Cohort retention", "Share of customers whose first-ever order was in month M who order again N months later."),
        ],
        columns=["Metric", "Definition"],
    ),
    hide_index=True, width="stretch",
)

st.subheader("Cleaning decisions")
st.markdown(
    """
- **Analysis window Jan 2017 – Aug 2018.** 2016 has only ~330 orders (none in Nov 2016), and the export stops in
  early Sep 2018. Including them would distort trends. The filter still lets you see them.
- **Real customers, not order IDs.** All customer metrics use `customer_unique_id`.
- **Duplicate reviews** (547 orders) keep the most recent answer.
- **Missing categories** (610 products) become "Unknown"; two categories missing from Olist's translation file were translated by hand.
- **GPS outliers:** 42 geolocation points outside Brazil's borders were dropped before computing state positions.
- **8 "delivered" orders without a delivery date** are left out of delivery metrics only.
- **Category filter** counts only the matching items' revenue, not the whole basket.
"""
)

st.subheader("Data quality checks (latest pipeline run)")
if QUALITY_REPORT.exists():
    st.dataframe(pd.read_csv(QUALITY_REPORT), hide_index=True, width="stretch",
                 column_config={"failing_rows": st.column_config.NumberColumn("Failing rows", format="%d")})
else:
    st.caption("Run the pipeline to generate reports/results/data_quality_report.csv.")

st.caption(
    "Data: Olist Brazilian E-Commerce Public Dataset, Kaggle (CC BY-NC-SA 4.0). Customer and seller IDs are "
    "anonymised by Olist. Built with DuckDB, pandas, Plotly and Streamlit."
)
