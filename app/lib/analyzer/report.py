"""Excel report: recommendations first, then one sheet per analysis, formatted
for business users (Indian digit grouping for rupees, percentages, frozen headers)."""
import io
from datetime import datetime

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .insights import Insight, insights_frame
from .metrics import Results
from .money import CURRENCIES
from .prepare import Prepared

_INR_FORMAT = '[>=10000000]"₹"##\\,##\\,##\\,##0;[>=100000]"₹"##\\,##\\,##0;"₹"##,##0'
_LABELS = {"aov": "Avg order value", "net_revenue": "Net revenue", "gross_value": "Gross order value",
           "failed_rate": "Failed orders %", "cod_share": "COD share", "name": "Name"}


def _label(col: str) -> str:
    return _LABELS.get(col, col.replace("_", " ").capitalize())


def _money_format(currency: str) -> str:
    if currency == "INR":
        return _INR_FORMAT
    sym = CURRENCIES.get(currency, "").strip()
    return f'"{sym} "#,##0' if sym else "#,##0"


def _is_money(col: str) -> bool:
    return any(k in col for k in ("revenue", "value", "aov", "monetary", "spend", "per_day", "discount",
                                  "contribution", "profit", "cost", "amount", "ads", "per_order")) \
        and not _is_pct(col) and not col.endswith("_days") and not col.startswith("orders") \
        and col not in ("share_discounted",)


def _is_pct(col: str) -> bool:
    return col.endswith(("_rate", "_share", "share", "retention", "margin")) or col.startswith("month_") \
        or col in ("mom_growth", "cum_share")


def _profit_sheets(profit, currency: str) -> list[tuple[str, pd.DataFrame]]:
    t, c = profit.totals, profit.costs
    summary = pd.concat([profit.waterfall.rename(columns={"step": "line"}),
                         pd.DataFrame([{"line": "Profit", "amount": t["profit"]}])], ignore_index=True)
    sym = CURRENCIES.get(currency, "").strip()
    used = pd.DataFrame([
        ("Product cost, share of selling price", f"{c.product_cost_pct:.0%}"),
        ("Shipping per shipped order", f"{sym}{c.shipping:,.0f}"),
        ("Extra cost per returned / RTO order", f"{sym}{c.return_shipping:,.0f}"),
        ("COD fee per delivered COD order", f"{sym}{c.cod_fee:,.0f}"),
        ("Payment-gateway fee on prepaid orders", f"{c.payment_fee_pct:.1%}"),
        ("Marketplace commission", f"{c.marketplace_fee_pct:.1%}"),
        ("Returned goods that cannot be resold", f"{c.unsellable_pct:.0%}"),
        ("Ad spend per month", f"{sym}{c.ads_per_month:,.0f}"),
    ] + [(f"Product cost for {cat}", f"{v:.0%}") for cat, v in c.category_cost_pct], columns=["cost", "value"])
    sheets = [("Profit", summary), ("Costs used", used)]
    if profit.by_payment is not None:
        sheets.append(("Profit by payment", profit.by_payment.rename(columns={"sold_rate": "sold_share"})))
    if profit.by_category is not None:
        sheets.append(("Profit by category", profit.by_category.rename(columns={"cost_pct": "product_cost_share"})))
    bm = profit.by_month.copy()
    sheets.append(("Profit by month", bm))
    return sheets


def _sheets(r: Results, items: list[Insight], prep: Prepared, profit=None) -> list[tuple[str, pd.DataFrame]]:
    k = r.kpis
    summary = pd.DataFrame([
        ("Period", f"{r.start:%d %b %Y} – {r.end:%d %b %Y}"),
        ("Orders", k.get("orders")), ("Successful orders", k.get("valid_orders")),
        ("Net revenue", k.get("net_revenue")), ("Gross order value", k.get("gross_value")),
        ("Avg order value", k.get("aov")), ("Customers", k.get("customers")),
        ("Failed orders (cancelled + returned/RTO + lost)", k.get("failed_rate")),
        ("Cancellation rate", k.get("cancel_rate")), ("Return / RTO rate", k.get("return_rate")),
        ("COD share", k.get("cod_share")), ("Avg rating", k.get("avg_rating")),
        ("Late deliveries", k.get("late_rate")), ("Median delivery days", k.get("median_delivery_days")),
        ("Repeat-customer rate", (r.repeat or {}).get("repeat_rate")),
    ], columns=["metric", "value"])
    seg = r.segments
    sheets = [
        ("Recommendations", insights_frame(items, r.currency)),
        ("Summary", summary),
        *(_profit_sheets(profit, r.currency) if profit is not None else []),
        ("Monthly", r.monthly),
        ("Categories", r.categories), ("Products", r.products),
        ("States", r.states), ("Regions", r.regions), ("City tiers", r.tiers), ("Top cities", r.cities),
        ("Payments", r.payments), ("COD vs prepaid", r.cod_vs_prepaid), ("Order status", r.outcomes),
        ("Channels", r.channels), ("Delivery vs rating", r.delivery),
        ("Customer segments", seg), ("Cohorts", None if r.cohorts is None else
                                     r.cohorts.pivot(index="cohort", columns="months_since_first", values="retention")
                                     .reset_index().rename(columns=lambda c: f"month_{c}" if isinstance(c, int) else c)),
        ("Festive season", r.festive), ("Weekdays", r.weekday),
        ("Data check", prep.quality),
    ]
    return [(n, df) for n, df in sheets if df is not None and not df.empty]


def excel_report(r: Results, items: list[Insight], prep: Prepared, source_name: str = "", profit=None) -> bytes:
    """`profit` (optional) adds Profit, Costs used and profit breakdown sheets."""
    buf = io.BytesIO()
    money_fmt = _money_format(r.currency)
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in _sheets(r, items, prep, profit):
            out = df.copy()
            for c in out.columns:
                if pd.api.types.is_datetime64_any_dtype(out[c]):
                    out[c] = out[c].dt.date
            cols = list(out.columns)
            out.columns = [_label(str(c)) for c in cols]
            out.to_excel(xw, sheet_name=name[:31], index=False)
            ws = xw.sheets[name[:31]]
            ws.freeze_panes = "A2"
            for j, col in enumerate(cols, start=1):
                letter = get_column_letter(j)
                head = ws.cell(row=1, column=j)
                head.font = Font(bold=True, color="FFFFFF")
                head.fill = PatternFill("solid", fgColor="257DE0")
                head.alignment = Alignment(wrap_text=True, vertical="top")
                # pandas 3: astype(str) keeps missing values missing, so blank cells count as length 0
                lengths = out.iloc[:, j - 1].astype(str).str.len().fillna(0)
                width = min(60, max(10, len(str(head.value)) + 2,
                                    int(lengths.quantile(0.9)) + 2 if len(out) else 10))
                ws.column_dimensions[letter].width = width
                fmt = None
                if (name == "Summary" and col == "value") or (name == "Costs used"):
                    continue
                if _is_pct(str(col)):
                    fmt = "0.0%"
                elif _is_money(str(col)):
                    fmt = money_fmt
                elif str(col) in ("orders", "customers", "units", "valid_orders"):
                    fmt = "#,##0"
                if fmt:
                    for cell in ws[letter][1:]:
                        cell.number_format = fmt
            if name == "Recommendations":
                for row in ws.iter_rows(min_row=2):
                    for cell in row:
                        cell.alignment = Alignment(wrap_text=True, vertical="top")
                for col_letter in ("D", "E", "F", "H"):
                    ws.column_dimensions[col_letter].width = 55
            if name == "Summary":
                for row in range(2, ws.max_row + 1):
                    metric, cell = ws.cell(row=row, column=1).value, ws.cell(row=row, column=2)
                    if isinstance(cell.value, (int, float)):
                        if any(w in metric for w in ("rate", "share", "Failed", "Late", "Repeat")):
                            cell.number_format = "0.0%"
                        elif any(w in metric for w in ("revenue", "value")):
                            cell.number_format = money_fmt
                        elif "rating" in metric or "days" in metric:
                            cell.number_format = "0.00"
                        else:
                            cell.number_format = "#,##0"
        about = pd.DataFrame([
            ("Report", "E-commerce analysis: recommendations and supporting tables"),
            ("Source file", source_name or "uploaded file"),
            ("Generated", datetime.now().strftime("%d %b %Y %H:%M")),
            ("Period analysed", f"{r.start:%d %b %Y} – {r.end:%d %b %Y}"),
            ("Market", prep.settings.market), ("Currency", prep.settings.currency),
            ("Net revenue", "Amount of orders not cancelled, returned (RTO) or lost."),
            ("Failed orders", "Cancelled + returned/RTO + lost or damaged, as a share of all orders."),
            ("Return rate", "Returned orders as a share of orders that were not cancelled."),
            ("Estimates", "Money estimates in Recommendations are rough, per year, and meant for ranking actions."),
            ("Customers", "Phone numbers, e-mails and names are replaced by codes (C00001 ...) in this report."),
        ], columns=["item", "detail"])
        about.to_excel(xw, sheet_name="About", index=False)
        ws = xw.sheets["About"]
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 20, 90
        for cell in ws[1]:
            cell.font = Font(bold=True)
    return buf.getvalue()
