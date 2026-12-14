"""Sales & products: growth, category mix (80/20), shopping times, payment habits."""
import plotly.graph_objects as go
import streamlit as st

from lib import queries as q
from lib.theme import brl, palette
from lib.ui import chart, empty_state, panel_head, sheet

f = st.session_state["filters"]
P = palette()
monthly = q.monthly(f)
if monthly.empty:
    empty_state()
cats = q.categories(f)

nov = monthly[monthly["month"].astype(str).str.startswith("2017-11")]
nov_note = None
if len(nov) and nov["gmv_mom_growth"].notna().all():
    nov_note = (f"November 2017 is Black Friday: revenue moved **{nov['gmv_mom_growth'].iloc[0]:+.0%}** in one month "
                "and fell back in December. After that, monthly revenue levelled off through 2018.")

# ------------------------------------------------------------ growth
left, right = st.columns(2, gap="medium")
with left:
    fig = go.Figure(go.Bar(
        x=monthly["month"], y=monthly["gmv"], marker_color=P.primary,
        customdata=monthly[["orders", "aov"]],
        hovertemplate="%{x|%b %Y}<br>R$ %{y:,.0f}<br>%{customdata[0]:,} orders · "
                      "avg R$ %{customdata[1]:,.2f}<extra></extra>",
    ))
    fig.update_layout(title="Revenue per month", yaxis=dict(tickprefix="R$ "),
                      xaxis=dict(tickformat="%b %Y"))
    chart(fig, 330, note="Hover a month for orders and average order value.")

with right:
    growth = monthly.dropna(subset=["gmv_mom_growth"])
    # Diverging: growth in blue above zero, decline in red below zero (position carries the sign too).
    colors = [P.primary if v >= 0 else P.series[7] for v in growth["gmv_mom_growth"]]
    fig = go.Figure(go.Bar(
        x=growth["month"], y=growth["gmv_mom_growth"], marker_color=colors,
        hovertemplate="%{x|%b %Y}<br>%{y:+.1%} vs previous month<extra></extra>",
    ))
    fig.update_layout(title="Revenue change vs previous month", yaxis=dict(tickformat="+.0%", zeroline=True,
                      zerolinecolor=P.axis), xaxis=dict(tickformat="%b %Y"))
    chart(fig, 330, note=nov_note)

# ------------------------------------------------------------ categories
st.subheader("Category mix")
left, right = st.columns([1, 1.25], gap="medium")
with left:
    if len(cats):
        cats = cats.assign(rank=range(1, len(cats) + 1))
        reach_80 = int((cats["cumulative_share"] < 0.8).sum()) + 1
        fig = go.Figure(go.Scatter(
            x=cats["rank"], y=cats["cumulative_share"], mode="lines", line=dict(color=P.primary, width=2),
            customdata=cats[["category"]],
            hovertemplate="Top %{x} categories<br>%{y:.1%} of revenue<br>(#%{x}: %{customdata[0]})<extra></extra>",
        ))
        fig.add_hline(y=0.8, line=dict(color=P.axis, width=1))
        fig.add_annotation(x=reach_80, y=0.8, text=f"{reach_80} of {len(cats)} categories = 80% of revenue",
                           showarrow=True, arrowhead=0, arrowcolor=P.ink_2, ax=80, ay=70,
                           font=dict(color=P.ink_2))
        fig.update_layout(title="Cumulative share of revenue by category rank",
                          yaxis=dict(tickformat=".0%", range=[0, 1.02]),
                          xaxis=dict(title="Categories ranked by revenue"))
        chart(fig, 380, note=f"**{reach_80} of {len(cats)}** categories make 80% of revenue.")
with right, sheet():
    panel_head("All categories", "Sort by any column. Share of revenue is drawn as a bar.")
    st.dataframe(
        cats[["category", "gmv", "gmv_share", "orders", "avg_price", "avg_review", "late_rate"]],
        hide_index=True, width="stretch", height=368,
        column_config={
            "category": st.column_config.TextColumn("Category"),
            "gmv": st.column_config.NumberColumn("Revenue (R$)", format="%.0f"),
            "gmv_share": st.column_config.ProgressColumn("Share of revenue", format="percent",
                                                         min_value=0, max_value=float(cats["gmv_share"].max() or 1)),
            "orders": st.column_config.NumberColumn("Orders", format="%d"),
            "avg_price": st.column_config.NumberColumn("Avg item price (R$)", format="%.2f"),
            "avg_review": st.column_config.NumberColumn("Avg review", format="%.2f ★"),
            "late_rate": st.column_config.NumberColumn("Late deliveries", format="percent"),
        },
    )

# ------------------------------------------------------------ when people shop
st.subheader("When customers shop")
wh = q.weekday_hour(f)
grid = wh.pivot_table(index=["weekday_number", "weekday"], columns="hour", values="orders", fill_value=0)
grid = grid.reindex(columns=range(24), fill_value=0)
fig = go.Figure(go.Heatmap(
    z=grid.values, x=[f"{h:02d}:00" for h in range(24)], y=[w for _, w in grid.index],
    colorscale=P.sequential_scale, xgap=2, ygap=2, colorbar=dict(title=dict(text="Orders"), thickness=10),
    hovertemplate="%{y} %{x}<br>%{z:,} orders<extra></extra>",
))
fig.update_layout(title="Orders by weekday and hour (Brazil time)",
                  yaxis=dict(autorange="reversed", showgrid=False), xaxis=dict(showgrid=False, ticks=""))
busiest = wh.loc[wh["orders"].idxmax()] if len(wh) else None
chart(fig, 330, note=None if busiest is None else
      f"Busiest hour: **{busiest.weekday} {int(busiest.hour):02d}:00**. Shopping peaks on weekday afternoons "
      "(10:00–22:00) and is lighter on Saturdays: a guide for when to send campaigns and staff customer support.")

# ------------------------------------------------------------ payments
st.subheader("How customers pay")
pay = q.payments(f)
left, right = st.columns(2, gap="medium")
with left:
    by_type = pay.groupby("payment_type", as_index=False)[["orders", "gmv"]].sum().sort_values("orders")
    by_type["share"] = by_type["orders"] / by_type["orders"].sum()
    fig = go.Figure(go.Bar(
        x=by_type["share"], y=by_type["payment_type"], orientation="h", marker_color=P.primary,
        customdata=by_type[["orders", "gmv"]],
        hovertemplate="<b>%{y}</b><br>%{x:.1%} of orders<br>%{customdata[0]:,} orders · "
                      "R$ %{customdata[1]:,.0f}<extra></extra>",
    ))
    fig.update_layout(title="Share of orders by main payment method",
                      xaxis=dict(tickformat=".0%", showgrid=True, gridcolor=P.grid), yaxis=dict(showgrid=False,
                                                                                               ticksuffix="  "))
    chart(fig, 300, data=pay, file_name="payments.csv",
          column_config={"gmv": st.column_config.NumberColumn("Revenue (R$)", format="%.0f"),
                         "aov": st.column_config.NumberColumn("Avg order (R$)", format="%.2f")})
with right:
    card = pay[pay["payment_type"] == "Credit card"]
    note = None
    if len(card) >= 2:
        lo, hi = card.iloc[0], card.iloc[-1]
        note = (f"Customers who split a credit-card payment into {hi.installments} instalments spend "
                f"**{brl(hi.aov)}** per order, {hi.aov / lo.aov:.1f}× those who pay in full ({brl(lo.aov)}). "
                "Interest-free instalments are a lever for bigger baskets.")
    fig = go.Figure(go.Bar(
        x=card["installments"], y=card["aov"], marker_color=P.primary, customdata=card[["orders"]],
        hovertemplate="%{x} instalments<br>Avg order R$ %{y:,.2f}<br>%{customdata[0]:,} orders<extra></extra>",
    ))
    fig.update_layout(title="Credit card: average order value by number of instalments",
                      yaxis=dict(tickprefix="R$ "), xaxis=dict(title="Instalments"))
    chart(fig, 300, note=note)
