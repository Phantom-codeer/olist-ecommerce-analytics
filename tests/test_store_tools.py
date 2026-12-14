"""Privacy, profit, export detection and month-by-month comparison for 'Check your store'."""
import io
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from lib.analyzer import DataError, Settings, analyze, build_insights, excel_report, prepare, read_file  # noqa: E402
from lib.analyzer.compare import (compare, merge_saved, monthly_summary, period_totals, read_snapshot,  # noqa: E402
                                  to_snapshot)
from lib.analyzer.prepare import fill_within_orders, normalise_payment, normalise_status, parse_dates  # noqa: E402
from lib.analyzer.privacy import contact_kind, is_personal_column, mask_frame, mask_value, pseudonymise  # noqa: E402
from lib.analyzer.profit import Costs, default_costs, profit  # noqa: E402
from lib.analyzer.sources import AMAZON_AMOUNT_COLUMN, SHOPIFY_STATUS_COLUMN, adapt, detect_source, suggest  # noqa: E402

TODAY = date(2026, 12, 13)


def _prep(df: pd.DataFrame, settings: Settings = Settings()):
    """Read a frame the way the app does: detect the export, adapt it, match columns, prepare."""
    src = detect_source(df.columns)
    raw = adapt(df, src)
    mapping, level = suggest(raw, src)
    settings = Settings(settings.market, settings.currency, settings.date_format, level, settings.privacy)
    return src, mapping, prepare(raw, mapping, settings, today=TODAY)


# ------------------------------------------------------------------ privacy
def test_customer_ids_become_codes_and_contacts_stay_in_memory():
    df = pd.DataFrame({"order_id": ["A", "B", "C", "D"],
                       "order_date": ["2025-03-02", "2025-01-05", "2025-02-01", "2025-03-09"],
                       "customer": ["priya@example.com", "+91 98765 43210", "PRIYA@example.com ", "98765 43210"],
                       "amount": [500, 300, 200, 100]})
    _, _, prep = _prep(df)
    ids = prep.lines.set_index("order_id")["customer_id"]
    # numbered by first order date, the same person written two ways gets one code
    assert ids["B"] == ids["D"] == "C00001" and ids["C"] == ids["A"] == "C00002"
    assert set(prep.contacts) == {"C00001", "C00002"} and "@" in prep.contacts["C00002"]
    assert not prep.lines["customer_id"].str.contains("@|98765").any()
    r = analyze(prep)
    assert not r.orders["customer_id"].astype(str).str.contains("@|98765").any()
    assert not r.rfm["customer_id"].astype(str).str.contains("@|98765").any()
    # switching privacy off keeps the IDs (scripts and tests that need them)
    _, _, raw_prep = _prep(df, Settings(privacy=False))
    assert raw_prep.contacts == {} and raw_prep.lines["customer_id"].str.contains("@").any()


def test_pseudonymise_and_contact_kind():
    coded, lookup = pseudonymise(pd.Series(["x", None, "y", "x"]))
    assert coded.fillna("-").tolist() == ["C00001", "-", "C00002", "C00001"]
    assert lookup == {"C00001": "x", "C00002": "y"}
    assert contact_kind({"C1": "a@b.com", "C2": "c@d.in"}) == "e-mail"
    assert contact_kind({"C1": "9876543210"}) == "phone" and contact_kind({}) == "customer ID"


def test_previews_hide_personal_details():
    df = pd.DataFrame({"Billing Name": ["Priya Sharma"], "Shipping Address1": ["12 MG Road"],
                       "Email": ["priya.s@gmail.com"], "Phone": [9876543210], "Lineitem name": ["Kurta"],
                       "Notes": ["call 98765 43210"], "Total": [999.0], "Qty": [2]})
    out = mask_frame(df).iloc[0]
    assert out["Billing Name"] == "P•••" and out["Shipping Address1"] == "1•••"
    assert out["Email"] == "pr•••@gmail.com" and out["Phone"] == "98•••••210"
    assert out["Notes"] == "call 98•••••210"
    assert out["Lineitem name"] == "Kurta" and out["Total"] == 999.0 and out["Qty"] == 2
    assert mask_value("+91 98765 43210") == "98•••••210" and mask_value("Kurta") == "Kurta"
    assert is_personal_column("Shipping Name") and not is_personal_column("Product Name")


# ----------------------------------------------------------- status, payment
def test_status_and_payment_rules():
    assert normalise_status("unfulfilled") == "Processing" and normalise_status("partially_fulfilled") == "Processing"
    assert normalise_status("fulfilled") == "Delivered" and normalise_status("Shipped - Delivered to Buyer") == "Delivered"
    assert normalise_status("failed") == "Cancelled" and normalise_status("voided") == "Cancelled"
    assert normalise_status("RTO_COMPLETE") == "Returned" and normalise_status("READY_TO_SHIP") == "Processing"
    assert normalise_payment("Razorpay Secure (UPI, Cards, Wallets, NetBanking)") == "Prepaid (other)"
    assert normalise_payment("Cash on Delivery (COD)") == "COD" and normalise_payment("GPay") == "UPI"


def test_times_with_an_offset_become_indian_time():
    s, _ = parse_dates(pd.Series(["2024-01-05T04:52:11+00:00", "2024-01-06T18:30:00+00:00"]), tz="Asia/Kolkata")
    assert s.tolist() == [pd.Timestamp("2024-01-05 10:22:11"), pd.Timestamp("2024-01-07 00:00:00")]
    s, _ = parse_dates(pd.Series(["2024-01-05T04:52:11+00:00"]))  # other markets: keep the written time
    assert s.iloc[0] == pd.Timestamp("2024-01-05 04:52:11")


def test_order_details_are_copied_within_an_order_but_never_overwritten():
    raw = pd.DataFrame({"id": ["1", "1", "1", "2"], "date": ["2025-01-01", None, "2025-01-09", None],
                        "pay": ["COD", "", "UPI", None]})
    out, n = fill_within_orders(raw, {"order_id": "id", "order_date": "date", "payment": "pay"})
    assert out["date"].fillna("-").tolist() == ["2025-01-01", "2025-01-01", "2025-01-09", "-"]
    assert out["pay"].fillna("-").tolist() == ["COD", "COD", "UPI", "-"] and n == 1


# ------------------------------------------------------------ known exports
SHOPIFY = pd.DataFrame({
    "Name": ["#1001", "#1001", "#1002", "#1003", "#1004", "#1005"],
    "Email": ["priya@example.com", "", "raj@example.com", "priya@example.com", "anu@example.com", "raj@example.com"],
    "Financial Status": ["paid", "", "pending", "refunded", "voided", "paid"],
    "Fulfillment Status": ["fulfilled", "", "unfulfilled", "fulfilled", "unfulfilled", "unfulfilled"],
    "Total": ["1580.00", "", "999.00", "650.00", "500.00", "1200.00"],
    "Created at": ["2025-10-05 19:42:11 +0530", "", "2025-10-06 11:05:00 +0530", "2025-11-02 09:00:00 +0530",
                   "2025-11-03 10:00:00 +0530", "2025-11-20 21:15:00 +0530"],
    "Lineitem quantity": [1, 2, 1, 1, 1, 2],
    "Lineitem name": ["Cotton Kurta", "Ethnic Dupatta", "Wireless Earbuds", "Cotton Kurta", "Saree", "Dupatta"],
    "Lineitem price": [899, 399, 999, 650, 500, 600],
    "Lineitem discount": [0, 80, 0, 0, 0, 0],
    "Shipping City": ["Jaipur", "", "Patna", "Jaipur", "Pune", "Patna"],
    "Shipping Zip": ["302001", "", "800001", "302001", "411001", "800001"],
    "Shipping Province": ["RJ", "", "BR", "RJ", "MH", "BR"],
    "Cancelled at": ["", "", "", "", "2025-11-03 12:00:00 +0530", ""],
    "Payment Method": ["Razorpay Secure (UPI, Cards, Wallets, NetBanking)", "", "Cash on Delivery (COD)",
                       "Razorpay Secure (UPI, Cards, Wallets, NetBanking)", "Cash on Delivery (COD)",
                       "Cash on Delivery (COD)"],
    "Lineitem fulfillment status": ["fulfilled", "fulfilled", "pending", "fulfilled", "pending", "pending"],
})


def test_shopify_export_is_recognised_and_read_correctly():
    src, mapping, prep = _prep(SHOPIFY)
    assert src.key == "shopify"
    assert mapping["order_id"] == "Name" and mapping["unit_price"] == "Lineitem price"
    assert mapping["status"] == SHOPIFY_STATUS_COLUMN and "amount" not in mapping
    lines = prep.lines.set_index(["order_id", "product"])
    # the second line of #1001 has no date, customer or address in the export: they come from the first line
    second = lines.loc[("#1001", "Ethnic Dupatta")]
    assert second["order_ts"] == pd.Timestamp("2025-10-05 19:42:11") and second["customer_id"] == "C00001"
    assert second["state"] == "Rajasthan" and second["payment"] == "Prepaid (other)"
    # revenue is line price x quantity minus the line discount (shipping and tax in Total are left out)
    assert second["amount"] == pytest.approx(2 * 399 - 80)
    outcome = prep.lines.groupby("order_id")["outcome"].first()
    assert outcome["#1001"] == "Delivered" and outcome["#1002"] == "Processing"
    assert outcome["#1003"] == "Returned" and outcome["#1004"] == "Cancelled"


AMAZON = pd.DataFrame({
    "amazon-order-id": ["171-1", "171-2", "171-2"],
    "purchase-date": ["2025-10-05T04:52:11+00:00", "2025-10-06T18:40:00+00:00", "2025-10-06T18:40:00+00:00"],
    "order-status": ["Shipped", "Cancelled", "Cancelled"],
    "product-name": ["Kurta", "Earbuds", "Cable"], "sku": ["K1", "E1", "C1"],
    "item-status": ["Shipped", "Cancelled", "Cancelled"],
    "quantity": [2, 1, 3], "currency": ["INR"] * 3,
    "item-price": ["1798.00", "999.00", "597.00"], "item-promotion-discount": ["-100.00", "0", "0"],
    "ship-city": ["JAIPUR", "PATNA", "PATNA"], "ship-state": ["RAJASTHAN", "BIHAR", "BIHAR"],
    "ship-postal-code": ["302001", "800001", "800001"], "sales-channel": ["Amazon.in"] * 3,
})


def test_amazon_item_price_is_the_line_total_and_times_are_indian():
    src, mapping, prep = _prep(AMAZON, Settings(market="India"))
    assert src.key == "amazon" and mapping["amount"] == AMAZON_AMOUNT_COLUMN and "unit_price" not in mapping
    first = prep.lines.set_index("order_id").loc["171-1"]
    assert first["amount"] == pytest.approx(1798 - 100)  # the line total less its promotion, not 2 x 1798
    assert first["order_ts"] == pd.Timestamp("2025-10-05 10:22:11")  # UTC -> IST
    assert prep.lines.set_index("product").loc["Earbuds", "outcome"] == "Cancelled"


@pytest.mark.parametrize("header, key", [
    ("Order Number,Order Status,Order Date,Email (Billing),Payment Method Title,Item Name,Quantity (- Refund),"
     "Item Cost,Order Total Amount", "woocommerce"),
    ("Date,Order #,Status,Customer,Customer type,Product(s),Items sold,Coupon(s),Net Sales", "woocommerce_analytics"),
    ("Ordered On,Shipment ID,ORDER ITEM ID,Order Id,Order State,FSN,SKU,Product,Invoice Amount,Quantity,City,State,"
     "PIN Code", "flipkart"),
    ("Reason for Credit Entry,Sub Order No,Order Date,Customer State,Product Name,SKU,Quantity,"
     "Supplier Discounted Price (Incl GST and Commision)", "meesho"),
])
def test_other_exports_are_recognised(header, key):
    src = detect_source(header.split(","))
    assert src is not None and src.key == key
    mapping, _ = suggest(pd.DataFrame(columns=header.split(",")), src)
    assert "order_date" in mapping and ({"amount", "unit_price"} & set(mapping))
    assert src.checked == (key not in ("flipkart", "meesho"))


def test_a_plain_spreadsheet_is_not_mistaken_for_a_platform_export():
    cols = ["order_id", "order_date", "customer_id", "product", "quantity", "unit_price", "amount",
            "payment_method", "order_status"]
    assert detect_source(cols) is None


# ------------------------------------------------------------------- profit
def _profit_fixture():
    raw = pd.DataFrame({
        "order_id": ["A", "B", "C", "D", "E"],
        "date": ["2025-01-01", "2025-01-10", "2025-01-15", "2025-01-20", "2025-01-31"],
        "amount": ["1000", "500", "800", "600", "400"],
        "payment": ["COD", "UPI", "COD", "UPI", "COD"],
        "status": ["Delivered", "Delivered", "RTO", "Cancelled", "Lost in transit"],
        "category": ["Fashion", "Fashion", "Electronics", "Fashion", "Electronics"]})
    mapping = {"order_id": "order_id", "order_date": "date", "amount": "amount", "payment": "payment",
               "status": "status", "category": "category"}
    return prepare(raw, mapping, today=TODAY)


def test_profit_per_order_matches_hand_calculation():
    prep = _profit_fixture()
    costs = Costs(product_cost_pct=0.5, shipping=60, return_shipping=50, cod_fee=30, payment_fee_pct=0.02,
                  unsellable_pct=0.1, ads_per_month=310, category_cost_pct=(("Electronics", 0.7),))
    pr = profit(prep, prep.lines, costs)
    got = pr.orders.set_index("order_id")["contribution"].round(6).to_dict()
    assert got == {"A": 1000 - 500 - 60 - 30,             # delivered COD
                   "B": 500 - 250 - 60 - 0.02 * 500,       # delivered prepaid
                   "C": -(60 + 50 + 0.1 * 800 * 0.7),      # COD refused at the door (RTO)
                   "D": 0.0,                               # cancelled before dispatch
                   "E": -(60 + 400 * 0.7)}                 # lost: shipping + the goods
    t = pr.totals
    assert t["revenue"] == 1500 and t["ads"] == pytest.approx(310) and t["profit"] == pytest.approx(84 - 310)
    assert pr.waterfall["amount"].sum() == pytest.approx(t["profit"])
    assert pr.by_month["profit"].sum() == pytest.approx(t["profit"])
    bp = pr.by_payment.set_index("name")
    assert bp.loc["COD", "per_order_placed"] == pytest.approx((410 - 166 - 340) / 3)
    cats = pr.by_category.set_index("name")["contribution"]
    assert cats.sum() == pytest.approx(t["contribution"]) and cats["Electronics"] < 0 < cats["Fashion"]


def test_profit_advice_only_appears_once_costs_are_entered():
    prep = _profit_fixture()
    r = analyze(prep)
    pr = profit(prep, prep.lines, Costs(product_cost_pct=0.9, ads_per_month=5000))
    assert not [i for i in build_insights(r, prep) if i.area == "Profit"]
    advice = [i for i in build_insights(r, prep, pr) if i.area == "Profit"]
    assert advice and advice[0].key == "profit_margin" and "lose" in advice[0].title
    sheets = pd.ExcelFile(io.BytesIO(excel_report(r, build_insights(r, prep, pr), prep, "x.csv", pr))).sheet_names
    assert {"Profit", "Costs used", "Profit by month"} <= set(sheets)


def test_starting_cost_guesses():
    assert default_costs("INR", 1500) == Costs()
    usd = default_costs("USD", 80)
    assert usd.shipping < 20 and usd.product_cost_pct == Costs().product_cost_pct


# ------------------------------------------------------------------ compare
@pytest.fixture(scope="module")
def sample_prep():
    path = Path(__file__).resolve().parents[1] / "data" / "sample" / "india_d2c_orders_sample.csv"
    raw = read_file(path.read_bytes(), path.name)
    src = detect_source(raw.columns)
    mapping, _ = suggest(adapt(raw, src), src)
    return prepare(raw, mapping, today=TODAY)


def test_month_summary_matches_the_main_analysis(sample_prep):
    prep = sample_prep
    r = analyze(prep)
    ms = monthly_summary(prep.lines)
    assert ms["net_revenue"].sum() == pytest.approx(r.kpis["net_revenue"])
    assert ms["orders"].sum() == r.kpis["orders"] and ms["new_customers"].sum() == r.repeat["customers"]
    joined = ms.set_index("month").join(r.monthly.set_index("month"), rsuffix="_main")
    for col in ("failed_rate", "cod_share", "late_rate"):
        assert (joined[col] - joined[f"{col}_main"]).abs().max() < 1e-9
    whole = period_totals(ms, ms["month"].min(), ms["month"].max())
    assert whole["aov"] == pytest.approx(r.kpis["aov"])


def test_compare_two_months_in_plain_terms(sample_prep):
    ms = monthly_summary(sample_prep.lines)
    res = compare(ms, ("2026-10-01", "2026-10-01"), ("2026-11-01", "2026-11-01")).set_index("key")
    oct_, nov = ms.set_index("month").loc["2026-10-01"], ms.set_index("month").loc["2026-11-01"]
    assert res.loc["net_revenue", "change"] == pytest.approx(nov["net_revenue"] / oct_["net_revenue"] - 1)
    assert res.loc["failed_rate", "change"] == pytest.approx(nov["failed_rate"] - oct_["failed_rate"])  # points
    assert res.loc["failed_rate", "verdict"] == ("better" if nov["failed_rate"] < oct_["failed_rate"] else "worse")
    assert pd.isna(res.loc["cod_share", "verdict"])  # neither good nor bad


def test_saved_summary_round_trip_holds_no_customer_data(sample_prep):
    prep = sample_prep
    ms = monthly_summary(prep.lines)
    snap = to_snapshot(ms, "INR")
    text = snap.decode("utf-8")
    assert "C0000" not in text and "@" not in text and "order_id" not in text
    saved, cur = read_snapshot(snap)
    assert cur == "INR" and len(saved) == len(ms)
    newer = monthly_summary(prep.lines[prep.lines["order_ts"] >= "2026-06-01"])
    merged = merge_saved(newer, saved)
    assert len(merged) == len(ms) and merged["month"].is_monotonic_increasing
    assert (merged.loc[merged["month"] >= "2026-06-01", "source"] == "This file").all()
    with pytest.raises(DataError):
        read_snapshot(b"order_id,amount\n1,2\n")
