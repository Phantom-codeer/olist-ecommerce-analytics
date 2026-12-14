"""Colours, chart styling and number formatting shared by every page.

Light, calm and precise: a soft grey page, white cards, near-black text and one blue accent.
The chart palette is a validated colour-blind-safe set (adjacent CVD separation >= 9): categorical
colours are always used in a fixed order (blue first, then orange, then purple), magnitude uses one
blue ramp, and red appears only where a value is a loss, always with a label saying so. The app is
light-only (.streamlit/config.toml fixes the theme), so there is one palette.
"""
import math
from dataclasses import dataclass

import plotly.graph_objects as go

FONT = 'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif'

# One hue (blue), light -> dark, evenly stepped in lightness.
_SEQ = [
    "#e8f1fd", "#d2e4fc", "#b9d5fa", "#9fc5f7", "#83b4f3", "#66a2ee", "#468fe8",
    "#227be1", "#0068d1", "#005ab6", "#004c9a", "#003e7e", "#003062",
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
    surface: str  # card background, used for the 2px ring around markers
    hover_bg: str
    good: str = "#248a3d"
    critical: str = "#d70015"

    @property
    def primary(self) -> str:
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
    # validated (light, white surface): adjacent CVD dE >= 9.0, normal-vision dE >= 23; slot 5 (amber) is
    # below 3:1 against white, so it never carries meaning without a label or table
    series=("#0071e3", "#f56300", "#a550d8", "#248a3d", "#d99000", "#e0336e", "#0a8ea8", "#d70015"),
    sequential=tuple(_SEQ),
    ink="#1d1d1f", ink_2="#6e6e73", grid="#ececf0", axis="#c7c7cc",
    land="#eeeef2", surface="#ffffff", hover_bg="#1d1d1f",
)


def palette() -> Palette:
    """The chart palette. The app is light-only, so this is always LIGHT."""
    return LIGHT


def template(p: Palette) -> go.layout.Template:
    # The tooltip is the inverse of the page (dark on light), so it reads as a layer above the chart.
    return go.layout.Template(layout=dict(
        font=dict(family=FONT, size=12.5, color=p.ink),
        paper_bgcolor=p.surface,
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=list(p.series),
        title=dict(font=dict(size=15, color=p.ink), x=0, xanchor="left", y=0.98, yanchor="top"),
        xaxis=dict(automargin=True, showgrid=False, linecolor=p.axis, ticks="outside", ticklen=4, tickcolor=p.axis,
                   tickfont=dict(color=p.ink_2), title=dict(font=dict(color=p.ink_2, size=12)), zeroline=False,
                   spikecolor=p.axis, spikethickness=1, spikedash="solid", spikemode="across", spikesnap="cursor"),
        yaxis=dict(automargin=True, gridcolor=p.grid, linecolor=p.axis, showline=False, tickfont=dict(color=p.ink_2),
                   title=dict(font=dict(color=p.ink_2, size=12)), zeroline=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0, itemsizing="constant",
                    font=dict(color=p.ink_2, size=12), title=dict(text="")),
        hoverlabel=dict(bgcolor=p.hover_bg, bordercolor=p.hover_bg, align="left",
                        font=dict(family=FONT, color=p.surface, size=12.5)),
        margin=dict(l=4, r=12, t=12, b=4),
        barcornerradius=5,
        bargap=0.34,
        transition=dict(duration=350, easing="cubic-in-out"),
        geo=dict(bgcolor="rgba(0,0,0,0)", landcolor=p.land, countrycolor="#d2d2d7", showland=True,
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
