"""The columns the analyzer understands, and automatic matching of a file's
own column names to them ("Order Date", "InvoiceDate", "ship-state" ...)."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    help: str
    synonyms: tuple[str, ...]  # normalised: lower case, words separated by single spaces
    required: bool = False


FIELDS: list[Field] = [
    Field("order_date", "Order date", "When the order was placed. Date or date + time.",
          ("order date", "order datetime", "order date time", "date", "invoice date", "invoicedate",
           "purchase date", "order purchase timestamp", "order created at", "created at", "order time",
           "transaction date", "txn date", "bill date", "order placed at", "placed at", "timestamp",
           "sale date", "orderdate", "ordered on", "date created", "order created"), required=True),
    Field("amount", "Amount paid", "Money paid for the row (line or order). If there isn't one, we use unit price × quantity.",
          ("amount", "sales", "revenue", "total", "order total", "order value", "net amount", "gmv",
           "sale amount", "total amount", "grand total", "final amount", "item total", "line total",
           "invoice amount", "invoice value", "payment value", "net sales", "total sales", "order amount",
           "selling price", "amount inr", "amount rs", "total price", "net revenue", "value")),
    Field("unit_price", "Unit price", "Price of one unit. Used with quantity when there is no amount column.",
          ("unit price", "unitprice", "price", "item price", "rate", "price per unit", "unit price inr",
           "unit price rs", "sp", "offer price", "lineitem price")),
    Field("quantity", "Quantity", "Units in the row. Assumed 1 when missing.",
          ("quantity", "qty", "units", "no of items", "item quantity", "quantity ordered", "pcs", "unit count", "lineitem quantity")),
    Field("order_id", "Order ID", "Identifies an order. Rows with the same ID are lines of one order.",
          ("order id", "orderid", "order no", "order number", "invoice no", "invoiceno", "invoice number",
           "invoice", "bill no", "bill number", "transaction id", "txn id", "receipt id", "order ref", "order")),
    Field("customer_id", "Customer ID", "Identifies a customer (ID, e-mail or phone). Lets us see who comes back to buy again.",
          ("customer id", "customerid", "customer unique id", "customer code", "buyer id", "user id",
           "client id", "member id", "customer email", "email", "customer phone", "phone", "mobile",
           "mobile number", "customer mobile", "billing email", "billing phone", "buyer email", "customer",
           "buyer", "customer name")),
    Field("category", "Category", "Product category or department.",
          ("category", "product category", "category name", "product category name english",
           "product category name", "department", "product type", "sub category", "subcategory", "segment")),
    Field("product", "Product", "Product name, SKU or ID.",
          ("product name", "product", "item name", "item", "product title", "description", "sku",
           "product id", "stockcode", "stock code", "style", "asin", "item code", "article",
           "lineitem name", "lineitem sku")),
    Field("state", "State", "Delivery state (Indian state names or codes are recognised).",
          ("state", "ship state", "shipping state", "customer state", "billing state", "delivery state",
           "state name", "province", "shipping province", "shipping province name",
           "billing province", "billing province name", "region")),
    Field("city", "City", "Delivery city. In India, used to compare big cities with smaller towns.",
          ("city", "ship city", "shipping city", "customer city", "billing city", "delivery city", "town",
           "city name", "district")),
    Field("pincode", "PIN code", "6-digit PIN or postal code. Fills in a missing state.",
          ("pincode", "pin code", "pin", "postal code", "zip", "zip code", "ship postal code",
           "shipping pincode", "customer pincode", "postcode", "customer zip code prefix",
           "shipping zip", "billing zip")),
    Field("payment", "Payment method", "UPI, COD, card, wallet ... (common spellings are recognised).",
          ("payment method", "payment mode", "payment type", "payment", "mode of payment", "pay mode",
           "payment gateway", "payment option", "payment channel")),
    Field("status", "Order status", "Delivered, cancelled, returned, RTO, in transit ... ",
          ("order status", "status", "delivery status", "shipment status", "courier status", "order state",
           "order item status", "item status", "fulfillment status", "fulfilment status", "shipping status")),
    Field("channel", "Sales channel", "Website, app, marketplace, Instagram ...",
          ("channel", "sales channel", "order channel", "source", "platform", "marketplace", "order source",
           "utm source", "store")),
    Field("promised_date", "Promised delivery date", "The delivery date you promised the customer. Shows how often you're late.",
          ("promised delivery date", "promised date", "estimated delivery date", "expected delivery date",
           "edd", "order estimated delivery date", "sla date", "delivery promise date", "eta")),
    Field("delivered_date", "Delivered date", "When the order actually reached the customer.",
          ("delivered date", "delivery date", "delivered at", "delivered on", "order delivered customer date",
           "actual delivery date", "date delivered")),
    Field("rating", "Rating", "Customer rating from 1 to 5.",
          ("rating", "review score", "customer rating", "stars", "star rating", "review rating",
           "feedback rating", "csat", "review")),
    Field("discount", "Discount", "Discount given on the row, as an amount.",
          ("discount", "discount amount", "coupon discount", "promo discount", "discount value",
           "discount inr", "discount rs", "total discount")),
]
FIELD_BY_KEY = {f.key: f for f in FIELDS}
# A column name can fit two fields ("delivery date"); specific fields claim columns first.
_MATCH_ORDER = ["order_id", "delivered_date", "promised_date", "order_date", "customer_id", "amount",
                "unit_price", "quantity", "discount", "category", "product", "state", "city", "pincode",
                "payment", "status", "channel", "rating"]


def normalise(name: str) -> str:
    """'Unit Price (₹)' -> 'unit price inr', 'ship-state' -> 'ship state'"""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name))  # InvoiceDate -> Invoice Date
    text = text.lower().replace("₹", " inr ").replace("rs.", " rs ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def detect_mapping(columns: list[str]) -> dict[str, str]:
    """Best guess of {field key: column name}. Exact synonym matches win, then
    multi-word synonyms contained in a longer column name."""
    norm = {c: normalise(c) for c in columns}
    taken: set[str] = set()
    mapping: dict[str, str] = {}

    def claim(key: str, test) -> None:
        if key in mapping:
            return
        for syn in FIELD_BY_KEY[key].synonyms:
            for col in columns:
                if col not in taken and test(norm[col], syn):
                    mapping[key] = col
                    taken.add(col)
                    return

    for key in _MATCH_ORDER:  # pass 1: exact names
        claim(key, lambda n, s: n == s or n.replace(" ", "") == s.replace(" ", ""))
    for key in _MATCH_ORDER:  # pass 2: "customer email address" contains "customer email"
        claim(key, lambda n, s: " " in s and re.search(rf"\b{re.escape(s)}\b", n) is not None)
    return mapping
