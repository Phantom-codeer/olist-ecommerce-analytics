"""Sellers: revenue concentration, quality vs volume, and a searchable leaderboard."""
import numpy as np
import plotly.graph_objects as go
import streamlit as st

from lib import notes
from lib import queries as q
from lib.theme import num, palette, pct
from lib.ui import Kpi, chart, empty_state, kpis, lazy_csv, panel_head, sheet

f = st.session_state["filters"]
P = palette()
s = q.sellers(f)
if s.empty:
    empty_state()

REVIEW_FLAG, MIN_FLAG_ORDERS = 3.5, 20
n = len(s)
top10_share = s.head(max(1, round(n * 0.10)))["gmv"].sum() / s["gmv"].sum()
flagged = s[(s["avg_review"] < REVIEW_FLAG) & (s["orders"] >= MIN_FLAG_ORDERS)]

kpis([
    Kpi("Active sellers", num(n)),
    Kpi("Median orders per seller", f"{s['orders'].median():.0f}"),
    Kpi("Top 10% sellers' revenue share", pct(top10_share)),
    Kpi("Sellers needing attention", num(len(flagged)),
        help=f"At least {MIN_FLAG_ORDERS} orders and an average review below {REVIEW_FLAG} ★."),
])

left, right = st.columns(2, gap="medium")
with left:
    curve_x = np.arange(1, n + 1) / n
    curve_y = s["gmv"].cumsum().to_numpy() / s["gmv"].sum()
    # ~3,000 sellers, but 400 points draw the same curve at a fraction of the size
    keep = np.unique(np.linspace(0, n - 1, min(n, 400)).round().astype(int))
    fig = go.Figure()
    fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=P.axis, width=1), name="Equal split",
                    hoverinfo="skip")
    fig.add_scatter(x=curve_x[keep], y=curve_y[keep], mode="lines", line=dict(color=P.primary, width=2), name="Actual",
                    hovertemplate="Top %{x:.0%} of sellers<br>%{y:.1%} of revenue<extra></extra>")
    for share in (0.1, 0.2):
        idx = max(0, int(round(n * share)) - 1)
        fig.add_annotation(x=curve_x[idx], y=curve_y[idx], text=f"Top {share:.0%} → {curve_y[idx]:.0%}",
                           showarrow=True, arrowhead=0, arrowcolor=P.ink_2, ax=50, ay=25,
                           font=dict(color=P.ink_2))
    fig.update_layout(title="Revenue concentration",
                      xaxis=dict(tickformat=".0%", title="Sellers ranked by revenue"),
                      yaxis=dict(tickformat=".0%", range=[0, 1.02]))
    chart(fig, 404, note=f"Cumulative share of revenue by seller rank. The top 10% of sellers bring in "
                         f"**{pct(top10_share)}** of it.")


@st.fragment
def volume_vs_rating(s, n_flagged: int) -> None:
    """Moving the slider redraws only this panel, not the whole page."""
    panel_head("Volume vs customer rating per seller",
               notes.flagged_sellers(n_flagged, MIN_FLAG_ORDERS, REVIEW_FLAG))
    min_orders = st.slider("Show sellers with at least N orders", 5, 200, 20, step=5, key="seller_min_orders")
    pts = s[s["orders"] >= min_orders]
    if pts.empty:
        st.info(f"No seller has {min_orders} or more orders in this selection. Move the slider left.",
                icon=":material/filter_alt_off:")
        return
    is_flag = (pts["avg_review"] < REVIEW_FLAG) & (pts["orders"] >= MIN_FLAG_ORDERS)
    fig = go.Figure()
    for mask, name, color in ((~is_flag, "Other sellers", P.primary), (is_flag, f"Avg review below {REVIEW_FLAG} ★", P.orange)):
        part = pts[mask]
        fig.add_scatter(
            x=part["orders"], y=part["avg_review"], mode="markers", name=name,
            marker=dict(size=8, color=color, opacity=0.8, line=dict(color=P.surface, width=1.5)),
            customdata=np.stack([part["seller_id"].str[:8], part["seller_state"], part["gmv"].round(0),
                                 part["late_rate"].round(3)], axis=-1),
            hovertemplate="Seller %{customdata[0]}… (%{customdata[1]})<br>%{x:,} orders · avg %{y:.2f} ★"
                          "<br>Revenue R$ %{customdata[2]:,.0f} · late %{customdata[3]:.1%}<extra></extra>",
        )
    fig.update_layout(xaxis=dict(type="log", title="Orders (log scale)"),
                      yaxis=dict(range=[1, 5.1], title="Avg review (★)"))
    chart(fig, 268, framed=False)


with right, sheet():
    volume_vs_rating(s, len(flagged))


@st.fragment
def leaderboard(s, flagged) -> None:
    """Searching or switching the toggle redraws only the table."""
    board = sheet()
    c1, c2 = board.columns([2, 1], vertical_alignment="bottom")
    search = c1.text_input("Search by seller ID or state", placeholder="e.g. 4869f7a5 or SP", key="seller_search")
    only_flagged = c2.toggle("Only sellers needing attention", key="seller_only_flagged")
    table = flagged if only_flagged else s
    if search:
        term = search.strip().lower()
        table = table[table["seller_id"].str.lower().str.startswith(term) | (table["seller_state"].str.lower() == term)]
    board.dataframe(
        table[["gmv_rank", "seller_id", "seller_state", "orders", "gmv", "categories", "avg_review", "late_rate",
               "avg_delivery_days"]],
        hide_index=True, width="stretch", height=420,
        column_config={
            "gmv_rank": st.column_config.NumberColumn("Rank", format="%d"),
            "seller_id": st.column_config.TextColumn("Seller ID"),
            "seller_state": st.column_config.TextColumn("State"),
            "orders": st.column_config.NumberColumn("Orders", format="%d"),
            "gmv": st.column_config.NumberColumn("Revenue (R$)", format="%.0f"),
            "categories": st.column_config.NumberColumn("Categories", format="%d"),
            "avg_review": st.column_config.NumberColumn("Avg review", format="%.2f ★"),
            "late_rate": st.column_config.NumberColumn("Late", format="percent"),
            "avg_delivery_days": st.column_config.NumberColumn("Avg delivery days", format="%.1f"),
        },
    )
    board.download_button("Download this table (CSV)", lazy_csv(table), file_name="sellers.csv", mime="text/csv",
                          icon=":material/download:", on_click="ignore")


st.subheader("Seller leaderboard")
leaderboard(s, flagged)
