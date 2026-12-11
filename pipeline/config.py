"""Central paths and settings for the data pipeline.

Every script imports its paths from here, so the project works no matter
which folder you run it from.
"""
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = ROOT / "data" / "raw"              # the 9 original Olist CSV files (not committed to git)
WAREHOUSE_DIR = ROOT / "data" / "warehouse"  # local DuckDB database (not committed to git)
WAREHOUSE_PATH = WAREHOUSE_DIR / "olist.duckdb"
APP_DATA_DIR = ROOT / "data" / "app"         # small Parquet files the web app reads (committed to git)

SQL_DIR = ROOT / "sql"
ANALYSIS_SQL_DIR = SQL_DIR / "analysis"
RESULTS_DIR = ROOT / "reports" / "results"   # CSV output of every analysis query

# Kaggle's public download link for the dataset (no login needed).
DATASET_URL = "https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce"

RAW_FILES = [
    "olist_customers_dataset.csv",
    "olist_geolocation_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_orders_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "product_category_name_translation.csv",
]

# The raw data runs from Sep 2016 to Oct 2018, but only Jan 2017 - Aug 2018 is complete.
# 2016 has a few hundred test-like orders (and no orders at all in Nov 2016), and the
# data export stops in early Sep 2018. Trends outside this window would be misleading.
ANALYSIS_START = date(2017, 1, 1)
ANALYSIS_END = date(2018, 8, 31)
