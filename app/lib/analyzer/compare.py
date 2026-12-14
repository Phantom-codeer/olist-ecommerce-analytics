"""Month-by-month figures, two-period comparison, and a small saved summary.

The monthly table only holds counts and sums (orders, revenue, failed orders, late orders ...),
so any range of months can be added up and turned into rates again. That also makes it safe
to save: it has no customer IDs, products or addresses. A seller downloads it, and next month
uploads it next to the new export to see a longer history than the export alone covers.
"""
import io

import numpy as np
import pandas as pd

from .prepare import DataError

SNAPSHOT_MARK = "store-summary-v1"
SUM_COLS = ["orders", "sold_orders", "net_revenue", "units", "new_customers", "failed_orders", "cod_orders",
            "payment_known", "late_orders", "timed_orders", "rating_sum", "rating_count"]

# key, label, kind (money | count | pct | rating), better (True = higher is better, False = lower, None = neutral)
METRICS = [
    ("net_revenue", "Revenue", "money", True),
    ("orders", "Orders placed", "count", True),
    ("aov", "Average order value", "money", True),
    ("new_customers", "New customers", "count", True),
    ("failed_rate", "Orders that failed (cancelled, returned or lost)", "pct", False),
    ("cod_share", "Paid by cash on delivery", "pct", None),
    ("late_rate", "Delivered late", "pct", False),
    ("avg_rating", "Average rating", "rating", True),
    ("profit", "Profit after costs", "money", True),
    ("margin", "Profit as a share of revenue", "pct", True),
]


def monthly_summary(lines: pd.DataFrame, profit_by_month: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per month of the order lines given: sums and counts, plus derived rates."""
    ok = ~lines["failed"].astype(bool)
    g = lines.groupby("order_id", sort=False)
    o = pd.DataFrame({
        "order_ts": g["order_ts"].min(),
        "customer_id": g["customer_id"].first(),
        "payment": g["payment"].first(),
        "failed": g["failed"].all(),
        "net": lines["amount"].where(ok, 0.0).groupby(lines["order_id"], sort=False).sum(),
        "units": lines["quantity"].where(ok, 0.0).groupby(lines["order_id"], sort=False).sum(),
        "promised": g["promised_ts"].min(),
        "delivered": g["delivered_ts"].max(),
        "rating": g["rating"].mean(),
    })
    o["month"] = pd.to_datetime(o["order_ts"]).dt.to_period("M").dt.to_timestamp()
    o["timed"] = o["promised"].notna() & o["delivered"].notna()  # same definition as the main analysis
    o["late"] = o["timed"] & (o["delivered"].dt.normalize() > o["promised"].dt.normalize())
    good = o[~o["failed"]]
    by = o.groupby("month")
    out = pd.DataFrame({
        "orders": by.size(),
        "sold_orders": by["failed"].apply(lambda s: int((~s).sum())),
        "net_revenue": by["net"].sum(),
        "units": by["units"].sum(),
        "failed_orders": by["failed"].sum(),
        "cod_orders": by["payment"].apply(lambda s: int((s == "COD").sum())),
        "payment_known": by["payment"].apply(lambda s: int(s.notna().sum())),
        "late_orders": by["late"].sum(),
        "timed_orders": by["timed"].sum(),
        "rating_sum": by["rating"].sum(),
        "rating_count": by["rating"].count(),
    })
    if good["customer_id"].notna().any():
        first = good.dropna(subset=["customer_id"]).groupby("customer_id")["month"].min()
        out["new_customers"] = first.value_counts().reindex(out.index).fillna(0)
        out["customers"] = good.dropna(subset=["customer_id"]).groupby("month")["customer_id"].nunique() \
            .reindex(out.index).fillna(0)
    else:
        out["new_customers"] = np.nan
        out["customers"] = np.nan
    months = pd.date_range(out.index.min(), out.index.max(), freq="MS")
    out = out.reindex(months).rename_axis("month")
    for c in SUM_COLS:
        if c in out and c != "new_customers":
            out[c] = out[c].fillna(0)
    if profit_by_month is not None:
        out["profit"] = profit_by_month.set_index("month")["profit"].reindex(out.index)
    out = out.reset_index()
    out["source"] = "This file"
    return derive(out)


def derive(df: pd.DataFrame) -> pd.DataFrame:
    """Add rates computed from the sums (works on monthly rows and on period totals)."""
    df = df.copy()
    div = lambda a, b: a / b.replace(0, np.nan)  # noqa: E731
    df["aov"] = div(df["net_revenue"], df["sold_orders"])
    df["failed_rate"] = div(df["failed_orders"], df["orders"])
    df["cod_share"] = div(df["cod_orders"], df["payment_known"])
    df["late_rate"] = div(df["late_orders"], df["timed_orders"])
    df["avg_rating"] = div(df["rating_sum"], df["rating_count"])
    if "profit" in df:
        df["margin"] = div(df["profit"], df["net_revenue"])
    return df


def period_totals(summary: pd.DataFrame, start, end) -> dict:
    """Totals and rates for the months from `start` to `end` (inclusive month starts)."""
    part = summary[(summary["month"] >= pd.Timestamp(start)) & (summary["month"] <= pd.Timestamp(end))]
    cols = [c for c in SUM_COLS + ["profit"] if c in part]
    sums = part[cols].sum(min_count=1).to_frame().T
    row = derive(sums).iloc[0].to_dict()
    row["months"] = len(part)
    if "profit" in part and part["profit"].isna().any():
        row["profit"] = row["margin"] = np.nan  # profit unknown for some months: do not show a partial total
    if part["new_customers"].isna().all():
        row["new_customers"] = np.nan
    return row


def compare(summary: pd.DataFrame, first: tuple, second: tuple) -> pd.DataFrame:
    """Metric-by-metric comparison of two periods; `change` is relative for amounts and counts,
    and in percentage points for rates."""
    a, b = period_totals(summary, *first), period_totals(summary, *second)
    rows = []
    for key, label, kind, better in METRICS:
        va, vb = a.get(key, np.nan), b.get(key, np.nan)
        if pd.isna(va) and pd.isna(vb):
            continue
        if kind in ("pct", "rating"):
            change = vb - va if pd.notna(va) and pd.notna(vb) else np.nan
        else:
            change = (vb - va) / abs(va) if pd.notna(va) and pd.notna(vb) and va else np.nan
        verdict = None
        if better is not None and pd.notna(change) and abs(change) > (0.005 if kind != "rating" else 0.02):
            verdict = "better" if (change > 0) == better else "worse"
        rows.append({"key": key, "metric": label, "kind": kind, "first": va, "second": vb, "change": change,
                     "verdict": verdict})
    return pd.DataFrame(rows)


def to_snapshot(summary: pd.DataFrame, currency: str) -> bytes:
    """CSV of the monthly sums from this file only (no customer data), for uploading next time."""
    cols = ["month"] + [c for c in SUM_COLS + ["customers", "profit"] if c in summary]
    out = summary[summary["source"] == "This file"][cols].copy()
    out["month"] = out["month"].dt.strftime("%Y-%m")
    if "profit" in out:
        out["profit"] = out["profit"].round(2)  # 271145.02, not 271145.0200000001
    out.insert(0, "currency", currency)
    out.insert(0, "summary", SNAPSHOT_MARK)
    return out.to_csv(index=False).encode("utf-8")


def read_snapshot(data: bytes) -> tuple[pd.DataFrame, str]:
    """Parse a saved summary. Returns (monthly rows, currency); raises DataError if it is not one."""
    try:
        df = pd.read_csv(io.BytesIO(data))
    except Exception as exc:
        raise DataError(f"Could not read the saved summary: {exc}") from exc
    if "summary" not in df or df["summary"].astype(str).ne(SNAPSHOT_MARK).any() or "month" not in df:
        raise DataError("This is not a saved summary. Use the file from 'Save a summary for next time'.")
    df["month"] = pd.to_datetime(df["month"], format="%Y-%m")
    for c in SUM_COLS:
        if c not in df:
            df[c] = np.nan if c == "new_customers" else 0
    df["source"] = "Saved summary"
    currency = str(df["currency"].iloc[0]) if "currency" in df and len(df) else ""
    return derive(df.drop(columns=["summary", "currency"], errors="ignore")), currency


def merge_saved(current: pd.DataFrame, saved: pd.DataFrame) -> pd.DataFrame:
    """Add months from a saved summary that this file does not cover. This file wins where both have a month."""
    extra = saved[~saved["month"].isin(current["month"])]
    if extra.empty:
        return current
    return pd.concat([current, extra], ignore_index=True).sort_values("month", ignore_index=True)
