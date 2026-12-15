"""Check your store: upload an orders export (CSV / Excel) and get the analysis, profit after costs,
a month-by-month comparison and a ranked to-do list.

Flow: 1 add your orders -> 2 check we read the file right -> 3 results (optional focus, then tabs).

Privacy: an uploaded file and everything computed from it live only in this visitor's session
(st.session_state), never in a cache shared between visitors, and "Remove my data now" drops them.
Customer IDs are replaced by codes while cleaning; real contacts are only used when the seller
downloads a campaign list. Only the built-in sample store's results are shared between visitors.
"""
import functools
import hashlib
import html
import logging
import threading
from contextlib import nullcontext
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lib.analyzer import (FIELDS, DataError, Settings, analyze, build_insights, excel_report, filter_lines,
                          list_sheets, prepare, read_file)
from lib.analyzer import india
from lib.analyzer.compare import METRICS, compare, merge_saved, monthly_summary, read_snapshot, to_snapshot
from lib.analyzer.metrics import items_for_share
from lib.analyzer.money import CURRENCIES, CURRENCY_LABELS, axis_unit, money
from lib.analyzer.privacy import contact_kind, mask_frame
from lib.analyzer.profit import Costs, default_costs, profit
from lib.analyzer.sources import adapt, detect_source, suggest
from lib.notes import plural
from lib.theme import palette, pct, stars
from lib.ui import Kpi, chart, data_view, findings, kpis, notice, panel_head, step_head
from lib.ui import sheet as panel

log = logging.getLogger("store_check")

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample" / "india_d2c_orders_sample.csv"
MAX_MB = 50
NOT_IN_FILE = "— not in my file —"
P = palette()
SOURCES = {"sample": "Try a sample store", "upload": "Use my own file"}
MARKETS = {"India": "India", "Other": "Another country"}
DATE_FORMATS = {"auto": "Work it out for me", "day_first": "Day first (31-12-2025)",
                "month_first": "Month first (12-31-2025)", "year_first": "Year first (2025-12-31)"}
LEVELS = {"row": "Each row's own amount", "order": "The order total, repeated on each row"}
MEMO = "_az_memo"


# ------------------------------------------------------------- memory
@st.cache_resource(show_spinner=False)
def _public_store() -> dict:
    """Results for the built-in sample store. It holds no private data, so visitors share them."""
    return {"lock": threading.Lock(), "slots": {}}


def memo(kind: str, key, fn, *, public: bool, keep: int = 3, spinner: str | None = None):
    """Remember a result. Uploaded files: in this visitor's session only (never shared, dropped by
    'Remove my data now' and when the session ends). The sample store: shared, as it is public."""
    if public:
        store = _public_store()
        lock, slots, keep = store["lock"], store["slots"], keep * 2
    else:
        lock, slots = nullcontext(), st.session_state.setdefault(MEMO, {})
    with lock:
        slot = slots.setdefault(kind, {})
        if key in slot:
            slot[key] = slot.pop(key)  # most recently used goes last
            return slot[key]
    with st.spinner(spinner) if spinner else nullcontext():
        value = fn()
    with lock:
        slot[key] = value
        while len(slot) > keep:
            slot.pop(next(iter(slot)))
    return value


def forget_my_data() -> None:
    """'Remove my data now': drop the file, its results and every choice made for it."""
    st.session_state.pop(MEMO, None)
    for k in [k for k in st.session_state if str(k).startswith("az_")]:
        del st.session_state[k]
    st.session_state["_az_upload_n"] = st.session_state.get("_az_upload_n", 0) + 1
    st.session_state["az_source"] = "upload"
    st.session_state["_az_forgot"] = True


def safe(fn) -> None:
    """Draw one tab; if it fails on an unusual file, say so and keep the rest of the page working."""
    try:
        fn()
    except DataError as exc:
        st.info(str(exc), icon=":material/info:")
    except Exception:
        log.exception("Section %s failed", fn.__name__)
        st.warning("This part couldn't be worked out for your file, so it was skipped. The other tabs are not "
                   "affected.", icon=":material/error:")


def _read(data: bytes, name: str, sheet: str | None):
    raw = read_file(data, name, sheet)
    src = detect_source(raw.columns)
    return adapt(raw, src), src


def _template_csv() -> bytes:
    df = pd.DataFrame([
        ["A1001", "05-10-2025 19:42", "9876543210", "Cotton Kurta", "Fashion", 1, 899, 899, 0, "UPI", "Delivered",
         "Jaipur", "Rajasthan", "302001", "Website", "10-10-2025", "09-10-2025", 5],
        ["A1001", "05-10-2025 19:42", "9876543210", "Ethnic Dupatta", "Fashion", 2, 399, 718, 80, "UPI", "Delivered",
         "Jaipur", "Rajasthan", "302001", "Website", "10-10-2025", "09-10-2025", 5],
        ["A1002", "06-10-2025 11:05", "priya@example.com", "Wireless Earbuds", "Electronics", 1, 1799, 1799, 0, "COD",
         "RTO", "Patna", "Bihar", "800001", "App", "12-10-2025", "", ""],
    ], columns=["order_id", "order_date", "customer_id", "product", "category", "quantity", "unit_price", "amount",
                "discount", "payment_method", "order_status", "city", "state", "pincode", "channel",
                "promised_date", "delivered_date", "rating"])
    return df.to_csv(index=False).encode("utf-8")


def _md(text: str) -> str:
    """Stop '$' amounts being read as LaTeX by st.markdown."""
    return str(text).replace("$", "\\$")


if st.session_state.pop("_az_forgot", False):
    st.toast("Your file and its results were removed from this session.", icon=":material/delete:")

# ----------------------------------------------------- step 1: add orders
with panel():
    step_head(1, "Add your orders", "Look around with a sample store, or upload an orders export from your shop. "
                                    "Works with **Shopify, WooCommerce, Amazon, Flipkart and Meesho** exports, or "
                                    "any spreadsheet with an order date and an amount.")
    source = st.segmented_control("Data", list(SOURCES), format_func=SOURCES.get, default="sample",
                                  key="az_source", label_visibility="collapsed") or "sample"
    public = source == "sample"
    if source == "upload":
        up = st.file_uploader("Your orders file", type=["csv", "tsv", "txt", "xlsx", "xlsm", "parquet"],
                              key=f"az_file_{st.session_state.get('_az_upload_n', 0)}",
                              help=f"CSV, Excel or Parquet. One row per order or per item ordered. Up to {MAX_MB} MB.")
        notice("lock", "**Your file stays private.** It is read in memory for this visit only: never saved, never "
                       "shared. Customer phone numbers, e-mails and names are swapped for codes like C00042 before "
                       "any analysis. Close the tab or press *Remove my data now* and it is gone.")
        if up is None:
            st.session_state.pop(MEMO, None)  # file removed from the box: forget its results too
            st.caption("No export at hand? Download the template (the column names we understand best) or the "
                       "sample file, fill it in and upload it.")
            with st.container(horizontal=True, gap="small"):
                st.download_button("Template CSV", _template_csv, "orders_template.csv", "text/csv",
                                   icon=":material/description:", on_click="ignore")
                st.download_button("Sample orders CSV", SAMPLE.read_bytes, SAMPLE.name, "text/csv",
                                   icon=":material/download:", on_click="ignore")
            st.stop()
        if up.size > MAX_MB * 1024 * 1024:
            st.error(f"This file is {up.size / 1048576:.0f} MB; the limit is {MAX_MB} MB. Export a shorter date "
                     "range, or remove columns you don't need, and try again.", icon=":material/error:")
            st.stop()
        data, name = up.getvalue(), up.name
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.caption(f"Using **{name}** ({up.size / 1048576:.1f} MB)")
            st.button("Remove my data now", on_click=forget_my_data, icon=":material/delete:", type="tertiary",
                      key="az_forget_top")
    else:
        data, name = SAMPLE.read_bytes(), SAMPLE.name
        st.caption("A made-up Indian online fashion and lifestyle store, Jan 2024 – Nov 2026, about 17,000 orders. "
                   "It is not a real company's data, but it is deliberately messy, like a real export.")
    digest = hashlib.sha1(data).hexdigest()

    sheet = None
    try:
        sheets = memo("sheets", digest, lambda: list_sheets(data, name), public=public)
        if len(sheets) > 1:
            sheet = st.selectbox("Which sheet has your orders?", sheets, key=f"az_sheet_{digest[:8]}")
        raw, src = memo("read", (digest, sheet), lambda: _read(data, name, sheet), public=public,
                        spinner="Reading your file…")
    except DataError as exc:
        st.error(str(exc), icon=":material/error:")
        st.stop()
    except Exception:
        log.exception("Could not read %s", name)
        st.error("We couldn't open this file. Save it as CSV (UTF-8) or as an .xlsx workbook and upload it again.",
                 icon=":material/error:")
        st.stop()

# ------------------------------------------------ step 2: check the match
suggested, level_guess = suggest(raw, src)
required_missing = "order_date" not in suggested or not ({"amount", "unit_price"} & set(suggested))
options = [NOT_IN_FILE] + list(raw.columns)
k = digest[:8]
with panel():
    step_head(2, "Check we read your file right",
              (f"Recognised as {'an' if src.name[0] in 'AEIOU' else 'a'} **{src.name}**. " if src else "")
              + f"We found **{len(suggested)} of {len(FIELDS)}** details we look for"
              + (". **The order date or the amount is missing: pick them below.**" if required_missing else
                 ". Only the order date and an amount are required; the rest unlock more of the analysis."))
    matches = st.expander("See or change how your columns were matched", expanded=required_missing)
with matches:
    if src:
        st.info(f"**Recognised: {src.name}.** {src.note}" + (
            "" if src.checked else " This format was set up from the platform's published column list and has "
                                   "not been tested on a real export yet, so check the matches below."),
            icon=":material/verified:")
    st.caption("Each box shows which column of your file we used for that detail (* = required). If one is "
               "wrong, pick the right column and press **Use these matches**.")
    with st.form(f"az_form_{k}", border=False):
        s1, s2, s3, s4 = st.columns(4)
        market = s1.selectbox("Country", list(MARKETS), format_func=MARKETS.get, key=f"az_market_{k}",
                              help="India adds states, city tiers, PIN codes and the Diwali season.")
        currency = s2.selectbox("Currency", list(CURRENCY_LABELS), format_func=CURRENCY_LABELS.get,
                                index=0 if market == "India" else 1, key=f"az_cur_{k}")
        date_fmt = s3.selectbox("Dates are written", list(DATE_FORMATS), format_func=DATE_FORMATS.get,
                                key=f"az_date_{k}",
                                help="We work it out from your dates. When a date could be read both ways, day first "
                                     "wins (as in India).")
        level = s4.selectbox("The amount column holds", list(LEVELS), format_func=LEVELS.get,
                             index=list(LEVELS).index(level_guess), key=f"az_level_{k}",
                             help="Some exports repeat the whole order's total on every item row. Pick the second "
                                  "option then, so orders are not counted twice.")
        cols = st.columns(3)
        mapping = {}
        for i, f in enumerate(FIELDS):
            current = suggested.get(f.key)
            choice = cols[i % 3].selectbox(f"{f.label}{' *' if f.required else ''}", options,
                                           index=options.index(current) if current in options else 0,
                                           help=f.help, key=f"az_map_{k}_{f.key}")
            if choice != NOT_IN_FILE:
                mapping[f.key] = choice
        st.form_submit_button("Use these matches", type="primary", icon=":material/check:")
    st.markdown("**The first rows of your file** (contact details hidden)")
    st.dataframe(mask_frame(raw.head(5)), hide_index=True, width="stretch")

settings = Settings(market=market, currency=currency, date_format=date_fmt, amount_level=level)
prep_key = (digest, sheet, tuple(sorted(mapping.items())), settings)
try:
    prep = memo("prepare", prep_key, lambda: prepare(raw, mapping, settings), public=public,
                spinner="Cleaning your data…")
except DataError as exc:
    st.error(str(exc), icon=":material/error:")
    st.stop()
except Exception:
    log.exception("Could not prepare %s", name)
    st.error("Something in this file stopped us from reading it. Check that the order date and amount columns "
             "are matched correctly in step 2.", icon=":material/error:")
    st.stop()
cur = prep.settings.currency
has = prep.has
total_orders = prep.lines["order_id"].nunique()


def m(v) -> str:
    return money(v, cur)


def money_axis(values) -> tuple[float, str]:
    s = pd.Series(values).abs()
    return axis_unit(float(s.max()) if len(s) and s.notna().any() else 0.0, cur)


def need(flag: str, what: str) -> bool:
    if has.get(flag):
        return True
    st.info(f"Add {what} to your file to see this.", icon=":material/add_column_right:")
    return False


# ------------------------------------------------------------- step 3
removed = int(prep.quality.loc[prep.quality["check"].str.startswith("Removed"), "rows"].sum())
with panel():
    step_head(3, "Your results", f"**{plural(total_orders, 'order')}** from {prep.start:%d %b %Y} to {prep.end:%d %b %Y}"
              + (f" · {plural(removed, 'row')} skipped" if removed else "") + ". Start with the **To-do list**, then look "
              "through the other tabs.")
    with st.expander("What we fixed or skipped in your file"):
        left, right = st.columns([1, 1.2], gap="large")
        with left:
            st.dataframe(prep.quality, hide_index=True, width="stretch",
                         column_config={"rows": st.column_config.NumberColumn("Rows", format="localized"),
                                        "check": st.column_config.TextColumn("Check", width="medium"),
                                        "note": st.column_config.TextColumn("Note", width="large")})
            st.caption(f"Dates were read as {prep.date_format_used}.")
        with right:
            for key, label in (("payment", "Payment methods"), ("status", "Order statuses"), ("state", "States")):
                vm = prep.value_maps.get(key)
                if vm is not None and not vm.empty:
                    st.markdown(f"**{label}: how we read your values**")
                    st.dataframe(vm.head(40), hide_index=True, width="stretch",
                                 height=min(36 * (len(vm.head(40)) + 1), 250))

# --------------------------------------------------------------- focus
months = pd.date_range(pd.Timestamp(prep.start).replace(day=1), pd.Timestamp(prep.end).replace(day=1), freq="MS")
fk = f"{k}_{st.session_state.get('az_reset', 0)}"


def _show_everything() -> None:
    st.session_state["az_reset"] = st.session_state.get("az_reset", 0) + 1


with st.container(key="filterbar-az"):
    panel_head("Look at part of your data (optional)",
               "Everything below uses all your orders. To zoom in, say on the festive months or on one state, "
               "narrow it here: every tab updates straight away.")
    f1, f2, f3 = st.columns([2.2, 1.6, 1.6], vertical_alignment="bottom")
    if len(months) > 1:
        period = f1.select_slider("Months to include", options=list(months), value=(months[0], months[-1]),
                                  format_func=lambda d: f"{d:%b %Y}", key=f"az_period_{fk}")
    else:
        period = (months[0], months[0])
        f1.caption(f"All orders are from {months[0]:%B %Y}.")
    state_opts = sorted(prep.lines["state"].dropna().unique()) if has.get("state") else []
    sel_states = f2.multiselect("Only these states", state_opts, key=f"az_states_{fk}", disabled=not state_opts,
                                placeholder=f"All {len(state_opts)} states" if state_opts else "No state column")
    cat_opts = sorted(prep.lines["category"].dropna().unique()) if has.get("category") else []
    sel_cats = f3.multiselect("Only these categories", cat_opts, key=f"az_cats_{fk}", disabled=not cat_opts,
                              placeholder=f"All {len(cat_opts)} categories" if cat_opts else "No category column")
    status_row = st.container(horizontal=True, vertical_alignment="center", gap="small")
start = max(period[0].date(), prep.start)
end = min((period[1] + pd.offsets.MonthEnd(0)).date(), prep.end)
narrowed = bool(sel_states or sel_cats or period[0] != months[0] or period[1] != months[-1])

# --------------------------------------------------------------- costs
COST_FIELDS = [  # key, label, unit, help
    ("product_cost_pct", "Product cost", "%",
     "What you pay to make or buy an item, as a share of its selling price. An item you sell for ₹1,000 that "
     "costs you ₹450 is 45%."),
    ("shipping", "Shipping per order", "money", "Courier charge plus box, tape and label for one order."),
    ("return_shipping", "Return cost per order", "money",
     "What the courier charges to bring back a returned or refused (RTO) parcel."),
    ("cod_fee", "COD fee per order", "money", "What the courier charges to collect cash on delivery (COD)."),
    ("payment_fee_pct", "Online payment fee", "%",
     "What your payment gateway (Razorpay, PayU, Cashfree…) keeps from each prepaid order. Often about 2%."),
    ("marketplace_fee_pct", "Marketplace fee", "%",
     "If you sell on a marketplace, its commission as a share of the price. 0 for your own website."),
    ("unsellable_pct", "Returns you can't resell", "%",
     "Share of returned items that come back damaged or used, so they can't be sold again."),
    ("ads_per_month", "Ads per month", "money", "Meta, Google and influencer spend in an average month."),
]


def _aov() -> float:
    o = prep.lines.loc[~prep.lines["failed"]].groupby("order_id")["amount"].sum()
    return float(o.mean()) if len(o) else float("nan")


saved_costs = st.session_state.get("az_costs")
costs_set = bool(saved_costs and saved_costs.get("currency") == cur and st.session_state.get("az_costs_set"))
costs = saved_costs["costs"] if costs_set else memo("defaults", (prep_key, "costs"),
                                                    lambda: default_costs(cur, _aov()), public=public)


def _cost_key(name: str) -> str:
    """Going back to the starting guesses gives the fields new keys: with the old keys the browser would keep
    showing the numbers that were typed in."""
    return f"az_cost_{name}_{st.session_state.get('az_reset_costs', 0)}"


def _save_costs(currency: str, base: pd.DataFrame | None, current_overrides: tuple) -> None:
    vals = {}
    for key, _, unit, _ in COST_FIELDS:
        v = st.session_state.get(_cost_key(key))
        vals[key] = float(v or 0) / 100 if unit == "%" else float(v or 0)
    overrides = dict(current_overrides)
    edits = st.session_state.get(_cost_key("cats"))
    if base is not None and edits:
        for idx, change in edits.get("edited_rows", {}).items():
            cat, val = base.loc[int(idx), "category"], change.get("cost")
            if val is None or pd.isna(val):
                overrides.pop(cat, None)
            else:
                overrides[cat] = float(val) / 100
    vals["category_cost_pct"] = tuple(sorted((c, v) for c, v in overrides.items()
                                             if abs(v - vals["product_cost_pct"]) > 1e-9))
    st.session_state["az_costs"] = {"currency": currency, "costs": Costs(**vals)}
    st.session_state["az_costs_set"] = True


def _reset_costs() -> None:
    for key in [k for k in st.session_state if str(k).startswith("az_cost")]:
        del st.session_state[key]
    st.session_state["az_reset_costs"] = st.session_state.get("az_reset_costs", 0) + 1


# ------------------------------------------------------------ analysis
def _run():
    lines = filter_lines(prep.lines, start, end, sel_states, sel_cats)
    r = analyze(prep, lines)
    pr = profit(prep, lines, costs)
    return r, pr, build_insights(r, prep, pr if costs_set else None)


try:
    r, pr, items = memo("analysis", (prep_key, start, end, tuple(sel_states), tuple(sel_cats), costs, costs_set),
                        _run, public=public, keep=4, spinner="Working it out…")
except DataError as exc:
    with status_row:
        st.button("Show everything", on_click=_show_everything, icon=":material/filter_alt_off:", key="az_reset_btn")
    st.info(str(exc) + " Press **Show everything** to see all your orders again.", icon=":material/filter_alt_off:")
    st.stop()
kp = r.kpis

with status_row:
    if narrowed:
        bits = []
        if period[0] != months[0] or period[1] != months[-1]:  # name the months only when they were narrowed
            bits.append(f"{start:%b %Y}" if start.replace(day=1) == end.replace(day=1)
                        else f"{start:%b %Y} – {end:%b %Y}")
        bits += [", ".join(sel_states[:3]) + (f" +{len(sel_states) - 3}" if len(sel_states) > 3 else "")] * bool(sel_states)
        bits += [", ".join(sel_cats[:3]) + (f" +{len(sel_cats) - 3}" if len(sel_cats) > 3 else "")] * bool(sel_cats)
        st.html(f'<p class="focus-line"><b>Showing {int(kp["orders"]):,} of {plural(total_orders, 'order')}</b> · '
                + " · ".join(html.escape(b) for b in bits) + "</p>")
        st.button("Show everything", on_click=_show_everything, icon=":material/filter_alt_off:", type="tertiary",
                  key="az_reset_btn")
    else:
        st.html(f'<p class="focus-line">Showing <b>all {plural(total_orders, 'order')}</b></p>')


# ================================================================= tabs
def tab_todo():
    st.caption("What to do first, based on your orders. The money amounts are rough yearly estimates, only there to "
               "help you choose what to work on first.")
    if not costs_set:
        notice("info", "Enter your costs in the **Profit** tab to add profit advice to this list.")
    groups = [("Do this first", lambda i: i.kind == "action" and i.priority == "High", "red"),
              ("Do this next", lambda i: i.kind == "action" and i.priority == "Medium", "orange"),
              ("Worth knowing", lambda i: i.kind == "action" and i.priority == "Low", "blue"),
              ("Going well", lambda i: i.kind == "strength", "green"),
              ("Add these to your file for more", lambda i: i.kind == "data", "gray")]
    for title, test, color in groups:
        chosen = [i for i in items if test(i)]
        if not chosen:
            continue
        st.subheader(f"{title} ({len(chosen)})")
        cols = st.columns(2, gap="medium")
        for n, item in enumerate(chosen):
            with cols[n % 2], panel():
                st.markdown(f":{color}-badge[{item.priority + ' priority' if item.kind == 'action' else title}] "
                            f":gray-badge[{item.area}]")
                st.markdown(f"**{_md(item.title)}**")
                st.markdown(_md(item.finding))
                st.markdown(f"**What to do:** {_md(item.action)}")
                if item.impact_note:
                    st.caption(_md(item.impact_note))
    if not items:
        st.info("Nothing to flag for this part of your data. Try **Show everything**.")


def tab_summary():
    tiles = [Kpi("Revenue", m(kp["net_revenue"]), help="Money from orders that were not cancelled, returned or lost."),
             Kpi("Orders", f"{int(kp['orders']):,}"),
             Kpi("Average order value", m(kp["aov"]), help="Revenue divided by the orders that went through.")]
    if has.get("customer") and r.repeat:
        tiles += [Kpi("Customers", f"{int(r.repeat['customers']):,}"),
                  Kpi("Bought again", pct(r.repeat["repeat_rate"]),
                      help="Share of customers with two or more orders that went through.")]
    if has.get("status"):
        tiles.append(Kpi("Orders that failed", pct(kp["failed_rate"]), higher_is_better=False,
                         help="Cancelled, returned (including RTO) or lost."))
    if has.get("payment"):
        tiles.append(Kpi("Paid cash on delivery", pct(kp["cod_share"]), higher_is_better=None))
    if has.get("rating"):
        tiles.append(Kpi("Average rating", stars(kp["avg_rating"])))
    kpis(tiles[:8])

    mon = r.monthly
    div, unit = money_axis(mon["net_revenue"])
    fig = go.Figure()
    fig.add_bar(x=mon["month"], y=mon["net_revenue"] / div, name="Revenue",
                marker_color=[P.primary if not p else P.sequential[2] for p in mon["partial"]],
                customdata=[[m(v), int(o)] for v, o in zip(mon["net_revenue"], mon["valid_orders"])],
                hovertemplate="<b>%{x|%b %Y}</b><br>%{customdata[0]}<br>%{customdata[1]:,} orders<extra></extra>")
    if has.get("india"):
        for d in india.DIWALI.values():
            if r.start <= d <= r.end:
                fig.add_vline(x=pd.Timestamp(d).replace(day=1).timestamp() * 1000, line_dash="dot",
                              line_color=P.axis, annotation_text="Diwali", annotation_position="top",
                              annotation_font_color=P.ink_2)
    fig.update_layout(title="Revenue by month", yaxis_title=unit, xaxis=dict(dtick="M3", tickformat="%b %Y"),
                      showlegend=False)
    notes = (["Lighter bars are months your file only partly covers."] * bool(mon["partial"].any())
             + ["Dotted lines mark Diwali."] * bool(has.get("india")))
    chart(fig, 360, note=" ".join(notes) or None, data=mon[["month", "orders", "valid_orders", "net_revenue", "aov",
                                                             "customers", "new_customers", "failed_rate",
                                                             "mom_growth", "partial"]],
          file_name="monthly.csv",
          column_config={"month": st.column_config.DateColumn("Month", format="MMM YYYY"),
                         "valid_orders": st.column_config.NumberColumn("Orders that went through"),
                         "net_revenue": st.column_config.NumberColumn("Revenue", format="localized"),
                         "aov": st.column_config.NumberColumn("Avg order value", format="%.0f"),
                         "failed_rate": st.column_config.NumberColumn("Failed", format="percent"),
                         "mom_growth": st.column_config.NumberColumn("Change vs month before", format="percent"),
                         "partial": st.column_config.CheckboxColumn("Part month")})

    left, right = st.columns(2, gap="large")
    with left:
        if r.heatmap is not None:
            hm = r.heatmap.pivot_table(index="dow", columns="hour", values="orders", aggfunc="sum").reindex(
                index=range(1, 8), columns=range(24)).fillna(0)
            fig = go.Figure(go.Heatmap(z=hm.values, x=[f"{h:02d}" for h in hm.columns],
                                       y=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                                       colorscale=P.sequential_scale, showscale=False, xgap=1, ygap=1,
                                       hovertemplate="%{y} %{x}:00<br>%{z:,} orders<extra></extra>"))
            fig.update_layout(title="When people order (day × hour)", yaxis=dict(autorange="reversed"),
                              xaxis=dict(dtick=3))
            chart(fig, 330, note="Darker = more orders. Good times for sales, posts and messages.")
        else:
            w = r.weekday
            fig = go.Figure(go.Bar(x=w["weekday"], y=w["orders_per_day"], marker_color=P.primary,
                                   hovertemplate="%{x}: %{y:.1f} orders a day<extra></extra>"))
            fig.update_layout(title="Orders per day, by day of the week", yaxis_title="orders a day")
            chart(fig, 330)
    with right:
        if has.get("customer"):
            fig = go.Figure()
            fig.add_bar(x=mon["month"], y=mon["new_customers"], name="New customers", marker_color=P.primary,
                        hovertemplate="%{x|%b %Y}: %{y:,} new<extra></extra>")
            fig.add_bar(x=mon["month"], y=mon["returning_customers"], name="Returning customers",
                        marker_color=P.orange, hovertemplate="%{x|%b %Y}: %{y:,} returning<extra></extra>")
            fig.update_layout(title="New and returning customers each month", barmode="stack", bargap=0.15,
                              yaxis_title="customers", xaxis=dict(tickformat="%b %Y"),
                              legend=dict(traceorder="normal"))
            chart(fig, 330)
        else:
            fig = go.Figure(go.Scatter(x=mon["month"], y=mon["aov"], mode="lines+markers",
                                       line=dict(color=P.primary, width=2),
                                       marker=dict(size=8, line=dict(color=P.surface, width=2)),
                                       hovertemplate="%{x|%b %Y}: %{y:,.0f}<extra></extra>"))
            fig.update_layout(title="Average order value by month", yaxis_title=CURRENCY_LABELS[cur].split()[0])
            chart(fig, 330)

    if r.festive is not None:
        st.subheader("Festive season")
        fe = r.festive
        div, unit = money_axis(pd.concat([fe["festive_per_day"], fe["normal_per_day"]]))
        fig = go.Figure()
        fig.add_bar(x=fe["year"].astype(str), y=fe["normal_per_day"] / div, name="Normal days", marker_color=P.primary,
                    customdata=[m(v) for v in fe["normal_per_day"]],
                    hovertemplate="%{x}: %{customdata} a day<extra></extra>")
        fig.add_bar(x=fe["year"].astype(str), y=fe["festive_per_day"] / div, name="Festive season",
                    marker_color=P.orange, customdata=[m(v) for v in fe["festive_per_day"]],
                    hovertemplate="%{x}: %{customdata} a day<extra></extra>")
        fig.update_layout(title="Revenue per day: festive season vs normal days", barmode="group",
                          yaxis_title=f"{unit} per day")
        c1, c2 = st.columns([1.2, 1], gap="large")
        with c1:
            chart(fig, 320)
        with c2:
            st.caption(f"Festive season = from {india.FESTIVE_DAYS_BEFORE} days before Diwali to "
                       f"{india.FESTIVE_DAYS_AFTER} days after (Navratri, Dussehra and the big online sales). Normal "
                       "days = the 90 days before and 60 days after, outside any festive window.")
            st.dataframe(fe[["year", "diwali", "festive_revenue", "uplift", "share_of_12_months"]], hide_index=True,
                         width="stretch",
                         column_config={"year": st.column_config.NumberColumn("Year", format="%d"),
                                        "diwali": st.column_config.DateColumn("Diwali", format="DD MMM"),
                                        "festive_revenue": st.column_config.NumberColumn("Festive revenue",
                                                                                         format="localized"),
                                        "uplift": st.column_config.NumberColumn("× a normal day", format="%.1f×"),
                                        "share_of_12_months": st.column_config.NumberColumn("Share of the year",
                                                                                            format="percent")})


def tab_profit():
    t = pr.totals
    sym = CURRENCIES.get(cur, "").strip() or cur
    if not costs_set:
        notice("info", "**These profit figures use starting guesses for your costs.** Put in your own numbers below "
                       "(it takes a minute) to see your real profit. Until then, treat this tab as an example.")
    with st.expander("**Your costs**" + (" · your numbers" if costs_set else " · starting guesses, change them"),
                     expanded=not costs_set):
        st.caption("Rough numbers are fine. They are kept for this visit only.")
        with st.form("az_cost_form", border=False):
            cols = st.columns(4)
            for i, (key, label, unit, help_text) in enumerate(COST_FIELDS):
                v = getattr(costs, key)
                if unit == "%":
                    cols[i % 4].number_input(f"{label} (%)", 0.0, 100.0, round(v * 100, 2),
                                             step=1.0 if key != "payment_fee_pct" else 0.1, format="%.1f",
                                             help=help_text, key=_cost_key(key))
                else:
                    cols[i % 4].number_input(f"{label} ({sym})", 0.0, None, float(v), step=5.0, format="%.0f",
                                             help=help_text, key=_cost_key(key))
            base = None
            if has.get("category"):
                cats = sorted(prep.lines["category"].dropna().unique())
                over = dict(costs.category_cost_pct)
                base = pd.DataFrame({"category": cats,
                                     "cost": [round(over.get(c, costs.product_cost_pct) * 100, 1) for c in cats]})
                st.markdown("**Product cost by category** (optional: change the ones that differ)")
                st.data_editor(base, hide_index=True, width="stretch", disabled=["category"], key=_cost_key("cats"),
                               height=min(36 * (len(base) + 1) + 3, 320),
                               column_config={"category": st.column_config.TextColumn("Category", width="medium"),
                                              "cost": st.column_config.NumberColumn("Product cost (%)", min_value=0,
                                                                                    max_value=100, format="%.0f")})
            st.form_submit_button("Update profit", type="primary", icon=":material/calculate:",
                                  on_click=_save_costs, args=(cur, base, costs.category_cost_pct))
        if costs_set:
            st.button("Go back to the starting guesses", on_click=_reset_costs, type="tertiary",
                      icon=":material/undo:", key="az_cost_reset")

    lost = t["failed_cost"]
    kpis([Kpi("Revenue", m(t["revenue"])),
          Kpi("Total costs", m(t["revenue"] - t["profit"]), help="Products, shipping, fees, returns and ads."),
          Kpi("Profit", m(t["profit"]), help="What is left after every cost."),
          Kpi("Profit margin", pct(t["margin"]), help="Profit as a share of revenue."),
          Kpi("Profit per order sold", m(t["profit_per_sold_order"])),
          Kpi("Cost of returns", m(lost), higher_is_better=False,
              help="Returns, RTO and lost parcels: shipping both ways and goods that could not be sold again.")])

    wf = pr.waterfall
    div, unit = money_axis(pd.concat([wf["amount"], pd.Series([t["profit"]])]))
    steps = list(wf["step"]) + ["Profit"]
    values = list(wf["amount"]) + [t["profit"]]
    fig = go.Figure(go.Waterfall(
        x=steps, y=[v / div for v in values], measure=["absolute"] + ["relative"] * (len(wf) - 1) + ["total"],
        increasing=dict(marker=dict(color=P.primary)), decreasing=dict(marker=dict(color=P.sequential[4])),
        totals=dict(marker=dict(color=P.primary if t["profit"] >= 0 else P.critical)),
        connector=dict(line=dict(color=P.axis, width=1)), customdata=[m(v) for v in values],
        hovertemplate="<b>%{x}</b><br>%{customdata}<extra></extra>"))
    fig.update_layout(title="From revenue to profit", yaxis_title=unit, showlegend=False)
    if not t["revenue"] or pd.isna(t["margin"]):
        takeaway = None
    elif t["margin"] >= 0:
        takeaway = f"Of every {sym}100 of revenue, about {sym}{t['margin'] * 100:,.0f} is left as profit."
    else:
        takeaway = (f"Every {sym}100 of revenue costs about {sym}{(1 - t['margin']) * 100:,.0f} to earn: you lose "
                    f"about {sym}{-t['margin'] * 100:,.0f}.")
    chart(fig, 360, note=takeaway,
          data=pd.DataFrame({"step": steps, "amount": values}), file_name="profit_steps.csv")

    left, right = st.columns(2, gap="large")
    with left:
        bp = pr.by_payment
        if bp is not None and len(bp) > 1:
            fig = go.Figure(go.Bar(x=bp["name"], y=bp["per_order_placed"],
                                   marker_color=[P.orange if n == "COD" else P.primary for n in bp["name"]],
                                   customdata=[[m(v), int(o), s] for v, o, s in zip(bp["per_order_placed"], bp["orders"],
                                                                                     bp["sold_rate"])],
                                   hovertemplate="<b>%{x}</b><br>%{customdata[0]} per order placed<br>"
                                                 "%{customdata[1]:,} orders, %{customdata[2]:.0%} went through"
                                                 "<extra></extra>"))
            fig.update_layout(title="Profit per order placed: COD vs prepaid", yaxis_title=sym)
            chart(fig, 320, note="Counts every order placed, including those refused at the door, so the cost of "
                                 "RTO is included.", data=bp, file_name="profit_by_payment.csv")
        else:
            need("payment", "a payment method column")
    with right:
        bm = pr.by_month
        div, unit = money_axis(bm["profit"])
        fig = go.Figure(go.Bar(x=bm["month"], y=bm["profit"] / div,
                               marker_color=[P.primary if v >= 0 else P.critical for v in bm["profit"]],
                               customdata=[[m(p), m(v)] for p, v in zip(bm["profit"], bm["revenue"])],
                               hovertemplate="<b>%{x|%b %Y}</b><br>Profit %{customdata[0]}<br>Revenue "
                                             "%{customdata[1]}<extra></extra>"))
        fig.update_layout(title="Profit by month", yaxis_title=unit, xaxis=dict(tickformat="%b %Y"))
        chart(fig, 320, note="Red bars are months that lost money." if (bm["profit"] < 0).any() else None,
              data=bm, file_name="profit_by_month.csv")

    cats = pr.by_category
    if cats is not None and not cats.empty:
        top = cats.head(15).iloc[::-1]
        div, unit = money_axis(top["contribution"])
        fig = go.Figure(go.Bar(y=top["name"], x=top["contribution"] / div, orientation="h",
                               marker_color=[P.primary if v >= 0 else P.critical for v in top["contribution"]],
                               customdata=[[m(c), m(v), mg] for c, v, mg in zip(top["contribution"], top["revenue"],
                                                                                top["margin"])],
                               hovertemplate="<b>%{y}</b><br>Profit before ads %{customdata[0]} on "
                                             "%{customdata[1]} of sales (%{customdata[2]:.0%})<extra></extra>"))
        fig.update_layout(title="Which categories make money", xaxis=dict(title=unit, showgrid=True, gridcolor=P.grid),
                          yaxis=dict(ticksuffix="  "))
        losing = cats[cats["contribution"] < 0]["name"].tolist()
        chart(fig, max(300, 28 * len(top) + 90),
              note=("Red bars lose money after costs: " + ", ".join(losing[:4]) + "." if losing else
                    "Profit after product cost, shipping, fees and returns (before ads)."),
              data=cats, file_name="profit_by_category.csv")
    st.caption("How it's worked out: an order that went through earns its price minus the product cost, shipping and "
               "the payment or COD fee. An order that came back costs shipping both ways plus the items that can't be "
               "sold again. A lost order costs shipping plus the full product cost. Cancelled orders cost nothing. "
               "Ad spend is taken off per month.")


SHORT = {"net_revenue": "Revenue", "orders": "Orders", "aov": "Avg order value", "new_customers": "New customers",
         "failed_rate": "Failed orders", "cod_share": "Paid by COD", "late_rate": "Delivered late",
         "avg_rating": "Avg rating", "profit": "Profit", "margin": "Profit margin"}


def _fmt(kind: str, v) -> str:
    if v is None or pd.isna(v):
        return "–"
    return {"money": m, "count": lambda x: f"{x:,.0f}", "pct": pct,
            "rating": lambda x: f"{x:.2f} ★"}[kind](v)


def _pname(a: pd.Timestamp, b: pd.Timestamp) -> str:
    if a == b:
        return f"{a:%b %Y}"
    return f"{a:%b}–{b:%b %Y}" if a.year == b.year else f"{a:%b %Y}–{b:%b %Y}"


def tab_compare():
    lines = filter_lines(prep.lines, None, None, sel_states, sel_cats)
    by_month = None
    if costs_set:
        by_month = memo("profit_all", (prep_key, tuple(sel_states), tuple(sel_cats), costs),
                        lambda: profit(prep, lines, costs).by_month, public=public)
    summary = memo("monthly", (prep_key, tuple(sel_states), tuple(sel_cats), costs if costs_set else None),
                   lambda: monthly_summary(lines, by_month), public=public)
    st.caption("Compares whole months. It uses all your months; the state and category choices above still apply.")

    with st.expander("Add months from a saved summary (optional)"):
        st.caption("A saved summary holds only monthly totals from an earlier visit: no customers, products or "
                   "addresses. Download one in the **Download** tab, then add it here next time to compare across "
                   "more months than one export covers.")
        snap = st.file_uploader("Saved summary (CSV)", type=["csv"], key=f"az_snap_{st.session_state.get('_az_upload_n', 0)}")
    if snap is not None:
        try:
            saved, saved_cur = read_snapshot(snap.getvalue())
            if saved_cur and saved_cur != cur:
                st.warning(f"The saved summary is in {saved_cur}, this file in {cur}, so it was not added.")
            elif sel_states or sel_cats:
                st.info("Saved months cover your whole store, so they are left out while states or categories "
                        "are chosen above.")
            else:
                before = len(summary)
                summary = merge_saved(summary, saved)
                st.success(f"Added {len(summary) - before} earlier months from the saved summary.",
                           icon=":material/history:")
        except DataError as exc:
            st.error(str(exc), icon=":material/error:")

    all_months = list(summary["month"])
    if len(all_months) < 2:
        st.info("Your file covers only one month, so there is nothing to compare yet. Add a saved summary, or come "
                "back next month.", icon=":material/calendar_month:")
        return
    last_is_partial = pd.Timestamp(prep.end) < (summary["month"].max() + pd.offsets.MonthEnd(0)).normalize()
    full = all_months[:-1] if last_is_partial else all_months
    modes = {"month": "Last month vs the month before", "quarter": "Last 3 months vs the 3 before",
             "year": "Last month vs a year earlier", "custom": "Pick the months"}
    if len(full) < 6:
        modes.pop("quarter")
    if len(full) < 13:
        modes.pop("year")
    if len(full) < 2:
        modes.pop("month")
    mode = st.segmented_control("Compare", list(modes), format_func=modes.get, key=f"az_cmp_mode_{len(modes)}",
                                default=next(iter(modes)), label_visibility="collapsed") or next(iter(modes))
    if mode == "month":
        a, b = (full[-2], full[-2]), (full[-1], full[-1])
    elif mode == "quarter":
        a, b = (full[-6], full[-4]), (full[-3], full[-1])
    elif mode == "year":
        a, b = (full[-13], full[-13]), (full[-1], full[-1])
    else:
        c1, c2 = st.columns(2, gap="large")
        fmt = lambda d: f"{d:%b %Y}"  # noqa: E731
        a = c1.select_slider("Earlier period", options=all_months, value=(all_months[0], all_months[0]),
                             format_func=fmt, key=f"az_cmp_a_{k}_{len(all_months)}")
        b = c2.select_slider("Later period", options=all_months, value=(all_months[-1], all_months[-1]),
                             format_func=fmt, key=f"az_cmp_b_{k}_{len(all_months)}")
    if last_is_partial and mode != "custom":
        st.caption(f"{all_months[-1]:%B %Y} is left out because your file ends on {prep.end:%d %b}, before the month "
                   "is over.")
    res = compare(summary, a, b)
    na, nb = _pname(*a), _pname(*b)

    tiles = []
    for row in res.itertuples():
        if row.kind == "pct":
            delta = None if pd.isna(row.change) else f"{row.change * 100:+.1f} pts vs {na}"
        elif row.kind == "rating":
            delta = None if pd.isna(row.change) else f"{row.change:+.2f} vs {na}"
        else:
            delta = None if pd.isna(row.change) else f"{row.change * 100:+.1f}% vs {na}"
        better = dict((k_, b_) for k_, _, _, b_ in METRICS)[row.key]
        tiles.append(Kpi(SHORT[row.key], _fmt(row.kind, row.second), delta=delta, higher_is_better=better,
                         help=f"{row.metric}. {na}: {_fmt(row.kind, row.first)}."))
    st.subheader(f"{nb} compared with {na}")
    kpis(tiles)

    said = []
    for row in res.dropna(subset=["verdict"]).assign(size=lambda d: d["change"].abs()).sort_values(
            "size", ascending=False).itertuples():
        if row.kind in ("pct", "rating"):
            unit_ = " points" if row.kind == "pct" else ""
            amount = f"{abs(row.change) * (100 if row.kind == 'pct' else 1):.1f}{unit_}"
            word = "went up" if row.change > 0 else "went down"
            said.append(f"**{row.metric} {word} by {amount}** {_fmt(row.kind, row.second)} in {nb}, against "
                        f"{_fmt(row.kind, row.first)} in {na}. That is {row.verdict}.")
        else:
            word = "rose" if row.change > 0 else "fell"
            said.append(f"**{row.metric} {word} {abs(row.change):.0%}** {_fmt(row.kind, row.second)} in {nb}, "
                        f"against {_fmt(row.kind, row.first)} in {na}.")
        if len(said) == 5:
            break
    if said:
        findings(said, title="What changed")

    show = {"net_revenue": "Revenue", "orders": "Orders", "failed_rate": "Failed orders"}
    if "profit" in summary and summary["profit"].notna().any():
        show["profit"] = "Profit"
    metric = st.segmented_control("Show", list(show), format_func=show.get, key=f"az_cmp_metric_{len(show)}",
                                  default="net_revenue", label_visibility="collapsed") or "net_revenue"
    kind = {k_: kd for k_, _, kd, _ in METRICS}[metric]
    s = summary.sort_values("month")
    picked = s["month"].between(a[0], a[1]) | s["month"].between(b[0], b[1])
    colors = [P.primary if p else (P.sequential[3] if src_ == "Saved summary" else P.sequential[5])
              for p, src_ in zip(picked, s["source"])]
    if kind == "money":
        div, unit = money_axis(s[metric])
        y, ytitle, tick = s[metric] / div, unit, None
    elif kind == "pct":
        y, ytitle, tick = s[metric], None, ".0%"
    else:
        y, ytitle, tick = s[metric], None, None
    fig = go.Figure(go.Bar(x=s["month"], y=y, marker_color=colors,
                           customdata=[[_fmt(kind, v), src_] for v, src_ in zip(s[metric], s["source"])],
                           hovertemplate="<b>%{x|%b %Y}</b><br>%{customdata[0]}<br>%{customdata[1]}<extra></extra>"))
    fig.update_layout(title=f"{show[metric]} by month", yaxis=dict(title=ytitle, tickformat=tick),
                      xaxis=dict(tickformat="%b %Y"))
    note = "Darker bars are the two periods being compared."
    if (s["source"] == "Saved summary").any():
        note += " The lightest bars come from your saved summary."
    chart(fig, 340, note=note, data=summary.drop(columns=["source"]), file_name="monthly_summary.csv",
          column_config={"month": st.column_config.DateColumn("Month", format="MMM YYYY")})


def tab_products():
    if need("category", "a product category column"):
        cats = r.categories
        top = cats.head(15).iloc[::-1]
        div, unit = money_axis(top["net_revenue"])
        fig = go.Figure(go.Bar(y=top["name"], x=top["net_revenue"] / div, orientation="h", marker_color=P.primary,
                               customdata=[[m(v), s] for v, s in zip(top["net_revenue"], top["share"])],
                               hovertemplate="<b>%{y}</b><br>%{customdata[0]} (%{customdata[1]:.1%})<extra></extra>"))
        fig.update_layout(title="Revenue by category", xaxis=dict(title=unit, showgrid=True, gridcolor=P.grid),
                          yaxis=dict(ticksuffix="  "))
        left, right = st.columns([1, 1.25], gap="large")
        with left:
            chart(fig, max(280, 28 * len(top) + 90),
                  note=f"{items_for_share(cats, 0.8)} of {len(cats)} categories bring in 80% of your revenue.")
        with right:
            st.dataframe(cats[["name", "net_revenue", "share", "cum_share", "orders", "return_rate", "avg_rating"]],
                         hide_index=True, width="stretch",
                         column_config={"name": st.column_config.TextColumn("Category", width="medium"),
                                        "net_revenue": st.column_config.NumberColumn("Revenue", format="localized"),
                                        "share": st.column_config.ProgressColumn("Share", format="percent",
                                                                                 min_value=0, max_value=1),
                                        "cum_share": st.column_config.NumberColumn("Running total",
                                                                                   format="percent"),
                                        "orders": st.column_config.NumberColumn("Orders", format="localized"),
                                        "return_rate": st.column_config.NumberColumn("Returned", format="percent"),
                                        "avg_rating": st.column_config.NumberColumn("Rating", format="%.2f")})
    if has.get("product") and r.products is not None:
        prods = r.products
        st.subheader("Products")
        st.caption(f"{items_for_share(prods, 0.8)} of {len(prods):,} products bring in 80% of your revenue.")
        q_text = st.text_input("Find a product", placeholder="Name or SKU", key="az_prod_search")
        view = prods[prods["name"].str.contains(q_text, case=False, regex=False)] if q_text else prods
        st.dataframe(view[["rank", "name"] + (["category"] if "category" in view else []) +
                          ["net_revenue", "share", "units", "orders", "return_rate", "avg_rating"]].head(500),
                     hide_index=True, width="stretch", height=380,
                     column_config={"rank": st.column_config.NumberColumn("#", format="%d"),
                                    "name": st.column_config.TextColumn("Product", width="medium"),
                                    "category": "Category",
                                    "net_revenue": st.column_config.NumberColumn("Revenue", format="localized"),
                                    "share": st.column_config.NumberColumn("Share", format="percent"),
                                    "units": st.column_config.NumberColumn("Items sold", format="localized"),
                                    "orders": st.column_config.NumberColumn("Orders", format="localized"),
                                    "return_rate": st.column_config.NumberColumn("Returned", format="percent"),
                                    "avg_rating": st.column_config.NumberColumn("Rating", format="%.2f")})


def _campaign_csv(segment: str, rfm: pd.DataFrame, contacts: dict, kind: str) -> bytes:
    """Built only when the seller presses download: the one place real contacts leave the app."""
    out = rfm[rfm["segment"] == segment].copy()
    if contacts:
        out.insert(1, kind, out["customer_id"].map(contacts))
    return out.to_csv(index=False).encode("utf-8")


def tab_customers():
    if not (need("customer", "a customer ID, phone or e-mail column") and r.repeat):
        return
    rep = r.repeat
    kpis([Kpi("Customers", f"{int(rep['customers']):,}"),
          Kpi("Bought more than once", f"{int(rep['repeat_customers']):,}"),
          Kpi("Share who bought again", pct(rep["repeat_rate"]),
              help="Customers with two or more orders that went through."),
          Kpi("Days until 2nd order", "–" if pd.isna(rep["median_days_to_second"]) else
              f"{rep['median_days_to_second']:.0f}", higher_is_better=False,
              help="Typical gap between a customer's first and second order (the median)."),
          Kpi("Revenue per customer", m(rep["revenue_per_customer"])),
          Kpi("Top 10% of customers bring", pct(rep["top10_share"], 0), higher_is_better=None,
              help="Their share of your revenue.")])
    seg = r.segments
    st.subheader("Customer groups")
    st.caption("Every customer is put in a group by how recently they bought, how often and how much they spent "
               "(marketers call this RFM). Each group has a suggested next step.")
    left, right = st.columns([1, 1.35], gap="large")
    with left:
        plot = seg.iloc[::-1]
        fig = go.Figure()
        fig.add_bar(y=plot["segment"], x=plot["customer_share"], name="Share of customers", orientation="h",
                    marker_color=P.primary, hovertemplate="<b>%{y}</b><br>%{x:.1%} of customers<extra></extra>")
        fig.add_bar(y=plot["segment"], x=plot["revenue_share"], name="Share of revenue", orientation="h",
                    marker_color=P.orange, hovertemplate="<b>%{y}</b><br>%{x:.1%} of revenue<extra></extra>")
        fig.update_layout(title="How big each group is, and what it brings in", barmode="group", bargroupgap=0.08,
                          xaxis=dict(tickformat=".0%", showgrid=True, gridcolor=P.grid), yaxis=dict(ticksuffix="  "))
        chart(fig, 420)
    with right:
        st.dataframe(seg[["segment", "customers", "customer_share", "revenue", "revenue_share", "avg_recency_days",
                          "action"]], hide_index=True, width="stretch",
                     column_config={"segment": st.column_config.TextColumn("Group", width="medium"),
                                    "customers": st.column_config.NumberColumn("Customers", format="localized"),
                                    "customer_share": st.column_config.NumberColumn("% of customers",
                                                                                    format="percent"),
                                    "revenue": st.column_config.NumberColumn("Revenue", format="localized"),
                                    "revenue_share": st.column_config.NumberColumn("% of revenue", format="percent"),
                                    "avg_recency_days": st.column_config.NumberColumn("Days since last order",
                                                                                      format="%.0f"),
                                    "action": st.column_config.TextColumn("What to do", width="large")})
    with panel():
        kind = contact_kind(prep.contacts)
        panel_head("Download a customer list for a campaign",
                   f"For WhatsApp, SMS, e-mail or an ads audience. The list includes each customer's real {kind}, so "
                   "you can reach them; it is made only when you press download and is not kept.")
        e1, e2 = st.columns([2, 1], vertical_alignment="bottom")
        pick = e1.selectbox("Customer group", list(seg["segment"]), key="az_seg_pick")
        n_pick = int((r.rfm["segment"] == pick).sum())
        e2.download_button(f"Download {n_pick:,} customers (CSV)",
                           functools.partial(_campaign_csv, pick, r.rfm, prep.contacts, kind),
                           file_name=f"customers_{pick.split()[0].lower()}.csv", mime="text/csv", width="stretch",
                           key="az_seg_dl", on_click="ignore", icon=":material/download:")

    if r.cohorts is not None:
        st.subheader("Do new customers come back?")
        coh = r.cohorts[r.cohorts["months_since_first"].between(1, 12)]
        cohorts = sorted(coh["cohort"].unique())[-18:]
        grid = coh[coh["cohort"].isin(cohorts)].pivot(index="cohort", columns="months_since_first", values="retention")
        fig = go.Figure(go.Heatmap(z=grid.values, x=[f"+{c} mo" for c in grid.columns],
                                   y=[f"{pd.Timestamp(c):%b %Y}" for c in grid.index],
                                   colorscale=P.sequential_scale, xgap=1, ygap=1,
                                   colorbar=dict(tickformat=".0%", thickness=10, title=""),
                                   hovertemplate="First bought in %{y}<br>%{x} later: %{z:.1%} ordered again"
                                                 "<extra></extra>"))
        fig.update_layout(title="Of the customers who first bought in each month, the share who ordered again",
                          yaxis=dict(autorange="reversed"))
        chart(fig, max(320, 22 * len(grid) + 120),
              note="Read across a row: each column is one more month after their first order. Darker = more came "
                   "back. Blank cells are months that haven't happened yet.")

    if r.late_first_order is not None:
        lf = r.late_first_order
        fig = go.Figure(go.Bar(x=["First order on time", "First order late"],
                               y=[lf.loc[~lf["first_order_late"], "repeat_rate"].iloc[0],
                                  lf.loc[lf["first_order_late"], "repeat_rate"].iloc[0]],
                               marker_color=[P.primary, P.orange],
                               hovertemplate="%{x}: %{y:.1%} came back<extra></extra>"))
        fig.update_layout(title="Customers who came back, by how their first delivery went",
                          yaxis=dict(tickformat=".0%"))
        c1, _ = st.columns([1, 1])
        with c1:
            chart(fig, 300)


def tab_locations():
    if need("state", "a state or PIN code column"):
        if r.regions is not None:
            reg = r.regions
            fig = go.Figure(go.Bar(x=reg["name"], y=reg["revenue_share"], marker_color=P.primary,
                                   customdata=[[m(v), o] for v, o in zip(reg["net_revenue"], reg["orders"])],
                                   hovertemplate="<b>%{x}</b><br>%{y:.1%} of revenue · %{customdata[0]}<br>"
                                                 "%{customdata[1]:,} orders<extra></extra>"))
            fig.update_layout(title="Share of revenue by part of the country", yaxis=dict(tickformat=".0%"))
            c1, c2 = st.columns([1, 1.3], gap="large")
            with c1:
                chart(fig, 330)
            with c2:
                st.dataframe(reg[["name", "revenue_share", "orders", "aov", "failed_rate", "cod_share", "late_rate",
                                  "median_delivery_days", "avg_rating"]], hide_index=True, width="stretch",
                             column_config={
                                 "name": "Zone", "revenue_share": st.column_config.NumberColumn("Revenue",
                                                                                                format="percent"),
                                 "orders": st.column_config.NumberColumn("Orders", format="localized"),
                                 "aov": st.column_config.NumberColumn("Avg order", format="%.0f"),
                                 "failed_rate": st.column_config.NumberColumn("Failed", format="percent"),
                                 "cod_share": st.column_config.NumberColumn("COD", format="percent"),
                                 "late_rate": st.column_config.NumberColumn("Late", format="percent"),
                                 "median_delivery_days": st.column_config.NumberColumn("Days to deliver",
                                                                                       format="%.0f"),
                                 "avg_rating": st.column_config.NumberColumn("Rating", format="%.2f")})
                st.caption("Zones follow India's Zonal Councils, with the North-East as its own zone.")
        stt = r.states
        top = stt.head(15).iloc[::-1]
        div, unit = money_axis(top["net_revenue"])
        fig = go.Figure(go.Bar(y=top["name"], x=top["net_revenue"] / div, orientation="h", marker_color=P.primary,
                               customdata=[[m(v), s] for v, s in zip(top["net_revenue"], top["revenue_share"])],
                               hovertemplate="<b>%{y}</b><br>%{customdata[0]} (%{customdata[1]:.1%})<extra></extra>"))
        fig.update_layout(title=f"Top {len(top)} {'states' if has.get('india') else 'regions'} by revenue",
                          xaxis=dict(title=unit, showgrid=True, gridcolor=P.grid), yaxis=dict(ticksuffix="  "))
        c1, c2 = st.columns([1, 1.3], gap="large")
        with c1:
            chart(fig, max(300, 26 * len(top) + 90))
        with c2:
            st.dataframe(stt[["name"] + (["region"] if "region" in stt else []) +
                             ["net_revenue", "revenue_share", "orders", "aov", "failed_rate", "cod_share", "late_rate",
                              "median_delivery_days"]], hide_index=True, width="stretch", height=420,
                         column_config={"name": "State", "region": "Zone",
                                        "net_revenue": st.column_config.NumberColumn("Revenue", format="localized"),
                                        "revenue_share": st.column_config.NumberColumn("Share", format="percent"),
                                        "orders": st.column_config.NumberColumn("Orders", format="localized"),
                                        "aov": st.column_config.NumberColumn("Avg order", format="%.0f"),
                                        "failed_rate": st.column_config.NumberColumn("Failed", format="percent"),
                                        "cod_share": st.column_config.NumberColumn("COD", format="percent"),
                                        "late_rate": st.column_config.NumberColumn("Late", format="percent"),
                                        "median_delivery_days": st.column_config.NumberColumn("Days to deliver",
                                                                                              format="%.0f")})
    if has.get("tier") and r.tiers is not None:
        st.subheader("Big cities vs smaller towns")
        st.caption("Tier 1 = the eight metro areas (with Gurugram, Noida, Thane…). Tier 2 = about 110 large cities. "
                   "Tier 3 = everywhere else.")
        tt = r.tier_trend
        fig = go.Figure()
        fig.add_bar(x=tt["name"], y=tt["first_half_share"], name="First half of the period", marker_color=P.primary,
                    hovertemplate="%{x}: %{y:.1%}<extra></extra>")
        fig.add_bar(x=tt["name"], y=tt["second_half_share"], name="Second half", marker_color=P.orange,
                    hovertemplate="%{x}: %{y:.1%}<extra></extra>")
        fig.update_layout(title="Share of revenue by city tier", barmode="group", yaxis=dict(tickformat=".0%"))
        c1, c2 = st.columns([1, 1.3], gap="large")
        with c1:
            chart(fig, 330)
        with c2:
            st.dataframe(r.tiers[["name", "revenue_share", "orders", "aov", "cod_share", "failed_rate", "late_rate",
                                  "median_delivery_days"]], hide_index=True, width="stretch",
                         column_config={"name": "Tier",
                                        "revenue_share": st.column_config.NumberColumn("Revenue", format="percent"),
                                        "orders": st.column_config.NumberColumn("Orders", format="localized"),
                                        "aov": st.column_config.NumberColumn("Avg order", format="%.0f"),
                                        "cod_share": st.column_config.NumberColumn("COD", format="percent"),
                                        "failed_rate": st.column_config.NumberColumn("Failed", format="percent"),
                                        "late_rate": st.column_config.NumberColumn("Late", format="percent"),
                                        "median_delivery_days": st.column_config.NumberColumn("Days to deliver",
                                                                                              format="%.0f")})
            if r.cities is not None:
                data_view(r.cities[["name", "net_revenue", "orders", "aov", "failed_rate", "cod_share"]],
                          label="Top 30 cities", file_name="top_cities.csv")
    elif has.get("city") and r.cities is not None:
        data_view(r.cities, label="Top 30 cities", file_name="top_cities.csv")


def tab_payments():
    if has.get("payment") and r.payments is not None:
        pay = r.payments
        cvp = r.cod_vs_prepaid.set_index("name") if r.cod_vs_prepaid is not None else None
        if cvp is not None and {"COD", "Prepaid"} <= set(cvp.index) and has.get("status"):
            kpis([Kpi("Orders paid by COD", pct(cvp.loc["COD", "order_share"]), higher_is_better=None),
                  Kpi("COD orders that failed", pct(cvp.loc["COD", "failed_rate"]), higher_is_better=False,
                      help="Cancelled, returned or refused at the door (RTO), or lost."),
                  Kpi("Prepaid orders that failed", pct(cvp.loc["Prepaid", "failed_rate"]), higher_is_better=False),
                  Kpi("COD returned or refused", pct(cvp.loc["COD", "return_rate"]), higher_is_better=False),
                  Kpi("Prepaid returned", pct(cvp.loc["Prepaid", "return_rate"]), higher_is_better=False)])
        plot = pay.iloc[::-1]
        colors = [P.orange if n == "COD" else P.primary for n in plot["name"]]
        fig = go.Figure(go.Bar(y=plot["name"], x=plot["order_share"], orientation="h", marker_color=colors,
                               customdata=[[int(o), m(a)] for o, a in zip(plot["orders"], plot["aov"])],
                               hovertemplate="<b>%{y}</b><br>%{x:.1%} of orders (%{customdata[0]:,})<br>"
                                             "Avg order %{customdata[1]}<extra></extra>"))
        fig.update_layout(title="How customers pay", xaxis=dict(tickformat=".0%", showgrid=True, gridcolor=P.grid),
                          yaxis=dict(ticksuffix="  "))
        c1, c2 = st.columns(2, gap="large")
        with c1:
            chart(fig, max(280, 30 * len(plot) + 90), data=pay, file_name="payments.csv")
        with c2:
            if has.get("status"):
                fig = go.Figure(go.Bar(y=plot["name"], x=plot["failed_rate"], orientation="h", marker_color=colors,
                                       hovertemplate="<b>%{y}</b><br>%{x:.1%} failed<extra></extra>"))
                fig.update_layout(title="Orders that failed, by payment method",
                                  xaxis=dict(tickformat=".0%", showgrid=True, gridcolor=P.grid),
                                  yaxis=dict(ticksuffix="  "))
                chart(fig, max(280, 30 * len(plot) + 90))
        st.caption("Cash on delivery (COD) in orange, prepaid in blue. Failed = cancelled, returned, refused at the "
                   "door (RTO: return to origin) or lost.")
    else:
        need("payment", "a payment method column")
    if need("status", "an order status column") and r.outcomes is not None:
        out = r.outcomes
        st.subheader("What happened to the orders")
        c1, c2 = st.columns([1, 1.2], gap="large")
        with c1:
            fig = go.Figure(go.Bar(x=out["outcome"], y=out["share"], marker_color=P.primary,
                                   customdata=out["orders"],
                                   hovertemplate="%{x}: %{y:.1%} (%{customdata:,})<extra></extra>"))
            fig.update_layout(title="Orders by what happened to them", yaxis=dict(tickformat=".0%"))
            chart(fig, 320)
        with c2:
            if r.states is not None:
                worst = r.states[r.states["orders"] >= max(30, 0.005 * kp["orders"])].nlargest(10, "failed_rate").iloc[::-1]
                fig = go.Figure(go.Bar(y=worst["name"], x=worst["failed_rate"], orientation="h",
                                       marker_color=P.primary, customdata=worst["orders"],
                                       hovertemplate="<b>%{y}</b><br>%{x:.1%} failed of %{customdata:,} orders"
                                                     "<extra></extra>"))
                fig.add_vline(x=kp["failed_rate"], line_dash="dot", line_color=P.ink_2,
                              annotation_text=f"All states {pct(kp['failed_rate'])}", annotation_position="top right")
                fig.update_layout(title="States where most orders fail", xaxis=dict(tickformat=".0%"),
                                  yaxis=dict(ticksuffix="  "))
                chart(fig, 330)


def tab_delivery():
    if not need("delivery", "a delivered date column (and a promised date to measure lateness)"):
        return
    ds = r.delivery_summary or {}
    tiles = [Kpi("Typical delivery time", f"{ds.get('median_days', float('nan')):.0f} days", higher_is_better=False,
                 help="The median: half of the orders arrived faster than this.")]
    if has.get("promise"):
        tiles.append(Kpi("Delivered late", pct(ds.get("late_rate")), higher_is_better=False,
                         help="Arrived after the date promised to the customer."))
    if has.get("rating") and has.get("promise"):
        tiles += [Kpi("Rating when on time", stars(ds.get("rating_on_time"))),
                  Kpi("Rating when late", stars(ds.get("rating_late"))),
                  Kpi("Bad ratings after a late delivery", pct(ds.get("late_share_of_bad_ratings"), 0),
                      higher_is_better=False, help="Share of 1–2 star ratings that followed a late delivery.")]
    kpis(tiles)
    if r.delivery is not None and has.get("rating"):
        dl = r.delivery
        fig = go.Figure()
        for late, nm, color in ((False, "On time or early", P.primary), (True, "Late", P.orange)):
            part = dl[dl["late"] == late]
            fig.add_bar(x=part["bucket"], y=part["avg_rating"], name=nm, marker_color=color,
                        customdata=part["orders"],
                        hovertemplate="%{x}: %{y:.2f}★ (%{customdata:,} orders)<extra></extra>")
        fig.update_layout(title="Average rating, by how early or late the order arrived",
                          yaxis=dict(range=[1, 5], title="Avg rating (1–5)"))
        chart(fig, 360)
    table = r.regions if r.regions is not None else r.states
    if table is not None and has.get("promise"):
        t = table[table["orders"] >= 30].sort_values("late_rate").copy()
        fig = go.Figure(go.Bar(y=t["name"], x=t["late_rate"], orientation="h", marker_color=P.primary,
                               customdata=t["median_delivery_days"],
                               hovertemplate="<b>%{y}</b><br>%{x:.1%} late · typically %{customdata:.0f} days"
                                             "<extra></extra>"))
        fig.update_layout(title=f"Late deliveries by {'zone' if r.regions is not None else 'state'}",
                          xaxis=dict(tickformat=".0%", showgrid=True, gridcolor=P.grid), yaxis=dict(ticksuffix="  "))
        c1, c2 = st.columns(2, gap="large")
        with c1:
            chart(fig, max(280, 26 * len(t) + 90))
        with c2:
            mon = r.full_months
            fig = go.Figure(go.Scatter(x=mon["month"], y=mon["late_rate"], mode="lines+markers",
                                       line=dict(color=P.primary, width=2),
                                       marker=dict(size=8, line=dict(color=P.surface, width=2)),
                                       hovertemplate="%{x|%b %Y}: %{y:.1%} late<extra></extra>"))
            fig.update_layout(title="Late deliveries by month", yaxis=dict(tickformat=".0%", rangemode="tozero"))
            chart(fig, max(280, 26 * len(t) + 90))


def _todo_md(items_, start_, end_) -> bytes:
    out = [f"# To-do list ({start_:%d %b %Y} – {end_:%d %b %Y})", ""]
    for i in items_:
        out += [f"## [{i.priority}] {i.title}", "", i.finding, "", f"**What to do:** {i.action}", ""]
        if i.impact_note:
            out += [f"_{i.impact_note}_", ""]
    return "\n".join(out).encode("utf-8")


def _snapshot() -> bytes:
    by_month = profit(prep, prep.lines, costs).by_month if costs_set else None
    return to_snapshot(monthly_summary(prep.lines, by_month), cur)


def tab_download():
    with panel():
        panel_head("Take your results with you", "Customers appear as codes (C00042…) in every file here. Only the "
                                                 "campaign lists in the Customers tab include real contact details.")
        d1, d2 = st.columns(2, gap="medium")
        d1.download_button("Excel report", functools.partial(excel_report, r, items, prep, name,
                                                             pr if costs_set else None),
                           file_name="store_report.xlsx", on_click="ignore",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           icon=":material/table_view:", width="stretch", type="primary", key="az_dl_xlsx")
        d1.caption("Every table, the to-do list, what we fixed in your file and how each number is worked out"
                   + (", plus your profit." if costs_set else ". Enter your costs in the Profit tab to add profit."))
        d2.download_button("To-do list (text)", functools.partial(_todo_md, items, r.start, r.end),
                           file_name="todo_list.md", mime="text/markdown", icon=":material/checklist:",
                           width="stretch", key="az_dl_md", on_click="ignore")
        d2.caption("The recommendations as a plain text file, easy to share with your team.")
        d3, d4 = st.columns(2, gap="medium")
        d3.download_button("Cleaned orders (CSV)", functools.partial(lambda o: o.to_csv(index=False).encode("utf-8"),
                                                                     r.orders),
                           file_name="cleaned_orders.csv", mime="text/csv", icon=":material/download:",
                           width="stretch", key="az_dl_orders", on_click="ignore")
        d3.caption("One row per order, tidied up: statuses, payments and states in standard names.")
        d4.download_button("Summary for next time (CSV)", _snapshot, file_name=f"store_summary_{prep.end:%Y_%m}.csv",
                           mime="text/csv", icon=":material/history:", width="stretch", key="az_dl_snapshot",
                           on_click="ignore")
        d4.caption("Monthly totals only, with no customer details. Add it in **Compare months** next time to "
                   "compare across a longer history.")
    if not public:
        with panel():
            panel_head("Done?", "Remove your file and every result made from it from this session now. (They are "
                                "also removed when you close this tab.)")
            st.button("Remove my data now", on_click=forget_my_data, icon=":material/delete:", key="az_forget_end")


TABS = [("To-do list", tab_todo), ("Summary", tab_summary), ("Profit", tab_profit), ("Compare months", tab_compare),
        ("Products", tab_products), ("Customers", tab_customers), ("Locations", tab_locations),
        ("Payments & returns", tab_payments), ("Delivery", tab_delivery), ("Download", tab_download)]
for tab, (_, fn) in zip(st.tabs([t for t, _ in TABS], key="az_tab", on_change="rerun"), TABS):
    if tab.open is not False:
        with tab:
            safe(fn)
