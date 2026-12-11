"""Step 5: export small, compressed Parquet files for the web app.

The full warehouse (~100 MB with geolocation) is too big to ship with a web app,
and the app does not need staging tables. These files hold only valid orders and
the columns the dashboard uses, so they fit comfortably in a GitHub repository.

Run on its own with:  python -m pipeline.export_app_data
"""
import json
from datetime import datetime, timezone

from pipeline import config
from pipeline.sql_runner import connect

EXPORTS = {
    "orders": """
        SELECT
            order_key, customer_unique_id, customer_state,
            purchase_ts, purchase_date, purchase_month,
            item_count, items_value, freight_value, order_value,
            main_payment_type, installments, review_score,
            is_delivered, delivery_days, promised_days, delay_days, is_late,
            customer_order_seq, customer_first_month
        FROM core.fact_orders
        WHERE is_valid_order
        ORDER BY order_key
    """,
    "order_items": """
        SELECT order_key, order_item_id, category, seller_id, seller_state,
               price, freight_value, item_value
        FROM core.fact_order_items
        WHERE is_valid_order
        ORDER BY order_key, order_item_id
    """,
    "states": "SELECT * FROM core.dim_states ORDER BY state",
}


def export() -> dict[str, int]:
    config.APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with connect(read_only=True) as con:
        for name, sql in EXPORTS.items():
            path = config.APP_DATA_DIR / f"{name}.parquet"
            con.execute(f"COPY ({sql}) TO '{path.as_posix()}' (FORMAT parquet, COMPRESSION zstd)")
            counts[name] = con.execute(f"SELECT count(*) FROM read_parquet('{path.as_posix()}')").fetchone()[0]
            print(f"  {path.name:<22} {counts[name]:>8,} rows  {path.stat().st_size / 1e6:6.2f} MB")

    metadata = {
        "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "Olist Brazilian E-Commerce Public Dataset (Kaggle, CC BY-NC-SA 4.0)",
        "analysis_start": config.ANALYSIS_START.isoformat(),
        "analysis_end": config.ANALYSIS_END.isoformat(),
        "row_counts": counts,
    }
    (config.APP_DATA_DIR / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return counts


if __name__ == "__main__":
    export()
