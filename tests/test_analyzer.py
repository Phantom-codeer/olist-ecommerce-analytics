"""The 'Check your store' engine: column matching, cleaning, analysis, recommendations, Excel report."""
import io
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from lib.analyzer import (DataError, analyze, build_insights, detect_mapping, excel_report,  # noqa: E402
                          filter_lines, prepare, read_file)
from lib.analyzer import india  # noqa: E402
from lib.analyzer.money import group_indian, money  # noqa: E402
from lib.analyzer.prepare import normalise_payment, normalise_status, parse_dates, parse_number  # noqa: E402

SAMPLE = ROOT / "data" / "sample" / "india_d2c_orders_sample.csv"


@pytest.fixture(scope="module")
def sample():
    raw = read_file(SAMPLE.read_bytes(), SAMPLE.name)
    prep = prepare(raw, detect_mapping(list(raw.columns)), today=date(2026, 12, 13))
    r = analyze(prep)
    return raw, prep, r, build_insights(r, prep)


def test_column_matching_for_common_exports():
    amazon = ["Order ID", "Date", "Status", "Fulfilment", "Sales Channel ", "SKU", "Category", "Qty", "Amount",
              "ship-city", "ship-state", "ship-postal-code"]
    m = detect_mapping(amazon)
    assert m == {"order_id": "Order ID", "order_date": "Date", "status": "Status", "channel": "Sales Channel ",
                 "product": "SKU", "category": "Category", "quantity": "Qty", "amount": "Amount",
                 "city": "ship-city", "state": "ship-state", "pincode": "ship-postal-code"}
    uci = detect_mapping(["InvoiceNo", "StockCode", "Description", "Quantity", "InvoiceDate", "UnitPrice", "CustomerID"])
    assert uci["order_date"] == "InvoiceDate" and uci["unit_price"] == "UnitPrice" and uci["customer_id"] == "CustomerID"
    olist = detect_mapping(["order_purchase_timestamp", "order_delivered_customer_date", "order_estimated_delivery_date"])
    assert olist == {"order_date": "order_purchase_timestamp", "delivered_date": "order_delivered_customer_date",
                     "promised_date": "order_estimated_delivery_date"}


def test_parsing_indian_formats():
    assert parse_number(pd.Series(["₹1,23,456.50", "Rs. 499", "(250)", "abc"])).tolist()[:3] == [123456.5, 499.0, -250.0]
    dates, fmt = parse_dates(pd.Series(["05/01/2024", "06/01/2024"]))  # ambiguous: day first wins
    assert dates.iloc[0] == pd.Timestamp(2024, 1, 5) and "day first" in fmt
    dates, fmt = parse_dates(pd.Series(["04-30-22", "12-31-22"]))  # only month-first fits
    assert dates.iloc[0] == pd.Timestamp(2022, 4, 30) and "month first" in fmt
    assert [normalise_payment(v) for v in ["GPay", "Cash on Delivery", "credit_card", "No Cost EMI"]] == \
        ["UPI", "COD", "Credit card", "EMI / Pay later"]
    assert [normalise_status(v) for v in ["Shipped - Delivered to Buyer", "Shipped - Returned to Seller", "RTO",
                                          "canceled", "Shipped - Out for Delivery"]] == \
        ["Delivered", "Returned", "Returned", "Cancelled", "In transit"]


def test_indian_reference_data():
    assert [india.state_code(v) for v in ["MAHARASHTRA", "mh", "Orissa", "New Delhi", "J&K", "APO"]] == \
        ["MH", "MH", "OD", "DL", "JK", None]
    assert [india.state_from_pin(p) for p in ["400001", "403001", "560001", "781001"]] == ["MH", "GA", "KA", "AS"]
    assert india.city_tier(india.clean_city("BANGALORE")) == "Tier 1"
    assert india.city_tier("Jaipur") == "Tier 2" and india.city_tier("Satara") == "Tier 3"
    assert group_indian(12345678) == "1,23,45,678"
    assert money(22873986) == "₹2.29 Cr" and money(386123) == "₹3.9 L" and money(84512) == "₹84,512"


def test_sample_is_cleaned_and_reconciles(sample):
    raw, prep, r, _ = sample
    q = prep.quality.set_index("check")["rows"]
    # the 6 rows with a blank date get the date of their order's other rows, which makes them
    # exact copies of a row already there, so they go with the 25 plain duplicates
    assert q["Order details copied from the order's first row"] == 6
    assert q["Removed: exact duplicate rows"] == 31 and "Removed: order date missing or unreadable" not in q
    assert len(prep.lines) == len(raw) - 31
    assert prep.lines["state"].notna().all()  # blanks filled from the PIN code
    # net revenue = gross minus failed orders, and equals the line-level sum of successful lines
    ok = prep.lines[~prep.lines["failed"]]
    assert r.kpis["net_revenue"] == pytest.approx(ok["amount"].sum())
    assert r.kpis["orders"] == prep.lines["order_id"].nunique()
    assert r.monthly["net_revenue"].sum() == pytest.approx(r.kpis["net_revenue"])
    assert r.segments["customers"].sum() == r.repeat["customers"]


def test_recommendations_find_the_built_in_patterns(sample):
    *_, items = sample
    keys = {i.key for i in items}
    assert {"cod_rto", "late_delivery", "festive", "retention", "tiers"} <= keys
    assert items[0].priority == "High"
    priorities = [("action", "strength", "data").index(i.kind) * 10 + ["High", "Medium", "Low"].index(i.priority)
                  for i in items]
    assert priorities == sorted(priorities)


def test_minimal_file_still_works():
    raw = pd.DataFrame({"Date": ["2025-01-05", "2025-02-10", "2025-02-11", "bad"], "Sales": ["₹500", "1,200", "300", "9"]})
    prep = prepare(raw, detect_mapping(list(raw.columns)))
    r = analyze(prep)
    assert r.kpis["orders"] == 3 and r.kpis["net_revenue"] == 2000
    items = build_insights(r, prep)
    assert any(i.key == "data_gaps" for i in items)  # tells the user which columns to add


def test_missing_required_columns_is_a_friendly_error():
    with pytest.raises(DataError):
        prepare(pd.DataFrame({"x": [1], "y": [2]}), {})


def test_filters_and_excel_report(sample):
    _, prep, r, items = sample
    sub = filter_lines(prep.lines, date(2026, 1, 1), date(2026, 3, 31), ["Assam"], None)
    assert set(sub["state"]) == {"Assam"} and sub["order_ts"].max() < pd.Timestamp(2026, 4, 1)
    xlsx = excel_report(r, items, prep, SAMPLE.name)
    book = pd.ExcelFile(io.BytesIO(xlsx))
    assert book.sheet_names[:2] == ["Recommendations", "Summary"] and "About" in book.sheet_names
    assert len(pd.read_excel(book, "Recommendations")) == len(items)


def test_excel_upload_roundtrip(tmp_path):
    df = pd.DataFrame({"Order Date": pd.to_datetime(["2025-03-01", "2025-03-02"]), "Amount": [100.0, 250.0],
                       "Payment Mode": ["UPI", "COD"]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    raw = read_file(buf.getvalue(), "orders.xlsx")
    prep = prepare(raw, detect_mapping(list(raw.columns)))
    assert prep.date_format_used in ("Excel dates", "dates stored as dates")
    assert analyze(prep).kpis["cod_share"] == 0.5


def test_non_indian_money_uses_thousands():
    # K must mean thousands: 60,224 is $60.2K, not $6.0K
    assert [money(v, "USD") for v in (9_999, 60_224, 123_456, 999_960, 2.6e6)] == \
        ["$9,999", "$60.2K", "$123.5K", "$1.0M", "$2.6M"]
    assert money(-60_224, "GBP") == "-£60.2K" and money(-84_512) == "-₹84,512"


def test_european_decimal_comma():
    assert parse_number(pd.Series(["12,50", "7,25", "1.234,00"])).tolist() == [12.5, 7.25, 1234.0]
    assert parse_number(pd.Series(["1,234", "1,00,000", "499"])).tolist() == [1234.0, 100000.0, 499.0]


@pytest.mark.parametrize("frame", [
    pd.DataFrame({"Order Date": ["01-01-2025", "02-01-2025"], "Amount": [100, 200]}),  # only two columns
    pd.DataFrame({"Order Date": ["01-01-2025"], "Amount": [100]}),                       # a single row
])
def test_small_files_produce_a_report(frame):
    # pandas 3 keeps blanks missing after astype(str); empty report columns must not crash the width code
    raw = read_file(frame.to_csv(index=False).encode(), "tiny.csv")
    prep = prepare(raw, detect_mapping(list(raw.columns)), today=date(2026, 12, 13))
    r = analyze(prep)
    assert excel_report(r, build_insights(r, prep), prep, "tiny.csv")[:2] == b"PK"


def test_all_rows_removed_names_the_reason():
    raw = read_file(b"Order Date,Amount\n01-01-2025,-5\n02-01-2025,-7\n", "refunds.csv")
    with pytest.raises(DataError, match="negative amount"):
        prepare(raw, detect_mapping(list(raw.columns)), today=date(2026, 12, 13))


def test_shopify_order_export_columns():
    cols = ["Name", "Email", "Financial Status", "Fulfillment Status", "Total", "Created at", "Lineitem quantity",
            "Lineitem name", "Lineitem price", "Billing Zip", "Billing Province", "Shipping City", "Shipping Zip",
            "Shipping Province", "Payment Method"]
    m = detect_mapping(cols)
    assert m["state"] == "Shipping Province" and m["pincode"] == "Shipping Zip"
    assert m["quantity"] == "Lineitem quantity" and m["unit_price"] == "Lineitem price" and m["product"] == "Lineitem name"
