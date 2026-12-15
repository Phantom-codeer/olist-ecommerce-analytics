"""Small building blocks used by the pages, and the stylesheet that ties them together.

Layout vocabulary (the same on every page):
  page_header  title, one-line purpose and, on the Olist pages, the active filter scope
  kpis         one band of headline numbers; a number that moves over time can show its monthly line
  chart        a white panel: title + takeaway on top, the chart, and a "Data" button that opens the
               numbers behind it (table + CSV), so nothing hides behind a tooltip
  findings     a short ranked list of what the numbers say
"""
import base64
import functools
import html
import math
import re
from urllib.parse import quote
from dataclasses import dataclass, field

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lib.theme import PLOTLY_CONFIG, palette, template

# ---------------------------------------------------------------- tokens
INK, INK_2, INK_3 = "#1d1d1f", "#6e6e73", "#86868b"
LINE, LINE_STRONG = "#e8e8ed", "#d2d2d7"
GROUND, SURFACE, FILL = "#f5f5f7", "#ffffff", "#f0f0f3"
BLUE, BLUE_INK, BLUE_WASH = "#0071e3", "#0066cc", "#e8f1fd"
GOOD_INK, BAD_INK = "#1d7a34", "#d70015"

_ICONS = {  # Material Symbols paths, 24px grid
    "info": "M11 17h2v-6h-2v6zm1-15C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 "
            "0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8zM11 9h2V7h-2v2z",
    "up": "M4 12l1.41 1.41L11 7.83V20h2V7.83l5.58 5.59L20 12l-8-8-8 8z",
    "down": "M20 12l-1.41-1.41L13 16.17V4h-2v12.17l-5.58-5.59L4 12l8 8 8-8z",
    "star": "M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z",
    "lock": "M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1"
            "-.9-2-2-2zm-6 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2zm3.1-9H8.9V6c0-1.71 1.39-3.1 3.1-3.1 1.71 0 "
            "3.1 1.39 3.1 3.1v2z",
}


def _svg_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def icon(name: str) -> str:
    """An icon drawn with a CSS mask, so it takes the text colour (st.html strips inline <svg>)."""
    return f'<span class="ic ic-{name}" aria-hidden="true"></span>'


def _mask(d: str) -> str:
    svg = f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='{d}'/></svg>"
    return 'url("data:image/svg+xml,' + quote(svg, safe="") + '")'


_ICON_CSS = "\n".join(f".ic-{name} {{ --m: {_mask(d)}; }}" for name, d in _ICONS.items())


CSS = f"""
<style>
:root {{
  --ink:{INK}; --ink-2:{INK_2}; --ink-3:{INK_3}; --line:{LINE}; --line-strong:{LINE_STRONG};
  --ground:{GROUND}; --surface:{SURFACE}; --fill:{FILL}; --blue:{BLUE}; --blue-ink:{BLUE_INK}; --blue-wash:{BLUE_WASH};
  --ease: cubic-bezier(.25,.1,.25,1); --ease-out: cubic-bezier(.16,1,.3,1);
  --shadow: 0 1px 1px rgba(0,0,0,.02), 0 4px 16px rgba(0,0,0,.045);
  --shadow-hover: 0 2px 4px rgba(0,0,0,.03), 0 14px 32px rgba(0,0,0,.08);
  --thumb: 0 1px 2px rgba(0,0,0,.1), 0 3px 8px rgba(0,0,0,.1);
}}
html {{ scroll-behavior: smooth; }}
body {{ -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; text-rendering: optimizeLegibility; }}
::selection {{ background: #b3d7ff; color: var(--ink); }}
::-webkit-scrollbar {{ width: 11px; height: 11px; }}
::-webkit-scrollbar-thumb {{ background: rgba(0,0,0,.18); border-radius: 11px; border: 3px solid transparent;
  background-clip: content-box; }}
::-webkit-scrollbar-thumb:hover {{ background-color: rgba(0,0,0,.3); }}
.ic {{ display:inline-block; width:1em; height:1em; flex:none; background-color: currentColor;
  -webkit-mask: var(--m) center / contain no-repeat; mask: var(--m) center / contain no-repeat; }}
{_ICON_CSS}
@keyframes rise {{ from {{ opacity: 0; transform: translateY(12px); }} to {{ opacity: 1; transform: none; }} }}
@keyframes fade {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}

/* ---------- frame */
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stMainBlockContainer"] {{ max-width: 1320px; padding: 2.8rem 3rem 6rem; }}
[data-testid="stMain"] h1, [data-testid="stMain"] h2, [data-testid="stMain"] h3,
[data-testid="stMain"] h4, [data-testid="stMain"] h5 {{ letter-spacing: -0.022em; color: var(--ink); }}
[data-testid="stMain"] [data-testid="stHeading"] h3 {{ padding-top: 1.3rem; font-size: 1.32rem; }}
[data-testid="stCaptionContainer"] {{ color: var(--ink-2); opacity: 1; line-height: 1.55; }}
[data-testid="stMarkdownContainer"] p {{ line-height: 1.6; }}
.js-plotly-plot .plotly .xtick text, .js-plotly-plot .plotly .ytick text {{ font-variant-numeric: tabular-nums; }}

/* ---------- sidebar: frosted, light */
[data-testid="stSidebar"] {{ background: rgba(251,251,253,.82); backdrop-filter: saturate(180%) blur(24px);
  -webkit-backdrop-filter: saturate(180%) blur(24px); border-right: 1px solid var(--line); }}
[data-testid="stSidebarContent"] {{ display: flex; flex-direction: column; background: transparent; }}
[data-testid="stSidebarHeader"] {{ order: 0; height: 2.6rem; min-height: 2.6rem; }}
[data-testid="stSidebarUserContent"] {{ order: 1; padding-top: 0; padding-bottom: .3rem; }}
[data-testid="stSidebarNav"] {{ order: 2; }}
[data-testid="stSidebarNavSeparator"] {{ display: none; }}
[data-testid="stNavSectionHeader"] {{ color: var(--ink-3); font-size: .74rem; font-weight: 600; letter-spacing: .01em;
  text-transform: none; padding-top: 1rem; }}
[data-testid="stSidebarNavLink"] {{ border-radius: 10px; margin: 1px 0; transition: background-color .2s var(--ease); }}
[data-testid="stSidebarNavLink"] span {{ color: var(--ink) !important; }}
[data-testid="stSidebarNavLink"] [data-testid="stIconMaterial"] {{ color: var(--ink-2) !important; }}
[data-testid="stSidebarNavLink"]:hover {{ background: rgba(0,0,0,.045); }}
[data-testid="stSidebarNavLink"][aria-current="page"],
[data-testid="stSidebarNavLink"].active {{ background: var(--blue-wash); }}
[data-testid="stSidebarNavLink"][aria-current="page"] span,
[data-testid="stSidebarNavLink"][aria-current="page"] [data-testid="stIconMaterial"] {{ color: var(--blue-ink) !important; }}
[data-testid="stSidebarNavLink"][aria-current="page"] p {{ font-weight: 600; }}
.brand {{ padding: .2rem .25rem 1.1rem; border-bottom: 1px solid var(--line); }}
.brand-row {{ display: flex; align-items: center; gap: .65rem; }}
.brand-mark {{ width: 32px; height: 32px; flex: none; border-radius: 8px;
  box-shadow: 0 1px 2px rgba(0,0,0,.08), 0 4px 10px -4px rgba(0,113,227,.45); }}
.brand-name {{ font-weight: 650; font-size: .98rem; line-height: 1.2; color: var(--ink); letter-spacing: -.015em; }}
.brand-sub {{ font-size: .8rem; color: var(--ink-2); line-height: 1.5; margin: .7rem 0 0; }}
.brand-meta {{ display: flex; gap: .35rem; flex-wrap: wrap; margin-top: .7rem; }}
.brand-meta span {{ font-size: .7rem; color: var(--ink-2); background: var(--fill); border-radius: 999px;
  padding: 2px 8px; font-variant-numeric: tabular-nums; }}

/* ---------- page header */
.pg {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 1.5rem; flex-wrap: wrap;
  margin: 0 0 .5rem; animation: rise .7s var(--ease-out) both; }}
.pg h1 {{ font-size: 2.6rem; line-height: 1.07; font-weight: 700; letter-spacing: -.03em; color: var(--ink);
  margin: 0; padding: 0; text-wrap: balance; }}
.pg p {{ margin: .6rem 0 0; color: var(--ink-2); font-size: 1.06rem; line-height: 1.5; max-width: 62ch;
  text-wrap: pretty; letter-spacing: -.005em; }}
.scope {{ display: flex; gap: .35rem; flex-wrap: wrap; justify-content: flex-end; padding-bottom: .2rem; }}
.scope span {{ font-size: .78rem; color: var(--ink-2); background: var(--surface); border-radius: 999px;
  padding: 4px 11px; white-space: nowrap; font-variant-numeric: tabular-nums; box-shadow: var(--shadow); }}
.scope span.on {{ background: var(--blue-wash); color: var(--blue-ink); font-weight: 600; box-shadow: none; }}

/* ---------- cards (st.container(key="sheet-…")) */
[class*="st-key-sheet-"], [class*="st-key-filterbar"] {{ background: var(--surface); border-radius: 18px;
  box-shadow: var(--shadow); transition: box-shadow .4s var(--ease); animation: rise .6s var(--ease-out) both; }}
[class*="st-key-sheet-"] {{ padding: 20px 22px 14px; }}
[class*="st-key-sheet-"]:hover {{ box-shadow: var(--shadow-hover); }}
[class*="st-key-sheet-"] [class*="st-key-sheet-"] {{ box-shadow: none; border: 1px solid var(--line); animation: none; }}
[class*="st-key-filterbar"] {{ padding: 14px 20px 14px; }}
[class*="st-key-filterbar"] label p {{ font-size: .8rem; color: var(--ink-2); font-weight: 500; }}
/* when the panel is narrow (small laptop window, tablet), wrap the controls instead of squeezing them */
[class*="st-key-filterbar"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]) {{
  flex-wrap: wrap; row-gap: 12px; }}
[class*="st-key-filterbar"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{ min-width: 210px; }}
[class*="st-key-filterbar"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has(button):not(:has(input)) {{
  min-width: max-content; flex-grow: 0; }}
.ph-t {{ font-weight: 650; font-size: 1.02rem; color: var(--ink); line-height: 1.3; letter-spacing: -.012em;
  text-wrap: balance; }}
.ph-n {{ font-size: .87rem; color: var(--ink-2); line-height: 1.5; margin-top: .25rem; max-width: 78ch;
  text-wrap: pretty; }}
.ph-n strong {{ color: var(--ink); font-weight: 600; }}
[class*="st-key-ph-"] [data-testid="stPopover"] button {{ color: var(--blue-ink); min-height: 0; padding: 3px 10px;
  font-size: .82rem; }}
[class*="st-key-ph-"] [data-testid="stPopover"] button:hover {{ background: var(--blue-wash); }}
.st-key-sql_text textarea {{ font-family: "JetBrains Mono", ui-monospace, monospace; font-size: .85rem;
  line-height: 1.6; }}

/* ---------- steps, notices, focus line */
.step {{ display: flex; gap: 14px; align-items: flex-start; margin: 0 0 .35rem; }}
.step-n {{ width: 28px; height: 28px; border-radius: 50%; background: var(--ink); color: #fff; font-weight: 600;
  font-size: .85rem; display: grid; place-items: center; flex: none; margin-top: 1px;
  font-variant-numeric: tabular-nums; }}
.step-t {{ font-size: 1.22rem; font-weight: 650; letter-spacing: -.02em; color: var(--ink); line-height: 1.3; }}
.step-s {{ font-size: .93rem; color: var(--ink-2); line-height: 1.55; margin-top: .2rem; max-width: 82ch;
  text-wrap: pretty; }}
.step-s strong {{ color: var(--ink); font-weight: 600; }}
.note {{ display: flex; gap: 10px; align-items: flex-start; background: var(--surface); border-radius: 12px;
  padding: 12px 14px; font-size: .88rem; color: var(--ink-2); line-height: 1.55; margin: .2rem 0 .4rem; }}
[class*="st-key-sheet-"] .note, [data-testid="stExpander"] .note {{ background: var(--ground); }}
.note .ic {{ width: 17px; height: 17px; color: var(--blue); margin-top: 2px; }}
.note strong {{ color: var(--ink); font-weight: 600; }}
.focus-line {{ margin: 0; font-size: .88rem; color: var(--ink-2); font-variant-numeric: tabular-nums; }}
.focus-line b {{ color: var(--ink); font-weight: 600; }}

/* ---------- controls */
button {{ transition: background-color .2s var(--ease), color .2s var(--ease), box-shadow .2s var(--ease),
  transform .12s var(--ease) !important; }}
button:active {{ transform: scale(.97); }}
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {{ border: 0; font-weight: 500; }}
[data-testid="stBaseButton-primary"]:hover, [data-testid="stBaseButton-primaryFormSubmit"]:hover {{
  background: #0077ed; }}
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"] {{ background: #e8e8ed;
  border: 0; color: var(--ink); font-weight: 500; }}
[data-testid="stBaseButton-secondary"]:hover, [data-testid="stBaseButton-secondaryFormSubmit"]:hover {{
  background: #dedee3; color: var(--ink); }}
[data-testid="stBaseButton-tertiary"] {{ color: var(--blue-ink); }}
[data-testid="stBaseButton-tertiary"]:hover {{ color: var(--blue); }}
/* segmented controls: a grey track with a white thumb */
[data-testid="stButtonGroup"] > div {{ background: #e8e8ed; padding: 2px; border-radius: 10px; gap: 0;
  width: max-content; max-width: 100%; flex-wrap: wrap; }}
[data-testid="stButtonGroup"] button {{ border: 0 !important; border-radius: 8px !important;
  background: transparent !important; color: var(--ink) !important; font-weight: 500; min-height: 32px;
  padding: 4px 14px; box-shadow: none; }}
[data-testid="stButtonGroup"] button:hover {{ background: rgba(255,255,255,.6) !important; }}
[data-testid="stButtonGroup"] button[aria-checked="true"], [data-testid="stButtonGroup"] button[data-selected="true"] {{
  background: #fff !important; box-shadow: var(--thumb); color: var(--ink) !important; }}
[data-testid="stButtonGroup"] button[aria-checked="true"] p {{ font-weight: 600; }}
[data-testid="stButtonGroup"] button p {{ font-size: .88rem; }}
/* tabs: pill track */
[data-testid="stTabs"] [role="tablist"] {{ background: #e8e8ed; padding: 3px; border-radius: 12px; gap: 2px;
  width: max-content; max-width: 100%; overflow-x: auto; scrollbar-width: none; }}
[data-testid="stTabs"] [role="tablist"]::-webkit-scrollbar {{ display: none; }}
[data-testid="stTabs"] [role="tab"] {{ border-radius: 9px; padding: 6px 14px; height: auto; margin: 0;
  color: var(--ink-2); transition: background-color .25s var(--ease), color .25s var(--ease); white-space: nowrap; }}
[data-testid="stTabs"] [role="tab"] p {{ font-size: .88rem; font-weight: 500; }}
[data-testid="stTabs"] [role="tab"]:hover {{ color: var(--ink); background: rgba(255,255,255,.5); }}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] {{ background: #fff; color: var(--ink); box-shadow: var(--thumb); }}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] p {{ font-weight: 600; }}
[data-testid="stTabs"] .react-aria-SelectionIndicator, [data-testid="stTabs"] [data-baseweb="tab-highlight"],
[data-testid="stTabs"] [data-baseweb="tab-border"] {{ display: none !important; }}
[data-testid="stTabs"] [role="tabpanel"] {{ padding-top: 1.1rem; animation: fade .45s var(--ease-out) both; }}
/* inputs */
[data-baseweb="select"] > div, [data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="base-input"] {{
  transition: box-shadow .2s var(--ease), background-color .2s var(--ease); }}
[data-baseweb="select"] > div:focus-within, [data-baseweb="input"]:focus-within,
[data-baseweb="textarea"]:focus-within {{ box-shadow: 0 0 0 4px rgba(0,113,227,.16); }}
[data-baseweb="tag"] {{ background: var(--blue-wash) !important; }}
[data-baseweb="tag"] span {{ color: var(--blue-ink) !important; }}
[data-testid="stSlider"] [role="slider"] {{ background: #fff !important; width: 22px; height: 22px;
  box-shadow: 0 .5px 4px rgba(0,0,0,.14), 0 6px 13px rgba(0,0,0,.12) !important; border: .5px solid rgba(0,0,0,.04); }}
[data-testid="stFileUploaderDropzone"] {{ background: var(--ground); border: 1.5px dashed #c7c7cc; border-radius: 14px;
  transition: border-color .2s var(--ease), background-color .2s var(--ease); }}
[data-testid="stFileUploaderDropzone"]:hover {{ border-color: var(--blue); background: var(--blue-wash); }}
[data-testid="stExpander"] details {{ background: var(--surface); border: 0; border-radius: 16px; box-shadow: var(--shadow);
  animation: rise .6s var(--ease-out) both; }}
[class*="st-key-sheet-"] [data-testid="stExpander"] details {{ box-shadow: none; border: 1px solid var(--line);
  border-radius: 12px; animation: none; }}
[data-testid="stExpander"] summary {{ border-radius: 16px; }}
[data-testid="stExpander"] summary:hover {{ color: var(--blue-ink); }}
[data-testid="stAlertContainer"] {{ border-radius: 14px; }}
[data-testid="stDataFrame"], [data-testid="stDataFrameResizable"] {{ border-radius: 12px; }}
[data-testid="stForm"] {{ border: 0; padding: 0; }}

/* ---------- KPI tiles */
.kband {{ container-type: inline-size; animation: rise .6s var(--ease-out) both; }}
.kgrid {{ display: grid; gap: 12px; }}
.kpi {{ background: var(--surface); border-radius: 18px; box-shadow: var(--shadow); padding: 16px 18px 14px;
  min-width: 0; display: flex; flex-direction: column; gap: 3px; container-type: inline-size;
  transition: transform .45s var(--ease-out), box-shadow .45s var(--ease-out); }}
.kpi:hover {{ transform: translateY(-2px); box-shadow: var(--shadow-hover); }}
.kpi-l {{ font-size: .8rem; color: var(--ink-2); font-weight: 500; display: flex; align-items: center; gap: 4px;
  line-height: 1.3; }}
.kpi-l .ic {{ flex: none; width: 13px; height: 13px; color: var(--ink-3); cursor: help; }}
.kpi-v {{ font-size: clamp(1.1rem, 19cqw, 1.85rem); font-weight: 650; letter-spacing: -.028em; color: var(--ink); line-height: 1.15;
  margin-top: auto; white-space: nowrap; display: flex; align-items: center; gap: 4px; font-variant-numeric: tabular-nums; }}
.kpi-v .ic {{ width: .6em; height: .6em; color: #ff9f0a; margin-left: 2px; }}
.kpi-d {{ font-size: .77rem; color: var(--ink-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  display: flex; align-items: center; gap: 4px; font-variant-numeric: tabular-nums; }}
.kpi-d b {{ font-weight: 600; display: inline-flex; align-items: center; gap: 1px; }}
.kpi-d .ic {{ width: 12px; height: 12px; }}
.kpi-d .good {{ color: {GOOD_INK}; }} .kpi-d .bad {{ color: {BAD_INK}; }} .kpi-d .flat {{ color: var(--ink); }}
.spark {{ width: 100%; height: 26px; margin-top: 8px; display: block; overflow: visible; }}
.knote {{ font-size: .8rem; color: var(--ink-2); margin: .55rem .2rem 0; }}

/* ---------- findings */
.fnd {{ list-style: none; margin: .45rem 0 0 !important; padding: 0 !important; }}
.fnd li {{ margin: 0 !important; padding: .8rem 0 .85rem; border-top: 1px solid var(--line); font-size: .91rem;
  color: var(--ink-2); line-height: 1.55; }}
.fnd li:first-child {{ border-top: 0; padding-top: .35rem; }}
.fnd li > strong:first-child {{ display: block; color: var(--ink); font-weight: 600; font-size: .96rem;
  margin-bottom: .15rem; letter-spacing: -.01em; }}
.fnd li strong {{ color: var(--ink); font-weight: 600; font-variant-numeric: tabular-nums; }}

@media (max-width: 900px) {{
  [data-testid="stMainBlockContainer"] {{ padding: 3.6rem 1rem 4rem; }}
  .pg h1 {{ font-size: 2rem; }}
  .scope {{ justify-content: flex-start; }}
  .kpi-v {{ font-size: clamp(1.1rem, 19cqw, 1.55rem); }}
  [class*="st-key-sheet-"] {{ padding: 16px 16px 10px; }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ animation: none !important; transition: none !important; scroll-behavior: auto !important; }}
}}
</style>
"""


def start_page() -> None:
    """Call once at the top of every run: stylesheet + fresh panel counter."""
    st.session_state["_ui_seq"] = 0
    st.html(CSS)


def _key(prefix: str) -> str:
    n = st.session_state.get("_ui_seq", 0) + 1
    st.session_state["_ui_seq"] = n
    return f"{prefix}-{n}"


def sheet():
    """A white panel. Use as `with sheet(): ...`."""
    return st.container(key=_key("sheet"))


def _md_inline(text: str) -> str:
    """Escape, then turn **bold** into <strong>."""
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(str(text)))


def step_head(n: int, title: str, note: str = "") -> None:
    """A numbered step: dark circle, title and a one-line explanation (**bold** allowed)."""
    sub = f'<div class="step-s">{_md_inline(note)}</div>' if note else ""
    st.html(f'<div class="step"><span class="step-n">{n}</span><div><div class="step-t">{html.escape(title)}</div>'
            f"{sub}</div></div>")


def notice(name: str, text: str) -> None:
    """A soft grey note with an icon. **bold** and *italic* allowed."""
    body = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", _md_inline(text))
    st.html(f'<div class="note">{icon(name)}<div>{body}</div></div>')


# ---------------------------------------------------------------- page chrome
_BRAND_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#3a9bff"/><stop offset="1" stop-color="#0066d6"/></linearGradient></defs>
  <rect width="32" height="32" rx="8" fill="url(#g)"/>
  <path d="M8 21.5l5-5 4 3.2 7-8.2" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"
        stroke-linejoin="round"/>
  <circle cx="24" cy="11.5" r="2.2" fill="#fff"/>
</svg>"""
BRAND_MARK = f'<img class="brand-mark" src="{_svg_uri(_BRAND_SVG)}" alt="">'


def sidebar_brand(name: str, sub: str, meta: list[str]) -> None:
    chips = "".join(f"<span>{html.escape(m)}</span>" for m in meta)
    st.html(f'<div class="brand"><div class="brand-row">{BRAND_MARK}<div class="brand-name">{html.escape(name)}</div>'
            f'</div><p class="brand-sub">{html.escape(sub)}</p><div class="brand-meta">{chips}</div></div>')


def page_header(title: str, subtitle: str = "", scope: list[tuple[str, bool]] | None = None, where=None) -> None:
    """scope: (text, is_narrowed) pairs; a narrowed filter is tinted so a changed view is obvious."""
    chips = ""
    if scope:
        chips = '<div class="scope" aria-label="Active filters">' + "".join(
            f'<span class="{"on" if on else ""}">{html.escape(t)}</span>' for t, on in scope) + "</div>"
    sub = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    (where or st).html(f'<header class="pg"><div><h1>{html.escape(title)}</h1>{sub}</div>{chips}</header>')


# ---------------------------------------------------------------- KPI band
@dataclass
class Kpi:
    label: str
    value: str
    delta: str | None = None             # e.g. "+12.3% vs prev."
    higher_is_better: bool | None = True  # None = the change is neither good nor bad
    help: str | None = None
    trend: list[float] = field(default_factory=list)  # monthly values, oldest first: drawn as a small line


def _spark(values: list[float]) -> str:
    v = [float(x) for x in values if x is not None and not (isinstance(x, float) and math.isnan(x))]
    if len(v) < 3:
        return ""
    lo, hi = min(v), max(v)
    span = (hi - lo) or 1.0
    w, h, pad = 100.0, 26.0, 2.5
    pts = [(i / (len(v) - 1) * w, h - pad - (x - lo) / span * (h - 2 * pad)) for i, x in enumerate(v)]
    line = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
    area = f"0,{h} {line} {w},{h}"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none">'
           f'<polygon points="{area}" fill="{BLUE_WASH}"/>'
           f'<polyline points="{line}" fill="none" stroke="{BLUE}" stroke-width="1.6" '
           f'vector-effect="non-scaling-stroke" stroke-linejoin="round" stroke-linecap="round"/></svg>')
    return f'<img class="spark" src="{_svg_uri(svg)}" alt="Monthly trend over the selected months">'


def _delta_html(k: Kpi) -> str:
    if not k.delta:
        return ""
    text = k.delta.strip()
    change, _, rest = text.partition(" vs ")
    sign = change[:1]
    direction = "up" if sign == "+" else "down" if sign in "-−" else ""
    if k.higher_is_better is None or not direction:
        tone = "flat"
    else:
        tone = "good" if (direction == "up") == k.higher_is_better else "bad"
    arrow = icon(direction) if direction else ""
    cmp_ = f" vs {html.escape(rest)}" if rest else ""
    return f'<div class="kpi-d"><b class="{tone}">{arrow}{html.escape(change)}</b>{cmp_}</div>'


def kpis(items: list[Kpi], min_tile_px: int = 150, note: str | None = None) -> None:
    """One band of headline numbers. Wraps into rows of three (then two) on narrow screens so numbers
    are never cut off. Changes carry an arrow and a sign, not colour alone."""
    n = len(items)
    cells = []
    for k in items:
        tip = f' title="{html.escape(k.help)}"' if k.help else ""
        info = icon("info") if k.help else ""
        value = html.escape(k.value)
        if value.endswith(" ★"):
            value = value[:-2] + icon("star")
        cells.append(f'<div class="kpi"{tip}><div class="kpi-l">{html.escape(k.label)}{info}</div>'
                     f'<div class="kpi-v">{value}</div>{_delta_html(k)}{_spark(k.trend)}</div>')
    mid = math.ceil(n / 2) if n > 3 else n
    st.html(f"""<style>
.kg{n} {{ grid-template-columns: repeat({n}, minmax(0, 1fr)); }}
@container (max-width: {n * min_tile_px}px) {{ .kg{n} {{ grid-template-columns: repeat({mid}, minmax(0, 1fr)); }} }}
@container (max-width: 420px) {{ .kg{n} {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
</style><div class="kband"><div class="kgrid kg{n}">{''.join(cells)}</div></div>
{f'<p class="knote">{html.escape(note)}</p>' if note else ''}""")


# ---------------------------------------------------------------- charts
def csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def lazy_csv(df: pd.DataFrame):
    """CSV for st.download_button, built only when someone presses the button (use with on_click="ignore")."""
    return functools.partial(csv_bytes, df)


def _data_popover(df: pd.DataFrame, file_name: str | None, label: str, dataframe_kwargs: dict) -> None:
    with st.popover(label, icon=":material/table_view:", type="tertiary"):
        st.dataframe(df, hide_index=True, width=min(980, 150 * max(3, len(df.columns))), height=min(36 * (len(df) + 1) + 3, 420),
                     **dataframe_kwargs)
        if file_name:
            st.download_button("Download CSV", lazy_csv(df), file_name=file_name, mime="text/csv",
                               key=f"dl_{file_name}", icon=":material/download:", type="tertiary", on_click="ignore")


def panel_head(title: str | None, note: str | None = None, data: pd.DataFrame | None = None,
               file_name: str | None = None, data_label: str = "Data", **dataframe_kwargs) -> None:
    """Title + takeaway on the left, the "Data" button on the right."""
    if not title and not note and data is None:
        return
    with st.container(horizontal=True, vertical_alignment="top", gap="small", wrap=False, key=_key("ph")):
        t = f'<div class="ph-t">{_md_inline(title)}</div>' if title else ""
        nt = f'<div class="ph-n">{_md_inline(note)}</div>' if note else ""
        st.html(f"<div>{t}{nt}</div>", width="stretch")
        if data is not None:
            _data_popover(data, file_name, data_label, dataframe_kwargs)


def _monthly_x(fig: go.Figure) -> bool:
    """True when every trace's x values are dates on the 1st of a month (a monthly series)."""
    seen = False
    for t in fig.data:
        x = getattr(t, "x", None)
        if x is None or len(x) == 0:
            continue
        try:
            idx = pd.DatetimeIndex(x) if pd.api.types.is_datetime64_any_dtype(pd.Series(x)) else None
        except (TypeError, ValueError):
            idx = None
        if idx is None or not (idx.day == 1).all():
            return False
        seen = True
    return seen


def chart(fig: go.Figure, height: int = 360, *, note: str | None = None, data: pd.DataFrame | None = None,
          file_name: str | None = None, data_label: str = "Data", framed: bool = True, **dataframe_kwargs) -> None:
    """Draw a Plotly figure in its own panel. The figure's title becomes the panel title; `note` is the
    one-line takeaway under it; `data` adds a "Data" button with the table and a CSV download.
    framed=False draws into the current container (for a panel that also holds controls)."""
    title = fig.layout.title.text if fig.layout.title and fig.layout.title.text else None
    fig.update_layout(template=template(palette()), height=height, title_text=None)
    named = [t for t in fig.data if t.name and t.showlegend is not False]
    top = 34 if len(named) >= 2 else 12
    if fig.layout.annotations:
        top = max(top, 34)
    fig.update_layout(margin=dict(t=top))
    if len(named) >= 2:
        fig.update_layout(legend=dict(y=1.0, yanchor="bottom"))
    if any(t.type == "scatter" and "lines" in (t.mode or "") for t in fig.data) and fig.layout.xaxis.type != "log":
        fig.update_xaxes(showspikes=True)
    if _monthly_x(fig):
        fig.update_xaxes(hoverformat="%b %Y")
        months = sorted({pd.Timestamp(x) for t in fig.data for x in t.x})
        if len(months) <= 4:  # few points: Plotly would otherwise label days or even milliseconds
            fig.update_xaxes(tickvals=months, ticktext=[f"{d:%b %Y}" for d in months])
        if len(months) == 1:
            fig.update_xaxes(range=[months[0] - pd.Timedelta(days=31), months[0] + pd.Timedelta(days=31)])
            fig.update_traces(width=pd.Timedelta(days=20).total_seconds() * 1000, selector=dict(type="bar"))
    with sheet() if framed else st.container():
        panel_head(title, note, data, file_name, data_label, **dataframe_kwargs)
        st.plotly_chart(fig, theme=None, config=PLOTLY_CONFIG, width="stretch")


def data_view(df: pd.DataFrame, label: str = "View data", file_name: str | None = None, **dataframe_kwargs) -> None:
    """A table behind a button, for numbers that are not tied to one chart."""
    with st.container(horizontal=True, horizontal_alignment="right", key=_key("ph")):
        _data_popover(df, file_name, label, dataframe_kwargs)


def findings(items: list[str], title: str = "What the data says") -> None:
    """A short list of findings; each item starts with a **bold headline**."""
    rows = "".join(f"<li>{_md_inline(t)}</li>" for t in items)
    with sheet():
        st.html(f'<div class="ph-t">{html.escape(title)}</div><ul class="fnd">{rows}</ul>')


# ---------------------------------------------------------------- deltas + states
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
