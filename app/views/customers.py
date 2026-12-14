"""Customers: repeat behaviour, RFM segments with actions, cohort retention."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lib import queries as q
from lib.theme import brl, num, palette, pct
from lib.ui import Kpi, chart, empty_state, kpis, lazy_csv, panel_head, sheet

f = st.session_state["filters"]
P = palette()
rfm = q.rfm_customers(f)
if rfm.empty:
    empty_state()
rep = q.repeat_stats(f)

kpis([
    Kpi("Customers", num(rep.customers)),
    Kpi("Repeat customers", num(rep.repeat_customers), help="Customers with 2 or more orders inside the selected period."),
    Kpi("Repeat rate", pct(rep.repeat_rate, 2)),
    Kpi("Days to 2nd order", "–" if pd.isna(rep.median_days_to_second) else f"{rep.median_days_to_second:.0f}",
        help="Median days between a repeat customer's first and second order."),
    Kpi("Avg spend per customer", brl(rfm["monetary"].mean())),
])

# ------------------------------------------------------------ RFM segments
st.subheader("RFM segments")
st.caption(
    "Recency (days since last order) and Monetary value (total spend) are split into five equal groups. "
    "Because about 97% of customers buy only once, Frequency is simply one-time vs repeat. "
    "Recency is measured from the last day of the selected period."
)
total_customers, total_gmv = len(rfm), rfm["monetary"].sum()
seg = (
    rfm.groupby("segment")
    .agg(customers=("customer_unique_id", "size"), gmv=("monetary", "sum"),
         avg_recency_days=("recency_days", "mean"), avg_orders=("frequency", "mean"),
         avg_spend=("monetary", "mean"))
    .reindex(q.SEGMENT_ORDER).dropna(subset=["customers"]).reset_index()
)
seg["customer_share"] = seg["customers"] / total_customers
seg["gmv_share"] = seg["gmv"] / total_gmv
seg["action"] = seg["segment"].map(q.SEGMENT_ACTIONS)

left, right = st.columns([1, 1.35], gap="medium")
with left:
    plot = seg.iloc[::-1]
    fig = go.Figure()
    fig.add_bar(y=plot["segment"], x=plot["customer_share"], name="% of customers", orientation="h",
                marker_color=P.primary, hovertemplate="<b>%{y}</b><br>%{x:.1%} of customers<extra></extra>")
    fig.add_bar(y=plot["segment"], x=plot["gmv_share"], name="% of revenue", orientation="h",
                marker_color=P.orange, hovertemplate="<b>%{y}</b><br>%{x:.1%} of revenue<extra></extra>")
    fig.update_layout(title="Share of customers vs share of revenue", barmode="group", bargroupgap=0.08,
                      xaxis=dict(tickformat=".0%", showgrid=True, gridcolor=P.grid), yaxis=dict(showgrid=False, ticksuffix="  "))
    chart(fig, 420)
with right, sheet():
    panel_head("What each segment is worth, and what to do", "Hover the action column to read it in full.")
    st.dataframe(
        seg[["segment", "customers", "customer_share", "gmv", "gmv_share", "avg_recency_days", "avg_spend", "action"]],
        hide_index=True, width="stretch",
        column_config={
            "segment": st.column_config.TextColumn("Segment", width="medium"),
            "customers": st.column_config.NumberColumn("Customers", format="%d"),
            "customer_share": st.column_config.NumberColumn("% customers", format="percent"),
            "gmv": st.column_config.NumberColumn("Revenue (R$)", format="%.0f"),
            "gmv_share": st.column_config.NumberColumn("% revenue", format="percent"),
            "avg_recency_days": st.column_config.NumberColumn("Avg days since last order", format="%.0f"),
            "avg_spend": st.column_config.NumberColumn("Avg spend (R$)", format="%.2f"),
            "action": st.column_config.TextColumn("Recommended action", width="large"),
        },
    )

with sheet():
    panel_head("Export a segment for a campaign")
    c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
    choice = c1.selectbox("Segment", seg["segment"].tolist(), key="export_segment",
                          index=seg["segment"].tolist().index("At risk (big spenders)")
                          if "At risk (big spenders)" in seg["segment"].tolist() else 0)
    export = rfm[rfm["segment"] == choice].sort_values("monetary", ascending=False)
    c2.download_button(
        f"Download {len(export):,} customers (CSV)", lazy_csv(export),
        file_name=f"rfm_{choice.split(' ')[0].lower()}.csv", mime="text/csv", width="stretch", on_click="ignore",
    )
    st.caption(f"{q.SEGMENT_ACTIONS.get(choice, '')} Customer IDs are Olist's anonymised IDs.")

# ------------------------------------------------------------ returning customers
st.subheader("Do customers come back?")
left, right = st.columns([1, 1.35], gap="medium")
monthly = q.monthly(f)
with left:
    monthly["returning_share"] = monthly["returning_customer_orders"] / monthly["orders"]
    fig = go.Figure(go.Scatter(
        x=monthly["month"], y=monthly["returning_share"], mode="lines+markers",
        line=dict(color=P.primary, width=2), marker=dict(size=8, color=P.primary, line=dict(color=P.surface, width=2)),
        customdata=monthly[["returning_customer_orders", "orders"]],
        hovertemplate="%{x|%b %Y}<br>%{y:.1%} of orders from returning customers"
                      "<br>(%{customdata[0]:,} of %{customdata[1]:,})<extra></extra>",
    ))
    fig.update_layout(title="Share of orders from returning customers",
                      yaxis=dict(tickformat=".1%", rangemode="tozero"), xaxis=dict(tickformat="%b %Y"))
    chart(fig, 380, note=f"Of repeat customers, **{pct(rep.same_day_repeat_share)}** placed their second order on "
                         "the same day as the first, often a split basket rather than a true return visit.")

with right:
    coh = q.cohorts(f)
    coh = coh[(coh["months_since_first"] >= 1) & (coh["months_since_first"] <= 12)]
    if coh.empty:
        st.info("Pick a longer date range to see cohort retention.")
    else:
        sizes = q.cohorts(f).query("months_since_first == 0").set_index("cohort_month")["cohort_customers"]
        matrix = coh.pivot(index="cohort_month", columns="months_since_first", values="retention")
        matrix = matrix.reindex(columns=range(1, 13))
        labels = [f"{m:%b %Y}" for m in matrix.index]
        custom = [[sizes.get(m, 0)] * matrix.shape[1] for m in matrix.index]
        fig = go.Figure(go.Heatmap(
            z=matrix.values, x=[f"+{c}" for c in matrix.columns], y=labels, customdata=custom,
            colorscale=P.sequential_scale, zmin=0, xgap=2, ygap=2,
            colorbar=dict(title=dict(text="Retention"), tickformat=".1%", thickness=10),
            hovertemplate="Cohort %{y} (%{customdata:,} customers)<br>Month %{x}: %{z:.2%} ordered again"
                          "<extra></extra>",
        ))
        fig.update_layout(title="Cohort retention",
                          yaxis=dict(autorange="reversed", showgrid=False),
                          xaxis=dict(title="Months after first order", showgrid=False, ticks=""))
        chart(fig, 420, note="Share of each month's new customers who order again, by months since their first order.",
              data=coh, file_name="cohorts.csv",
              column_config={"cohort_month": st.column_config.DateColumn("Cohort", format="MMM YYYY"),
                             "retention": st.column_config.NumberColumn("Retention", format="percent")})
