"""Olist E-Commerce Analytics: Streamlit entry point.

Run locally:   streamlit run app/streamlit_app.py
Deploy:        Streamlit Community Cloud -> main file path = app/streamlit_app.py
"""
import json

import streamlit as st

from lib.db import APP_DATA_DIR
from lib.filters import filter_bar, scope
from lib.ui import page_header, sidebar_brand, start_page

st.set_page_config(
    page_title="Olist E-Commerce Analytics",
    page_icon=":material/insights:",
    layout="wide",
    initial_sidebar_state="auto",
)

PAGES = {
    "Your store": [
        st.Page("views/analyze.py", title="Check your store", icon=":material/upload_file:"),
    ],
    "Olist case study (Brazil)": [
        st.Page("views/overview.py", title="Executive overview", icon=":material/dashboard:", default=True),
        st.Page("views/sales.py", title="Sales & products", icon=":material/shopping_bag:"),
        st.Page("views/customers.py", title="Customers & RFM", icon=":material/group:"),
        st.Page("views/delivery.py", title="Delivery & reviews", icon=":material/local_shipping:"),
        st.Page("views/sellers.py", title="Sellers", icon=":material/storefront:"),
    ],
    "Explore": [
        st.Page("views/sql_playground.py", title="SQL playground", icon=":material/terminal:"),
        st.Page("views/about.py", title="About & methodology", icon=":material/info:"),
    ],
}
SUBTITLES = {
    "Check your store": "Upload your orders and see what's working, what's costing you money and what to do next. "
                        "Made for Indian online stores (₹, states, COD and RTO, Diwali); works anywhere.",
    "Executive overview": "How big is the business, is it growing, and how happy are customers?",
    "Sales & products": "Which categories, payment habits and shopping hours drive revenue.",
    "Customers & RFM": "Who buys again, who is slipping away, and which customers to target next.",
    "Delivery & reviews": "How delivery speed and broken delivery promises shape review scores.",
    "Sellers": "How revenue is spread across sellers, and which sellers hurt the customer experience.",
    "SQL playground": "Query the same data the dashboard uses, with your own SQL.",
    "About & methodology": "How the data was cleaned, modelled and analysed.",
}
FILTERED_PAGES = {page.title for page in PAGES["Olist case study (Brazil)"]}

page = st.navigation(PAGES)
start_page()

with st.sidebar:
    meta = []
    meta_path = APP_DATA_DIR / "metadata.json"
    if meta_path.exists():
        info = json.loads(meta_path.read_text(encoding="utf-8"))
        meta = [f"{info['row_counts']['orders']:,} orders", f"Refreshed {info['built_at_utc'][:10]}"]
    sidebar_brand(
        "Olist E-Commerce Analytics",
        "A case study on ~100k real orders from a Brazilian marketplace (2016–2018), and a tool that "
        "analyses your own store's orders.",
        meta,
    )

header = st.empty()
if page.title in FILTERED_PAGES:
    with st.container(key="filterbar"):
        filters = filter_bar()
    st.session_state["filters"] = filters
    page_header(page.title, SUBTITLES.get(page.title, ""), scope(filters), where=header)
else:
    page_header(page.title, SUBTITLES.get(page.title, ""), where=header)

page.run()
