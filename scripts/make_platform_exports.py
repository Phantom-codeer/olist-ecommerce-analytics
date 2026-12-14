"""Rewrite the made-up sample store as Shopify, Amazon and WooCommerce order exports.

Each file copies the platform's own column names and quirks, so the 'Check your store' page
can be tried (and tested) on realistic exports without anyone's real data:

- Shopify orders export: one row per item; order-level details (e-mail, totals, address,
  payment, status) only on an order's first row; "Created at" with a +05:30 offset.
- Amazon order report: tab-separated, item-price = the whole line, UTC times, no buyer
  or payment details.
- WooCommerce (Advanced Order Export plugin): one row per item, billing e-mail.

    python scripts/make_platform_exports.py [out_dir] [months]
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample" / "india_d2c_orders_sample.csv"
STATE_CODES = {"Andhra Pradesh": "AP", "Assam": "AS", "Bihar": "BR", "Chandigarh": "CH", "Chhattisgarh": "CT",
               "Delhi": "DL", "Goa": "GA", "Gujarat": "GJ", "Haryana": "HR", "Himachal Pradesh": "HP",
               "Jammu and Kashmir": "JK", "Jharkhand": "JH", "Karnataka": "KA", "Kerala": "KL",
               "Madhya Pradesh": "MP", "Maharashtra": "MH", "Odisha": "OR", "Punjab": "PB", "Rajasthan": "RJ",
               "Tamil Nadu": "TN", "Telangana": "TG", "Uttar Pradesh": "UP", "Uttarakhand": "UT",
               "West Bengal": "WB"}
FIRST = ["Aarav", "Priya", "Rohan", "Ananya", "Vikram", "Sneha", "Arjun", "Kavya", "Rahul", "Isha", "Karan", "Meera"]
LAST = ["Sharma", "Patel", "Reddy", "Iyer", "Singh", "Gupta", "Nair", "Das", "Khan", "Joshi", "Mehta", "Rao"]


def _clean(months: int) -> pd.DataFrame:
    df = pd.read_csv(SAMPLE, dtype=str)
    df = df.dropna(subset=["Order Date"]).drop_duplicates()
    df["ts"] = pd.to_datetime(df["Order Date"], format="%d-%m-%Y %H:%M")
    df = df[df["ts"] >= df["ts"].max() - pd.DateOffset(months=months)].copy()
    df["qty"] = pd.to_numeric(df["Qty"]).astype(int)
    df["price"] = pd.to_numeric(df["Unit Price (₹)"].str.replace(",", ""))
    df["disc"] = pd.to_numeric(df["Discount (₹)"].str.replace(",", "")).fillna(0)
    rng = np.random.default_rng(7)
    people = df["Customer ID"].unique()
    names = {c: f"{FIRST[i % len(FIRST)]} {LAST[(i * 7) % len(LAST)]}" for i, c in enumerate(people)}
    df["name"] = df["Customer ID"].map(names)
    df["email"] = df["name"].str.lower().str.replace(" ", ".") + df["Customer ID"].str[-4:] + "@example.com"
    df["phone"] = ["9" + str(rng.integers(100000000, 999999999)) for _ in range(len(df))]
    df["phone"] = df.groupby("Customer ID")["phone"].transform("first")
    return df



def shopify(df: pd.DataFrame) -> pd.DataFrame:
    status = df["Order Status"].str.lower()
    fin = np.select([status.str.contains("return|rto|refund"), status.str.contains("cancel")],
                    ["refunded", "voided"], default="paid")
    fin = np.where((df["Payment Mode"].str.upper() == "COD") & status.str.contains("transit|process|pending|ship"),
                   "pending", fin)
    ful = np.select([status.str.contains("deliver"), status.str.contains("transit|ship|return|rto")],
                    ["fulfilled", "fulfilled"], default="unfulfilled")
    gateway = np.where(df["Payment Mode"].str.upper() == "COD", "Cash on Delivery (COD)",
                       "Razorpay Secure (UPI, Cards, Wallets, NetBanking)")
    line_total = df["price"] * df["qty"] - df["disc"]
    total = line_total.groupby(df["Order ID"]).transform("sum")
    out = pd.DataFrame({
        "Name": "#" + df["Order ID"].str[-5:],
        "Email": df["email"], "Financial Status": fin, "Paid at": "", "Fulfillment Status": ful,
        "Fulfilled at": "", "Accepts Marketing": "no", "Currency": "INR",
        "Subtotal": total.round(2), "Shipping": np.where(total >= 999, 0, 79), "Taxes": (total * 0.05).round(2),
        "Total": (total + np.where(total >= 999, 0, 79)).round(2),
        "Discount Code": "", "Discount Amount": df["disc"].groupby(df["Order ID"]).transform("sum"),
        "Shipping Method": "Standard",
        "Created at": df["ts"].dt.strftime("%Y-%m-%d %H:%M:%S +0530"),
        "Lineitem quantity": df["qty"], "Lineitem name": df["Product"], "Lineitem price": df["price"],
        "Lineitem compare at price": "", "Lineitem sku": df["Product"].str.upper().str.replace(" ", "-"),
        "Lineitem requires shipping": "true", "Lineitem taxable": "true", "Lineitem fulfillment status": ful,
        "Billing Name": df["name"], "Billing City": df["Customer City"], "Billing Zip": df["Pincode"],
        "Billing Province": df["State"].map(STATE_CODES).fillna(""), "Billing Country": "IN",
        "Billing Phone": "+91 " + df["phone"],
        "Shipping Name": df["name"], "Shipping Address1": "House " + df["Pincode"].str[-3:] + ", Main Road",
        "Shipping City": df["Customer City"], "Shipping Zip": df["Pincode"],
        "Shipping Province": df["State"].map(STATE_CODES).fillna(""), "Shipping Country": "IN",
        "Shipping Phone": "+91 " + df["phone"],
        "Notes": "", "Cancelled at": np.where(fin == "voided", df["ts"].dt.strftime("%Y-%m-%d %H:%M:%S +0530"), ""),
        "Payment Method": gateway, "Refunded Amount": np.where(fin == "refunded", total, 0),
        "Vendor": "Sample Store", "Source": df["Channel"].str.lower(), "Lineitem discount": df["disc"],
        "Phone": "",
    })
    first = ~df["Order ID"].duplicated()
    order_level = ["Email", "Financial Status", "Fulfillment Status", "Subtotal", "Shipping", "Taxes", "Total",
                   "Discount Amount", "Billing Name", "Billing City", "Billing Zip", "Billing Province",
                   "Billing Phone", "Shipping Name", "Shipping Address1", "Shipping City", "Shipping Zip",
                   "Shipping Province", "Shipping Phone", "Cancelled at", "Payment Method", "Refunded Amount",
                   "Source", "Accepts Marketing", "Currency"]
    for col in order_level:
        out[col] = out[col].astype(object).where(first.to_numpy(), "")
    return out


def amazon(df: pd.DataFrame) -> pd.DataFrame:
    status = df["Order Status"].str.lower()
    order_status = np.select([status.str.contains("cancel"), status.str.contains("process|pending"),
                              status.str.contains("rto|return"), status.str.contains("transit")],
                             ["Cancelled", "Pending", "Shipped - Returned to Seller", "Shipped"],
                             default="Shipped - Delivered to Buyer")
    item_status = np.select([status.str.contains("cancel"), status.str.contains("process|pending")],
                            ["Cancelled", "Unshipped"], default="Shipped")
    utc = (df["ts"] - pd.Timedelta(hours=5, minutes=30)).dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    return pd.DataFrame({
        "amazon-order-id": "40" + df["Order ID"].str[-7:].str.zfill(7).str[:1] + "-" + df["Order ID"].str[-7:] + "-"
                           + df["Order ID"].str[-5:].str[::-1].str.zfill(7),
        "merchant-order-id": "", "purchase-date": utc, "last-updated-date": utc, "order-status": order_status,
        "fulfillment-channel": "Merchant", "sales-channel": "Amazon.in", "order-channel": "", "url": "",
        "ship-service-level": "Standard", "product-name": df["Product"],
        "sku": df["Product"].str.upper().str.replace(" ", "-"), "asin": "B0" + df["Product"].str.len().astype(str)
                                                                         .str.zfill(8),
        "item-status": item_status, "quantity": df["qty"], "currency": "INR",
        "item-price": (df["price"] * df["qty"]).round(2), "item-tax": (df["price"] * df["qty"] * 0.05).round(2),
        "shipping-price": 0, "shipping-tax": 0, "gift-wrap-price": "", "gift-wrap-tax": "",
        "item-promotion-discount": df["disc"], "ship-promotion-discount": 0,
        "ship-city": df["Customer City"].str.upper(), "ship-state": df["State"].str.upper(),
        "ship-postal-code": df["Pincode"], "ship-country": "IN", "promotion-ids": "", "is-business-order": "false",
        "purchase-order-number": "", "price-designation": "",
    })


def woocommerce(df: pd.DataFrame) -> pd.DataFrame:
    status = df["Order Status"].str.lower()
    woo = np.select([status.str.contains("cancel"), status.str.contains("rto|return|refund"),
                     status.str.contains("deliver")], ["Cancelled", "Refunded", "Completed"], default="Processing")
    first = ~df["Order ID"].duplicated()
    total = (df["price"] * df["qty"] - df["disc"]).groupby(df["Order ID"]).transform("sum")
    out = pd.DataFrame({
        "Order Number": df["Order ID"].str[-5:].astype(int), "Order Status": woo,
        "Order Date": df["ts"].dt.strftime("%Y-%m-%d %H:%M"), "Customer Note": "",
        "First Name (Billing)": df["name"].str.split().str[0], "Last Name (Billing)": df["name"].str.split().str[1],
        "City (Billing)": df["Customer City"], "State Code (Billing)": df["State"].map(STATE_CODES).fillna(""),
        "Postcode (Billing)": df["Pincode"], "Country Code (Billing)": "IN", "Email (Billing)": df["email"],
        "Phone (Billing)": df["phone"], "City (Shipping)": df["Customer City"],
        "State Code (Shipping)": df["State"].map(STATE_CODES).fillna(""), "Postcode (Shipping)": df["Pincode"],
        "Payment Method Title": np.where(df["Payment Mode"].str.upper() == "COD", "Cash on delivery",
                                         "Razorpay"),
        "Cart Discount Amount": df["disc"].groupby(df["Order ID"]).transform("sum"),
        "Order Subtotal Amount": total, "Order Shipping Amount": np.where(total >= 999, 0, 79),
        "Order Total Amount": total + np.where(total >= 999, 0, 79),
        "SKU": df["Product"].str.upper().str.replace(" ", "-"), "Item #": df.groupby("Order ID").cumcount() + 1,
        "Item Name": df["Product"], "Quantity (- Refund)": df["qty"], "Item Cost": df["price"],
    })
    # the plugin repeats order fields on every item row by default
    out.loc[~first.to_numpy(), "Customer Note"] = ""
    return out


def main() -> None:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "sample"
    months = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    out_dir.mkdir(parents=True, exist_ok=True)
    df = _clean(months)
    shopify(df).to_csv(out_dir / "shopify_orders_export.csv", index=False)
    amazon(df).to_csv(out_dir / "amazon_order_report.txt", sep="\t", index=False)
    woocommerce(df).to_csv(out_dir / "woocommerce_orders_export.csv", index=False)
    print(f"{df['Order ID'].nunique():,} orders, {len(df):,} item rows -> {out_dir}")


if __name__ == "__main__":
    main()
