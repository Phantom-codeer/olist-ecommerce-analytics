"""Profit after costs: what is left from revenue once products, shipping, fees, returns and ads are paid.

The seller enters a few numbers (or keeps the starting guesses). Every order then gets a
contribution: the money it left after its own costs. Ads are a monthly fixed cost taken off the total.

Per order, by what happened to it:
- Sold (delivered, in transit or processing): revenue - product cost - shipping
  - COD fee (COD) or payment-gateway fee (prepaid) - marketplace commission.
- Returned / RTO: no revenue; forward shipping + return shipping + goods that cannot be
  resold + the gateway fee on prepaid orders (it is not refunded).
- Lost or damaged: forward shipping + the full product cost.
- Cancelled before dispatch: no cost.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .prepare import Prepared

SOLD = ("Delivered", "In transit", "Processing", "Other")


@dataclass(frozen=True)
class Costs:
    product_cost_pct: float = 0.45      # cost of goods, as a share of the selling price
    shipping: float = 70.0              # forward shipping + packing, per shipped order
    return_shipping: float = 70.0       # extra cost to bring a returned / RTO order back
    cod_fee: float = 35.0               # courier's COD handling fee, per delivered COD order
    payment_fee_pct: float = 0.02       # payment-gateway fee on prepaid orders
    marketplace_fee_pct: float = 0.0    # commission, as a share of the selling price
    unsellable_pct: float = 0.10        # share of returned goods that cannot be sold again
    ads_per_month: float = 0.0          # marketing spend per month
    category_cost_pct: tuple = ()       # ((category, share), ...) overrides of product_cost_pct

    def cost_pct_for(self) -> dict[str, float]:
        return dict(self.category_cost_pct)


def default_costs(currency: str, aov: float | None) -> Costs:
    """Starting guesses. Rupees use typical Indian courier rates; other currencies scale with the
    average order value. They are placeholders for the seller's own numbers, not benchmarks."""
    if currency == "INR":
        return Costs()
    base = float(aov) if aov and aov == aov and aov > 0 else 50.0
    nice = lambda v: float(max(1, round(v, -1) if v >= 20 else round(v)))  # noqa: E731
    return Costs(shipping=nice(base * 0.08), return_shipping=nice(base * 0.08), cod_fee=nice(base * 0.02))


@dataclass
class ProfitResult:
    costs: Costs
    totals: dict                          # revenue, each cost line, profit, margin, per-order figures
    waterfall: pd.DataFrame               # step, amount (signed) for the revenue -> profit chart
    by_payment: pd.DataFrame | None       # COD vs prepaid: orders, success rate, contribution per order placed
    by_category: pd.DataFrame | None      # revenue, contribution and margin per category
    by_month: pd.DataFrame                # month, revenue, contribution, ads, profit
    orders: pd.DataFrame = field(repr=False, default=None)  # one row per order with its costs


def _order_costs(lines: pd.DataFrame, costs: Costs) -> pd.DataFrame:
    """One row per order: revenue, cost lines and contribution."""
    pct = costs.cost_pct_for()
    line_pct = lines["category"].map(pct).astype("float64").fillna(costs.product_cost_pct) \
        if pct and "category" in lines and lines["category"].notna().any() else costs.product_cost_pct
    lv = pd.DataFrame({
        "order_id": lines["order_id"].to_numpy(),
        "amount": lines["amount"].to_numpy(dtype="float64"),
        "goods_cost": (lines["amount"] * line_pct).to_numpy(dtype="float64"),
        "ok": (~lines["failed"]).to_numpy(),
    })
    lv["net_amount"] = lv["amount"].where(lv["ok"], 0.0)
    lv["net_goods_cost"] = lv["goods_cost"].where(lv["ok"], 0.0)
    o = lv.groupby("order_id", sort=False).agg(gross=("amount", "sum"), net=("net_amount", "sum"),
                                               goods=("goods_cost", "sum"), net_goods=("net_goods_cost", "sum"),
                                               ok=("ok", "any"))
    first = lines.groupby("order_id", sort=False).agg(order_ts=("order_ts", "min"), payment=("payment", "first"),
                                                      outcome=("outcome", "first"))
    # an order's outcome: the outcome of its successful lines if any, else of its lines
    ok_outcome = lines[~lines["failed"]].groupby("order_id", sort=False)["outcome"].first()
    o = o.join(first)
    o["outcome"] = ok_outcome.reindex(o.index).fillna(o["outcome"])
    o["sold"] = o["ok"]
    o["returned"] = ~o["ok"] & (o["outcome"] == "Returned")
    o["lost"] = ~o["ok"] & (o["outcome"] == "Lost / damaged")
    has_payment = o["payment"].notna().any()
    o["cod"] = (o["payment"] == "COD") if has_payment else False

    o["revenue"] = o["net"].where(o["sold"], 0.0)
    o["product_cost"] = np.where(o["sold"], o["net_goods"], 0.0)
    o["shipping_cost"] = np.where(o["sold"], costs.shipping, 0.0)
    o["fees"] = np.where(o["sold"], np.where(o["cod"], costs.cod_fee, costs.payment_fee_pct * o["revenue"]), 0.0)
    o["marketplace_cost"] = costs.marketplace_fee_pct * o["revenue"]
    # money spent on orders that came back or got lost
    o["failed_cost"] = (
        np.where(o["returned"], costs.shipping + costs.return_shipping + costs.unsellable_pct * o["goods"]
                 + np.where(o["cod"], 0.0, costs.payment_fee_pct * o["gross"]), 0.0)
        + np.where(o["lost"], costs.shipping + o["goods"], 0.0))
    o["contribution"] = (o["revenue"] - o["product_cost"] - o["shipping_cost"] - o["fees"] - o["marketplace_cost"]
                         - o["failed_cost"])
    o["month"] = pd.to_datetime(o["order_ts"]).dt.to_period("M").dt.to_timestamp()
    return o.reset_index()


def profit(prep: Prepared, lines: pd.DataFrame, costs: Costs) -> ProfitResult:
    """Profit for the given (filtered) order lines."""
    o = _order_costs(lines, costs)
    start, end = pd.Timestamp(lines["order_ts"].min()).normalize(), pd.Timestamp(lines["order_ts"].max()).normalize()
    months = pd.date_range(start.replace(day=1), end.replace(day=1), freq="MS")
    bm = o.groupby("month")[["revenue", "contribution"]].sum().reindex(months, fill_value=0.0).rename_axis("month")
    # ads: the monthly budget, pro rata for months only partly inside the selection
    days_in = pd.Series([((min(m + pd.offsets.MonthEnd(0), end) - max(m, start)).days + 1) for m in months],
                        index=months)
    bm["ads"] = costs.ads_per_month * days_in / months.days_in_month.to_numpy()
    bm["profit"] = bm["contribution"] - bm["ads"]
    bm["margin"] = bm["profit"] / bm["revenue"].replace(0, np.nan)
    ads = float(bm["ads"].sum())
    t = {k: float(o[k].sum()) for k in ("revenue", "product_cost", "shipping_cost", "fees", "marketplace_cost",
                                        "failed_cost", "contribution")}
    t["ads"] = float(ads)
    t["profit"] = t["contribution"] - ads
    t["margin"] = t["profit"] / t["revenue"] if t["revenue"] else np.nan
    sold = int(o["sold"].sum())
    t["orders"], t["sold_orders"] = len(o), sold
    t["profit_per_sold_order"] = t["profit"] / sold if sold else np.nan
    t["failed_cost_share"] = t["failed_cost"] / t["revenue"] if t["revenue"] else np.nan
    t["per_year"] = 365 / max((end - start).days + 1, 30)

    steps = [("Revenue", t["revenue"]), ("Product cost", -t["product_cost"]), ("Shipping", -t["shipping_cost"]),
             ("Payment & COD fees", -t["fees"])]
    if costs.marketplace_fee_pct:
        steps.append(("Marketplace fees", -t["marketplace_cost"]))
    steps.append(("Returns & RTO", -t["failed_cost"]))
    if ads:
        steps.append(("Ads", -ads))
    waterfall = pd.DataFrame(steps, columns=["step", "amount"])

    by_payment = None
    if prep.has.get("payment") and o["payment"].notna().any():
        o["pay_group"] = np.where(o["payment"].isna(), None, np.where(o["cod"], "COD", "Prepaid"))
        g = o.dropna(subset=["pay_group"]).groupby("pay_group")
        by_payment = pd.DataFrame({
            "orders": g.size(), "sold_rate": g["sold"].mean(), "revenue": g["revenue"].sum(),
            "contribution": g["contribution"].sum(), "failed_cost": g["failed_cost"].sum(),
        }).reset_index().rename(columns={"pay_group": "name"})
        by_payment["per_order_placed"] = by_payment["contribution"] / by_payment["orders"]
        by_payment["margin"] = by_payment["contribution"] / by_payment["revenue"].replace(0, np.nan)

    by_category = None
    if prep.has.get("category"):
        # order-level costs shared out to its lines in proportion to their value
        share = lines["amount"] / lines.groupby("order_id")["amount"].transform("sum").replace(0, np.nan)
        per = o.set_index("order_id")
        order_costs = (per["shipping_cost"] + per["fees"] + per["marketplace_cost"] + per["failed_cost"])
        pct = costs.cost_pct_for()
        line_pct = lines["category"].map(pct).astype("float64").fillna(costs.product_cost_pct) if pct \
            else costs.product_cost_pct
        lc = pd.DataFrame({
            "name": lines["category"].to_numpy(),
            "revenue": lines["amount"].where(~lines["failed"], 0.0).to_numpy(),
            "product_cost": (lines["amount"] * line_pct).where(~lines["failed"], 0.0).to_numpy(),
            "other_costs": (share.fillna(0) * lines["order_id"].map(order_costs)).to_numpy(),
        })
        by_category = lc.groupby("name").sum().reset_index()
        by_category["contribution"] = by_category["revenue"] - by_category["product_cost"] - by_category["other_costs"]
        by_category["margin"] = by_category["contribution"] / by_category["revenue"].replace(0, np.nan)
        by_category["cost_pct"] = by_category["name"].map(pct).fillna(costs.product_cost_pct)
        by_category = by_category.sort_values("contribution", ascending=False, ignore_index=True)

    return ProfitResult(costs=costs, totals=t, waterfall=waterfall, by_payment=by_payment, by_category=by_category,
                        by_month=bm.reset_index(), orders=o)
