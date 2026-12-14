"""Delivery & reviews: how delivery speed and broken promises drive review scores."""
import plotly.graph_objects as go
import streamlit as st

from lib import queries as q
from lib.theme import num, palette, pct
from lib.ui import Kpi, chart, empty_state, kpis, panel_head, sheet

f = st.session_state["filters"]
P = palette()
s = q.delivery_summary(f)
if not s.delivered_orders:
    empty_state()

ON_TIME, LATE = P.primary, P.orange  # identity colours, used the same way in every chart below

kpis([
    Kpi("Delivered orders", num(s.delivered_orders)),
    Kpi("Median delivery time", f"{s.median_delivery_days:.1f} days", help="From purchase to the customer's door."),
    Kpi("Avg promised time", f"{s.avg_promised_days:.1f} days",
        help="Days between purchase and the delivery date shown at checkout."),
    Kpi("Late deliveries", pct(s.late_rate)),
    Kpi("Review when late", f"{s.review_late:.2f} ★", f"{s.review_late - s.review_on_time:+.2f} ★ vs on time",
        help="Average review of late orders, compared with orders delivered on time or early."),
])

# ------------------------------------------------------------ the key chart
b = q.delivery_buckets(f)
b["is_late"] = b["bucket"].astype(str).str.contains("late")
fig = go.Figure()
for late, name, color in ((False, "On time or early", ON_TIME), (True, "Late", LATE)):
    part = b[b["is_late"] == late]
    fig.add_bar(
        x=part["bucket"].astype(str), y=part["avg_review"], name=name, marker_color=color,
        customdata=part[["orders", "share", "bad_review_rate"]],
        hovertemplate="<b>%{x}</b><br>Avg review %{y:.2f} ★<br>%{customdata[0]:,} orders "
                      "(%{customdata[1]:.1%})<br>1–2 star reviews: %{customdata[2]:.0%}<extra></extra>",
    )
fig.update_layout(
    title="Average review score by delivery time vs the promised date",
    yaxis=dict(range=[1, 5], dtick=1, title="Avg review (1–5 ★)"),
    xaxis=dict(categoryorder="array", categoryarray=[str(x) for x in q.DELAY_ORDER]),
)
chart(fig, 380,
      note=f"Orders arrive {s.avg_days_early:.0f} days before the promised date on average, and reviews stay above "
           "4 ★ while the promise is kept. The moment a delivery is late, scores collapse: past 4 days late most "
           "reviews are 1–2 stars. **Keeping the promise matters more than raw speed.**",
      data=b.drop(columns="is_late"), file_name="delivery_buckets.csv",
      column_config={"share": st.column_config.NumberColumn("Share of orders", format="percent"),
                     "bad_review_rate": st.column_config.NumberColumn("1–2 star share", format="percent"),
                     "avg_review": st.column_config.NumberColumn("Avg review", format="%.2f")})

# ------------------------------------------------------------ review mix + routes
left, right = st.columns(2, gap="medium")
with left:
    mix = q.review_mix(f)
    fig = go.Figure()
    for name, color in (("On time or early", ON_TIME), ("Late", LATE)):
        part = mix[mix["delivery"] == name]
        fig.add_bar(x=part["review_score"].astype(str) + " ★", y=part["share"], name=name, marker_color=color,
                    customdata=part[["orders"]],
                    hovertemplate=name + "<br>%{x}: %{y:.1%} of reviews (%{customdata[0]:,})<extra></extra>")
    fig.update_layout(title="How late and on-time orders are rated", barmode="group", bargroupgap=0.08,
                      yaxis=dict(tickformat=".0%"))
    chart(fig, 340)
with right, sheet():
    routes = q.routes(f)
    panel_head("Distance matters",
               "Orders where every item ships from a seller in the customer's own state, vs everything else.")
    st.dataframe(
        routes, hide_index=True, width="stretch",
        column_config={
            "route": st.column_config.TextColumn("Route"),
            "orders": st.column_config.NumberColumn("Delivered orders", format="%d"),
            "avg_delivery_days": st.column_config.NumberColumn("Avg days", format="%.1f"),
            "late_rate": st.column_config.NumberColumn("Late", format="percent"),
            "avg_review": st.column_config.NumberColumn("Avg review", format="%.2f ★"),
            "freight_share": st.column_config.NumberColumn("Freight % of order", format="percent"),
        },
    )
    if len(routes) == 2:
        same, other = routes.iloc[0], routes.iloc[1]
        panel_head(None,
                   f"Same-state orders arrive in **{same.avg_delivery_days:.1f} days** vs "
                   f"**{other.avg_delivery_days:.1f}**, and are late **{pct(same.late_rate)}** of the time vs "
                   f"**{pct(other.late_rate)}**. Recruiting sellers outside São Paulo (or regional warehouses) would "
                   "cut delivery times for the North and Northeast.")

# ------------------------------------------------------------ geography + trend
st.subheader("Where and when deliveries go wrong")
left, right = st.columns(2, gap="medium")
with left:
    st_df = q.states(f).sort_values("late_rate")
    fig = go.Figure(go.Bar(
        x=st_df["late_rate"], y=st_df["state"], orientation="h", marker_color=P.primary,
        customdata=st_df[["state_name", "orders", "avg_delivery_days", "avg_review"]],
        hovertemplate="<b>%{customdata[0]}</b><br>Late: %{x:.1%}<br>%{customdata[1]:,} orders · "
                      "avg %{customdata[2]:.1f} days · %{customdata[3]:.2f} ★<extra></extra>",
    ))
    fig.update_layout(title="Late delivery rate by customer state",
                      xaxis=dict(tickformat=".0%", showgrid=True, gridcolor=P.grid),
                      yaxis=dict(showgrid=False, dtick=1, tickfont=dict(size=11)))
    chart(fig, 640)
with right:
    m = q.monthly(f)
    fig = go.Figure(go.Scatter(
        x=m["month"], y=m["late_rate"], mode="lines+markers", line=dict(color=LATE, width=2),
        marker=dict(size=8, color=LATE, line=dict(color=P.surface, width=2)),
        hovertemplate="%{x|%b %Y}<br>Late: %{y:.1%}<extra></extra>",
    ))
    fig.update_layout(title="Late delivery rate by month", yaxis=dict(tickformat=".0%", rangemode="tozero"),
                      xaxis=dict(tickformat="%b %Y"))
    chart(fig, 236)
    fig = go.Figure(go.Scatter(
        x=m["month"], y=m["avg_review"], mode="lines+markers", line=dict(color=P.primary, width=2),
        marker=dict(size=8, color=P.primary, line=dict(color=P.surface, width=2)),
        hovertemplate="%{x|%b %Y}<br>Avg review %{y:.2f} ★<extra></extra>",
    ))
    fig.update_layout(title="Average review score by month", yaxis=dict(tickformat=".1f"),
                      xaxis=dict(tickformat="%b %Y"))
    chart(fig, 236, note="Read it with the chart above: the late-delivery spikes (Nov 2017 Black Friday, "
                         "Feb–Mar 2018) line up with the dips in review score.")
