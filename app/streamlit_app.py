"""Olist E-Commerce Analytics: Streamlit entry point.

Run locally:   streamlit run app/streamlit_app.py
Deploy:        Streamlit Community Cloud -> main file path = app/streamlit_app.py
"""
import json

import streamlit as st

from lib.db import APP_DATA_DIR
from lib.filters import describe, filter_bar

st.set_page_config(
    page_title="Olist E-Commerce Analytics",
    page_icon=":material/insights:",
    layout="wide",
    initial_sidebar_state="expanded",
)

PAGES = {
    "Dashboard": [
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
    "Executive overview": "How big is the business, is it growing, and how happy are customers?",
    "Sales & products": "Which categories, payment habits and shopping hours drive revenue.",
    "Customers & RFM": "Who buys again, who is slipping away, and which customers marketing should target.",
    "Delivery & reviews": "How delivery speed and broken delivery promises shape review scores.",
    "Sellers": "How revenue is spread across sellers, and which sellers hurt the customer experience.",
    "SQL playground": "Query the same data the dashboard uses, with your own SQL.",
    "About & methodology": "How the data was cleaned, modelled and analysed.",
}
FILTERED_PAGES = {page.title for page in PAGES["Dashboard"]}

page = st.navigation(PAGES)


with st.sidebar:
    st.markdown("### Olist E-Commerce Analytics")
    st.caption(
        "End-to-end analytics on ~100k real orders from Olist, a Brazilian online marketplace (2016–2018). "
        "SQL (DuckDB) · Python · Streamlit."
    )
    meta_path = APP_DATA_DIR / "metadata.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        st.caption(f"Data refreshed {meta['built_at_utc'][:10]} · {meta['row_counts']['orders']:,} orders")
    st.caption("Data: [Olist on Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) "
               "(CC BY-NC-SA 4.0). Amounts in Brazilian reais (R$).")

st.title(page.title)
st.caption(SUBTITLES.get(page.title, ""))

if page.title in FILTERED_PAGES:
    with st.container(border=True):
        filters = filter_bar()
        st.caption(f"Showing: {describe(filters)}")
    st.session_state["filters"] = filters

page.run()
