"""Executive overview: headline KPIs, growth, top categories, where customers are."""
from datetime import date

import plotly.graph_objects as go
import streamlit as st

from lib import queries as q
from lib.theme import brl, num, pct, stars, palette
from lib.ui import Kpi, chart, data_view, delta_pct, delta_points, empty_state, kpis

f = st.session_state["filters"]
P = palette()
k = q.kpis(f)
if not k.orders:
    empty_state()

# Compare with the previous period only when that period is fully inside the
# complete data (from Jan 2017); otherwise the % change would be meaningless.
prev_f = f.previous_period()
prev = q.kpis(prev_f) if prev_f.start >= date(2017, 1, 1) else None


def d_pct(field):
    return delta_pct(k[field], prev[field]) if prev is not None else None


kpis([
    Kpi("Revenue", brl(k.gmv), d_pct("gmv"),
        help="Gross merchandise value (GMV): item prices + freight paid by customers, canceled orders excluded."),
    Kpi("Orders", num(k.orders), d_pct("orders")),
    Kpi("Customers", num(k.customers), d_pct("customers"),
        help="Unique people (customer_unique_id), not Olist's per-order customer_id."),
    Kpi("Avg order value", f"R$ {k.aov:,.2f}", d_pct("aov")),
    Kpi("Avg review", stars(k.avg_review),
        delta_points(k.avg_review, prev.avg_review, unit="★", scale=1, decimals=2) if prev is not None else None),
    Kpi("Late deliveries", pct(k.late_rate),
        delta_points(k.late_rate, prev.late_rate) if prev is not None else None, higher_is_better=False,
        help="Share of delivered orders that arrived after the date promised at checkout."),
])
if prev is None:
    st.caption("Change vs previous period appears when the selected range is 10 months or shorter, "
               "so the comparison period has complete data.")

# ----------------------------------------------------------- trend + insights
left, right = st.columns([2, 1], gap="large")
monthly = q.monthly(f)
with left:
    metric = st.segmented_control(
        "Monthly trend", ["Revenue", "Orders", "Avg order value", "Customers"],
        default="Revenue", key="overview_metric",
    ) or "Revenue"
    column, fmt = {
        "Revenue": ("gmv", "R$ %{y:,.0f}"), "Orders": ("orders", "%{y:,.0f} orders"),
        "Avg order value": ("aov", "R$ %{y:,.2f}"), "Customers": ("customers", "%{y:,.0f} customers"),
    }[metric]
    peak = monthly.loc[monthly[column].idxmax()]
    fig = go.Figure(go.Scatter(
        x=monthly["month"], y=monthly[column], mode="lines+markers",
        line=dict(color=P.blue, width=2), marker=dict(size=8, color=P.blue, line=dict(color=P.surface, width=2)),
        hovertemplate="%{x|%b %Y}<br>" + fmt + "<extra></extra>",
    ))
    fig.add_annotation(x=peak["month"], y=peak[column], text=f"Peak: {peak['month']:%b %Y}",
                       showarrow=True, arrowhead=0, arrowcolor=P.ink_2, ax=0, ay=-28, font=dict(color=P.ink_2))
    fig.update_layout(title=f"{metric} by month", hovermode="x unified", yaxis=dict(rangemode="tozero"))
    chart(fig, height=340)
    data_view(monthly[["month", "orders", "gmv", "customers", "aov", "gmv_mom_growth"]], file_name="monthly.csv",
              column_config={"month": st.column_config.DateColumn("Month", format="MMM YYYY"),
                             "gmv": st.column_config.NumberColumn("Revenue (R$)", format="%.0f"),
                             "aov": st.column_config.NumberColumn("Avg order value (R$)", format="%.2f"),
                             "gmv_mom_growth": st.column_config.NumberColumn("Revenue growth vs prior month", format="percent")})

with right:
    st.markdown("##### What the data says")
    d = q.delivery_summary(f)
    r = q.repeat_stats(f)
    states = q.states(f)
    cats = q.categories(f)
    insights = []
    if d.delivered_orders and d.review_late == d.review_late:  # not NaN
        insights.append(
            f"**Late orders get punished.** {pct(d.late_rate)} of deliveries were late; those averaged "
            f"**{d.review_late:.2f}★** against **{d.review_on_time:.2f}★** for on-time orders."
        )
    insights.append(
        f"**Almost nobody comes back.** Only **{pct(r.repeat_rate)}** of {num(r.customers)} customers "
        "ordered more than once. Growth depends on winning new customers."
    )
    if len(states) and not f.states:
        top = states.iloc[0]
        se = states.loc[states.region == "Southeast", "gmv"].sum() / states.gmv.sum()
        insights.append(
            f"**Revenue is concentrated in the Southeast.** {top.state_name} alone brings in "
            f"**{pct(top.gmv / states.gmv.sum())}** of revenue; the Southeast region **{pct(se)}**."
        )
    if len(cats) > 10 and not f.categories:
        insights.append(
            f"**A few categories carry the catalogue.** The top 10 of {len(cats)} categories make "
            f"**{pct(cats.iloc[9].cumulative_share)}** of revenue, led by {cats.iloc[0].category}."
        )
    if len(monthly) > 2:
        best = monthly.loc[monthly.gmv.idxmax()]
        insights.append(f"**Best month: {best.month:%B %Y}** with {brl(best.gmv)} in revenue"
                        + (" (Black Friday)." if best.month.month == 11 else "."))
    for text in insights:
        st.markdown(f"- {text}")

# -------------------------------------------------------- categories + map
left, right = st.columns(2, gap="large")
with left:
    top = cats.head(10).iloc[::-1]
    fig = go.Figure(go.Bar(
        x=top["gmv"], y=top["category"], orientation="h", marker_color=P.blue,
        customdata=top[["orders", "gmv_share"]],
        hovertemplate="<b>%{y}</b><br>R$ %{x:,.0f}<br>%{customdata[0]:,} orders · "
                      "%{customdata[1]:.1%} of revenue<extra></extra>",
    ))
    fig.update_layout(title="Top 10 categories by revenue", xaxis=dict(showgrid=True, gridcolor=P.grid, tickprefix="R$ "),
                      yaxis=dict(showgrid=False))
    chart(fig, height=400)
    data_view(cats[["category", "orders", "items", "gmv", "gmv_share", "avg_review", "late_rate"]],
              file_name="categories.csv",
              column_config={"gmv": st.column_config.NumberColumn("Revenue (R$)", format="%.0f"),
                             "gmv_share": st.column_config.NumberColumn("Share", format="percent"),
                             "avg_review": st.column_config.NumberColumn("Avg review", format="%.2f"),
                             "late_rate": st.column_config.NumberColumn("Late rate", format="percent")})

with right:
    max_gmv = states.gmv.max() if len(states) else 1
    fig = go.Figure(go.Scattergeo(
        lat=states["lat"], lon=states["lng"], text=states["state"], mode="markers+text",
        textposition="top center", textfont=dict(color=P.ink_2, size=11),
        marker=dict(size=states["gmv"], sizemode="area", sizeref=2.0 * max_gmv / (55 ** 2), sizemin=4,
                    color=P.blue, opacity=0.75, line=dict(color=P.surface, width=2)),
        customdata=states[["state_name", "gmv", "orders", "late_rate", "avg_review"]],
        hovertemplate="<b>%{customdata[0]}</b><br>R$ %{customdata[1]:,.0f} · %{customdata[2]:,} orders"
                      "<br>Late: %{customdata[3]:.1%} · Review: %{customdata[4]:.2f}★<extra></extra>",
    ))
    fig.update_geos(fitbounds="locations", projection_type="mercator")
    fig.update_layout(title="Revenue by customer state (bubble size = revenue)", margin=dict(l=0, r=0, t=48, b=0))
    chart(fig, height=400)
    data_view(states[["state", "state_name", "region", "orders", "gmv", "customers", "late_rate", "avg_review"]],
              file_name="states.csv",
              column_config={"gmv": st.column_config.NumberColumn("Revenue (R$)", format="%.0f"),
                             "late_rate": st.column_config.NumberColumn("Late rate", format="percent"),
                             "avg_review": st.column_config.NumberColumn("Avg review", format="%.2f")})
