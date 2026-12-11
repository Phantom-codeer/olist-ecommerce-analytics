"""Colours, chart styling and number formatting shared by every page.

The palette is a validated colour-blind-safe set: categorical colours are
always used in a fixed order, magnitude uses one blue ramp, and status colours
appear only when a colour means good / bad. Light and dark mode each get their
own stepped colours (not an automatic inversion); the app follows whichever
theme the visitor picks in Streamlit's settings menu.
"""
import math
from dataclasses import dataclass

import plotly.graph_objects as go
import streamlit as st

FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'

_SEQ_LIGHT = [
    "#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced",
    "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e",
]


@dataclass(frozen=True)
class Palette:
    mode: str
    series: tuple[str, ...]  # categorical slots: use in this order, never cycle
    sequential: tuple[str, ...]  # low -> high magnitude
    ink: str
    ink_2: str
    grid: str
    axis: str
    land: str
    surface: str  # page background, used for the 2px ring around markers
    hover_bg: str
    good: str = "#0aac23"
    critical: str = "#dc3c3d"

    @property
    def blue(self) -> str:
        return self.series[0]

    @property
    def orange(self) -> str:
        return self.series[1]

    @property
    def muted(self) -> str:
        return self.axis

    @property
    def sequential_scale(self) -> list:
        n = len(self.sequential) - 1
        return [[i / n, c] for i, c in enumerate(self.sequential)]


LIGHT = Palette(
    mode="light",
    series=("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"),
    sequential=tuple(_SEQ_LIGHT),
    ink="#191919", ink_2="#666666", grid="#e7e7e7", axis="#c2c2c2",
    land="#f3f4f6", surface="#ffffff", hover_bg="#ffffff",
)
DARK = Palette(
    mode="dark",
    series=("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"),
    # in dark mode "near zero" must sink into the dark surface, so the ramp runs dark -> light
    sequential=tuple(reversed(_SEQ_LIGHT)),
    ink="#efefef", ink_2="#9c9c9c", grid="#303030", axis="#474747",
    land="#1f232b", surface="#0e1117", hover_bg="#262730",
)


def palette() -> Palette:
    """The palette for the app's theme.

    .streamlit/config.toml fixes the theme (light by default), and that setting
    wins. st.context.theme is only a fallback for when no theme is configured,
    because it can report the browser's preference rather than the theme drawn.
    """
    try:
        base = st.get_option("theme.base")
        if base in ("light", "dark"):
            return DARK if base == "dark" else LIGHT
        return DARK if st.context.theme.type == "dark" else LIGHT
    except Exception:  # outside a Streamlit session (tests, scripts)
        return LIGHT


def template(p: Palette) -> go.layout.Template:
    return go.layout.Template(layout=dict(
        font=dict(family=FONT, size=13, color=p.ink),
        paper_bgcolor=p.surface,
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=list(p.series),
        title=dict(font=dict(size=15, color=p.ink), x=0, xanchor="left", y=0.98, yanchor="top"),
        xaxis=dict(automargin=True, showgrid=False, linecolor=p.axis, ticks="outside", tickcolor=p.axis,
                   tickfont=dict(color=p.ink_2), title=dict(font=dict(color=p.ink_2)), zeroline=False),
        yaxis=dict(automargin=True, gridcolor=p.grid, linecolor=p.axis, showline=False, tickfont=dict(color=p.ink_2),
                   title=dict(font=dict(color=p.ink_2)), zeroline=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0,
                    font=dict(color=p.ink_2), title=dict(text="")),
        hoverlabel=dict(bgcolor=p.hover_bg, bordercolor=p.axis, font=dict(family=FONT, color=p.ink, size=13)),
        margin=dict(l=8, r=16, t=48, b=8),
        barcornerradius=4,
        bargap=0.3,
        geo=dict(bgcolor="rgba(0,0,0,0)", landcolor=p.land, countrycolor=p.axis, showland=True,
                 showcountries=True, showocean=False, showlakes=False, showcoastlines=False, showframe=False),
    ))


PLOTLY_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"]}


# ---------------------------------------------------------------- formatting
def _bad(value) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def brl(value: float, decimals: int = 1) -> str:
    """Brazilian reais in compact form: R$ 15.7M, R$ 160.19"""
    if _bad(value):
        return "–"
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(value) >= limit:
            return f"R$ {value / limit:,.{decimals}f}{suffix}"
    return f"R$ {value:,.2f}"


def num(value: float) -> str:
    if _bad(value):
        return "–"
    return f"{value / 1e3:,.1f}K" if abs(value) >= 10_000 else f"{value:,.0f}"


def pct(value: float, decimals: int = 1) -> str:
    """value is a fraction: 0.068 -> 6.8%"""
    return "–" if _bad(value) else f"{value * 100:.{decimals}f}%"


def stars(value: float) -> str:
    return "–" if _bad(value) else f"{value:.2f} ★"


def days(value: float) -> str:
    return "–" if _bad(value) else f"{value:.1f} days"
