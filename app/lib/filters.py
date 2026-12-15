"""The filter bar shown at the top of every dashboard page, and the SQL that
applies it.

Filters persist when you switch pages: widget values are mirrored into
"_saved_*" keys and passed back as each widget's starting value, because
Streamlit forgets a widget's value once a page that doesn't draw it has run.
"""
from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date

import streamlit as st

from lib.db import query

DEFAULT_START, DEFAULT_END = "2017-01", "2018-08"  # the complete months (see README)


@dataclass(frozen=True)
class Filters:
    start: date                      # first day of the first month
    end: date                        # last day of the last month
    states: tuple[str, ...] = ()     # empty = all states
    categories: tuple[str, ...] = () # empty = all categories

    @property
    def months(self) -> int:
        return (self.end.year - self.start.year) * 12 + self.end.month - self.start.month + 1

    def previous_period(self) -> "Filters":
        """The same number of months immediately before this period."""
        total = self.start.year * 12 + self.start.month - 1 - self.months
        start = date(total // 12, total % 12 + 1, 1)
        end_total = self.start.year * 12 + self.start.month - 2
        end_year, end_month = end_total // 12, end_total % 12 + 1
        return replace(self, start=start, end=date(end_year, end_month, monthrange(end_year, end_month)[1]))


def _placeholders(values) -> str:
    return ", ".join("?" for _ in values)


def scoped_ctes(f: Filters) -> tuple[str, list]:
    """Two CTEs every dashboard query starts from:

    f_items  -> order items inside the filters
    f_orders -> orders that have at least one item inside the filters, with
                `gmv` = value of those items (so a category filter counts only
                that category's revenue, not the whole basket)
    """
    params: list = [f.start, f.end]
    conditions = ["o.purchase_date BETWEEN ? AND ?"]
    if f.states:
        conditions.append(f"o.customer_state IN ({_placeholders(f.states)})")
        params += list(f.states)
    if f.categories:
        conditions.append(f"i.category IN ({_placeholders(f.categories)})")
        params += list(f.categories)
    sql = f"""
    WITH f_items AS (
        SELECT i.*, o.purchase_ts, o.purchase_date, o.purchase_month,
               o.customer_unique_id, o.customer_state
        FROM order_items i
        JOIN orders o USING (order_key)
        WHERE {' AND '.join(conditions)}
    ),
    f_orders AS (
        SELECT o.*, x.gmv, x.items
        FROM orders o
        JOIN (SELECT order_key, sum(item_value) AS gmv, count(*) AS items
              FROM f_items GROUP BY order_key) x USING (order_key)
    )
    """
    return sql, params


# ------------------------------------------------------------------ widgets
@st.cache_data
def filter_options() -> dict:
    months = query("SELECT DISTINCT strftime(purchase_month, '%Y-%m') AS m FROM orders ORDER BY m")["m"].tolist()
    states = query("SELECT state, state_name FROM states ORDER BY state")
    categories = query(
        "SELECT category, sum(item_value) AS gmv FROM order_items GROUP BY category ORDER BY gmv DESC"
    )["category"].tolist()
    return {
        "months": months,
        "state_names": dict(zip(states.state, states.state_name)),
        "categories": categories,
    }


_DEFAULTS = {"f_months": (DEFAULT_START, DEFAULT_END), "f_states": [], "f_categories": []}


def widget_key(name: str) -> str:
    """Each reset gives the widgets new keys. Deleting the old state is not enough: the browser keeps showing
    its own copy of a widget whose key is unchanged, and sends the old choice back on the next page."""
    return f"{name}_{st.session_state.get('_filter_resets', 0)}"


def _save(name: str, key: str) -> None:
    st.session_state[f"_saved_{name}"] = st.session_state[key]


def _reset() -> None:
    for name, value in _DEFAULTS.items():
        st.session_state[f"_saved_{name}"] = value
    st.session_state["_filter_resets"] = st.session_state.get("_filter_resets", 0) + 1


def _month_label(m: str) -> str:
    return date(int(m[:4]), int(m[5:]), 1).strftime("%b %Y")


def filter_bar() -> Filters:
    opts = filter_options()
    for key, value in _DEFAULTS.items():
        st.session_state.setdefault(f"_saved_{key}", value)
    saved = {key: st.session_state[f"_saved_{key}"] for key in _DEFAULTS}
    keys = {name: widget_key(name) for name in _DEFAULTS}

    st.html('<div class="ph-t">Choose what to look at</div><div class="ph-n">Every page of the case study '
            'uses these choices. Narrow the months, states or product categories, or press <strong>Show '
            'everything</strong> to go back.</div>')
    c1, c2, c3, c4 = st.columns([2.3, 1.6, 1.8, 0.95], vertical_alignment="bottom")
    with c1:
        months = st.select_slider(
            "Months to include", options=opts["months"], value=tuple(saved["f_months"]), key=keys["f_months"],
            format_func=_month_label, on_change=_save, args=("f_months", keys["f_months"]),
            help="Jan 2017 – Aug 2018 are the complete months. 2016 and Sep 2018 hold only a handful of orders.",
        )
    with c2:
        states = st.multiselect(
            "Only customers in", options=list(opts["state_names"]), default=saved["f_states"],
            key=keys["f_states"],
            format_func=lambda s: f"{s} · {opts['state_names'][s]}", placeholder="All 27 states",
            on_change=_save, args=("f_states", keys["f_states"]),
        )
    with c3:
        categories = st.multiselect(
            "Only these categories", options=opts["categories"], default=saved["f_categories"],
            key=keys["f_categories"], placeholder="All categories", on_change=_save,
            args=("f_categories", keys["f_categories"]),
        )
    with c4:
        st.button("Show everything", on_click=_reset, width="stretch", help="Back to all months, states and "
                  "categories")

    start_m, end_m = months
    end_year, end_month = int(end_m[:4]), int(end_m[5:])
    return Filters(
        start=date(int(start_m[:4]), int(start_m[5:]), 1),
        end=date(end_year, end_month, monthrange(end_year, end_month)[1]),
        states=tuple(sorted(states)),
        categories=tuple(sorted(categories)),
    )


def scope(f: Filters) -> list[tuple[str, bool]]:
    """The active filters as short labels; True marks a filter narrowed from its default."""
    default_months = (f"{f.start:%Y-%m}", f"{f.end:%Y-%m}") == (DEFAULT_START, DEFAULT_END)
    names = filter_options()["state_names"]
    if not f.states:
        states = ("All states", False)
    elif len(f.states) <= 3:
        states = (", ".join(f.states), True)
    else:
        states = (f"{len(f.states)} states", True)
    if not f.categories:
        cats = ("All categories", False)
    elif len(f.categories) == 1:
        cats = (f.categories[0], True)
    else:
        cats = (f"{len(f.categories)} categories", True)
    if len(f.states) == 1:
        states = (names.get(f.states[0], f.states[0]), True)
    return [(f"{f.start:%b %Y} – {f.end:%b %Y}", not default_months), states, cats]


