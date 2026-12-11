"""Small building blocks used by the pages."""
import html
import math
from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lib.theme import PLOTLY_CONFIG, palette, template


@dataclass
class Kpi:
    label: str
    value: str
    delta: str | None = None             # e.g. "+12.3% vs prev."
    higher_is_better: bool | None = True  # None = the change is neither good nor bad
    help: str | None = None


def kpis(items: list[Kpi], min_tile_px: int = 150) -> None:
    """A row of KPI tiles that wraps into rows of three on narrower screens,
    so numbers are never cut off. Deltas carry an arrow and a sign, not colour alone."""
    p = palette()
    n = len(items)
    good_ink, bad_ink = ("#006c10", "#b3261e") if p.mode == "light" else ("#53c556", "#eb6263")
    cards = []
    for k in items:
        title = f' title="{html.escape(k.help)}"' if k.help else ""
        icon = ' <span class="kpi-help" aria-hidden="true">ⓘ</span>' if k.help else ""
        delta_html = ""
        if k.delta:
            sign = k.delta.strip()[:1]
            arrow = "▲" if sign == "+" else "▼" if sign in "-−" else ""
            if k.higher_is_better is None or arrow == "":
                color = p.ink_2
            else:
                color = good_ink if (arrow == "▲") == k.higher_is_better else bad_ink
            delta_html = f'<div class="kpi-delta" style="color:{color}">{arrow} {html.escape(k.delta)}</div>'
        cards.append(
            f'<div class="kpi"{title}><div class="kpi-label">{html.escape(k.label)}{icon}</div>'
            f'<div class="kpi-value">{html.escape(k.value)}</div>{delta_html}</div>'
        )
    st.html(f"""
<style>
.kpi-wrap {{ container-type: inline-size; }}
.kpi-grid-{n} {{ display: grid; grid-template-columns: repeat({n}, minmax(0, 1fr)); gap: 12px; margin: 2px 0 6px; }}
@container (max-width: {n * min_tile_px}px) {{ .kpi-grid-{n} {{ grid-template-columns: repeat({math.ceil(n / 2) if n > 3 else n}, minmax(0, 1fr)); }} }}
@container (max-width: 420px) {{ .kpi-grid-{n} {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
.kpi {{ border: 1px solid {p.grid}; border-radius: 10px; padding: 12px 14px; background: {p.surface}; }}
.kpi-label {{ font-size: 0.82rem; color: {p.ink_2}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.kpi-help {{ color: {p.axis}; cursor: help; }}
.kpi-value {{ font-size: 1.55rem; font-weight: 600; color: {p.ink}; line-height: 1.3; white-space: nowrap; }}
.kpi-delta {{ font-size: 0.78rem; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
</style>
<div class="kpi-wrap"><div class="kpi-grid-{n}">{''.join(cards)}</div></div>
""")


def chart(fig: go.Figure, height: int = 360) -> None:
    """Draw a Plotly figure in the app's own style (light or dark to match the visitor's theme)."""
    fig.update_layout(template=template(palette()), height=height)
    # A legend row needs its own space between the title and the plot.
    named = [t for t in fig.data if t.name and t.showlegend is not False]
    if len(named) >= 2:
        fig.update_layout(margin=dict(t=84), legend=dict(y=1.02, yanchor="bottom"))
    st.plotly_chart(fig, theme=None, config=PLOTLY_CONFIG, width="stretch")


def data_view(df: pd.DataFrame, label: str = "View data", file_name: str | None = None, **dataframe_kwargs) -> None:
    """Every chart gets a table view: values never hide behind a tooltip."""
    with st.expander(label):
        st.dataframe(df, hide_index=True, width="stretch", **dataframe_kwargs)
        if file_name:
            st.download_button("Download CSV", df.to_csv(index=False).encode("utf-8"),
                               file_name=file_name, mime="text/csv", key=f"dl_{file_name}")


def delta_pct(current: float, previous: float) -> str | None:
    if previous is None or pd.isna(previous) or previous == 0 or pd.isna(current):
        return None
    return f"{(current / previous - 1) * 100:+.1f}% vs prev."


def delta_points(current: float, previous: float, unit: str = "pp", scale: float = 100, decimals: int = 1) -> str | None:
    if previous is None or pd.isna(previous) or pd.isna(current):
        return None
    return f"{(current - previous) * scale:+.{decimals}f} {unit} vs prev."


def empty_state() -> None:
    st.info("No orders match these filters. Widen the date range or clear a filter.", icon=":material/filter_alt_off:")
    st.stop()
