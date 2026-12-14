"""Recognise exports from common store and marketplace panels and match their columns correctly.

Generic matching (fields.py) works from column names alone. Some platforms have traps that
names cannot reveal, so each known export gets a profile:

- Shopify orders export: the order total sits on the first row only and includes shipping and tax;
  line prices are per unit. Status is split across "Financial Status", "Fulfillment Status" and
  "Cancelled at", so one outcome column is built from them.
- Amazon Seller Central order reports: "item-price" is already the price for the whole line
  (all units), not a unit price. Times are in UTC (converted to Indian time for India).
- WooCommerce (Advanced Order Export plugin, and the Analytics > Orders download).
- Flipkart Seller Hub and Meesho supplier order reports: based on published column lists and
  marked `checked=False` until tested against a real export.
"""
from dataclasses import dataclass, field

import pandas as pd

from .fields import detect_mapping, normalise
from .prepare import parse_number

SHOPIFY_STATUS_COLUMN = "Order outcome (built from Shopify columns)"
AMAZON_AMOUNT_COLUMN = "Amount after promotion (item-price minus item-promotion-discount)"


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    signature: tuple[tuple[str, ...], ...]   # every group must have one of its (normalised) names present
    fields: dict = field(default_factory=dict)  # field -> candidate normalised names, best first; () clears it
    note: str = ""
    checked: bool = True                       # column list confirmed against the platform's documentation


SOURCES: list[Source] = [
    Source("shopify", "Shopify orders export",
           (("name",), ("financial status",), ("lineitem name", "lineitem quantity")),
           {"order_id": ("name",), "order_date": ("created at",),
            "customer_id": ("email", "phone", "shipping phone", "billing phone"),
            "amount": (), "unit_price": ("lineitem price",), "quantity": ("lineitem quantity",),
            "discount": ("lineitem discount",), "product": ("lineitem name", "lineitem sku"),
            "state": ("shipping province name", "shipping province", "billing province name", "billing province"),
            "city": ("shipping city", "billing city"), "pincode": ("shipping zip", "billing zip"),
            "payment": ("payment method", "payment gateway"), "channel": ("source",),
            "status": (normalise(SHOPIFY_STATUS_COLUMN),)},
           "Revenue is each line's price × quantity minus its discount (shipping and tax are left out). "
           "The order status is built from Cancelled at, Financial Status and Fulfillment Status. Shopify marks "
           "an order fulfilled when it ships, so 'delivered' here means shipped."),
    Source("amazon", "Amazon Seller Central order report",
           (("amazon order id", "order id"), ("purchase date",), ("item price",)),
           {"order_id": ("amazon order id", "order id"), "order_date": ("purchase date",),
            "status": ("order status", "item status"), "product": ("product name", "sku", "asin"),
            "quantity": ("quantity", "quantity purchased", "quantity shipped"),
            "amount": (normalise(AMAZON_AMOUNT_COLUMN), "item price"), "unit_price": (), "discount": (),
            "customer_id": ("buyer email",),
            "city": ("ship city",), "state": ("ship state",), "pincode": ("ship postal code",),
            "channel": ("sales channel",)},
           "item-price is the price for the whole line, so revenue is item-price minus the promotion discount. "
           "Amazon's order reports do "
           "not include the payment method, and the All Orders report has no buyer details, so COD and "
           "repeat-customer analysis need other reports."),
    Source("woocommerce", "WooCommerce order export",
           (("order number", "order id"), ("order status",), ("payment method title", "order total amount", "item cost")),
           {"order_id": ("order number", "order id"), "order_date": ("order date", "date created", "order created"),
            "status": ("order status",), "payment": ("payment method title", "payment method"),
            "customer_id": ("email billing", "billing email", "customer email", "phone billing", "billing phone"),
            "city": ("city shipping", "shipping city", "city billing", "billing city"),
            "state": ("state code shipping", "shipping state", "state code billing", "billing state",
                      "state name billing"),
            "pincode": ("postcode shipping", "shipping postcode", "postcode billing", "billing postcode"),
            "product": ("item name", "product name"), "quantity": ("quantity refund", "quantity", "qty"),
            "unit_price": ("item cost", "item price"), "discount": (),
            "amount": ("order line total", "line total", "item total", "order total amount", "order total")},
           "Made with the Advanced Order Export plugin's default columns. Its coupon discount is per order, so "
           "revenue is the item price × quantity."),
    Source("woocommerce_analytics", "WooCommerce Analytics orders download",
           (("order",), ("net sales",), ("customer type",)),
           {"order_id": ("order",), "order_date": ("date",), "status": ("status",), "amount": ("net sales",),
            "product": ("product s", "products"), "quantity": ("items sold",), "customer_id": ("customer",)},
           "This download has one row per order and names customers by name, so two customers with the same "
           "name count as one."),
    Source("flipkart", "Flipkart Seller Hub orders report",
           (("fsn",), ("order item id", "order id")),
           {"order_id": ("order id", "order item id"),
            "order_date": ("ordered on", "order date", "order approval date"),
            "status": ("order state", "order item status", "order status", "status"),
            "product": ("product", "product title", "sku"), "quantity": ("quantity",),
            "amount": ("invoice amount", "final invoice amount"), "unit_price": (),
            "payment": ("payment type", "payment mode", "payment method"),
            "city": ("city", "ship to city"), "state": ("state", "ship to state"), "pincode": ("pin code", "pincode"),
            "customer_id": ()},
           "Flipkart does not share buyer contacts, so repeat-customer analysis is not available.", checked=False),
    Source("meesho", "Meesho supplier orders report",
           (("sub order no", "sub order number"),),
           {"order_id": ("sub order no", "sub order number"), "order_date": ("order date",),
            "status": ("reason for credit entry", "order status", "status"), "state": ("customer state",),
            "product": ("product name", "sku"), "quantity": ("quantity",), "amount": (),
            "unit_price": ("supplier discounted price incl gst and commision",
                           "supplier discounted price incl gst and commission",
                           "supplier listed price incl gst commission", "supplier listed price incl gst and commission"),
            "customer_id": ()},
           "Meesho does not share buyer contacts or the payment method, so repeat-customer and COD analysis are "
           "not available. Prices are the supplier prices in the report.", checked=False),
]


def detect_source(columns) -> Source | None:
    names = {normalise(c) for c in columns}
    for src in SOURCES:
        if all(any(n in names for n in group) for group in src.signature):
            return src
    return None


def _shopify_status(raw: pd.DataFrame) -> pd.Series:
    def col(name: str) -> pd.Series:
        for c in raw.columns:
            if normalise(c) == name:
                return raw[c].astype("string").str.strip().str.lower().fillna("")
        return pd.Series("", index=raw.index, dtype="string")
    cancelled, fin, ful = col("cancelled at"), col("financial status"), col("fulfillment status")
    out = pd.Series(None, index=raw.index, dtype=object)
    out[(ful != "") | (fin != "")] = "Unfulfilled"
    out[ful == "partial"] = "Partially fulfilled"
    out[ful == "fulfilled"] = "Fulfilled"
    out[fin == "refunded"] = "Refunded"
    out[fin == "voided"] = "Cancelled"
    out[(cancelled != "") & (cancelled != "nan")] = "Cancelled"
    return out


def _col(raw: pd.DataFrame, name: str) -> str | None:
    return next((c for c in raw.columns if normalise(c) == name), None)


def adapt(raw: pd.DataFrame, source: Source | None) -> pd.DataFrame:
    """Add the columns a profile needs. Returns a new frame.
    Shopify: one outcome column. Amazon: the line amount after its promotion discount."""
    if source is None or source.key not in ("shopify", "amazon"):
        return raw
    out = raw.copy()
    if source.key == "shopify":
        out[SHOPIFY_STATUS_COLUMN] = _shopify_status(raw)
    else:
        price, promo = _col(raw, "item price"), _col(raw, "item promotion discount")
        if price is not None:
            amount = parse_number(raw[price])
            if promo is not None:
                amount = amount - parse_number(raw[promo]).fillna(0).abs()
            out[AMAZON_AMOUNT_COLUMN] = amount
    return out


def suggest(raw: pd.DataFrame, source: Source | None) -> tuple[dict[str, str], str]:
    """Column mapping for `raw` (already adapted): generic matching, corrected by the profile.
    Returns (mapping, amount_level)."""
    cols = list(raw.columns)
    mapping = detect_mapping(cols)
    if source is None:
        return mapping, "row"
    by_norm: dict[str, str] = {}
    for c in cols:
        by_norm.setdefault(normalise(c), c)
    chosen: dict[str, str] = {}
    cleared: set[str] = set()
    for key, candidates in source.fields.items():
        if not candidates:
            cleared.add(key)
            continue
        present = [by_norm[n] for n in candidates if n in by_norm]
        if not present:
            continue
        if key == "customer_id" and len(present) > 1:  # the best-filled contact column
            present.sort(key=lambda c: -raw[c].astype("string").str.strip().replace("", pd.NA).notna().sum())
        chosen[key] = present[0]
    taken = set(chosen.values())
    mapping = {k: v for k, v in mapping.items() if k not in cleared and k not in chosen and v not in taken}
    mapping.update(chosen)
    level = "row"
    if source.key == "woocommerce" and "unit_price" not in mapping and "amount" in mapping \
            and normalise(mapping["amount"]).startswith("order total"):
        level = "order"
    if source.key == "woocommerce" and "unit_price" in mapping and "amount" in mapping \
            and normalise(mapping["amount"]).startswith("order total"):
        mapping.pop("amount")  # line prices are better than an order total repeated on every row
    return mapping, level
