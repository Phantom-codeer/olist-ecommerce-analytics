"""Smoke test: every page of the Streamlit app renders without an exception."""
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from pipeline import config

pytestmark = pytest.mark.skipif(not (config.APP_DATA_DIR / "orders.parquet").exists(),
                                reason="app data not exported: run python -m pipeline.run_all")

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")
PAGES = ["analyze", "overview", "sales", "customers", "delivery", "sellers", "sql_playground", "about"]


@pytest.fixture(scope="module")
def app():
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    return at


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(app, page):
    app.switch_page(f"views/{page}.py")
    app.run()
    assert not app.exception, [e.value for e in app.exception]


def test_filters_survive_switching_pages(app):
    app.switch_page("views/overview.py")
    app.run()
    app.multiselect(key="f_states_0").set_value(["RJ"]).run()
    app.switch_page("views/sql_playground.py")
    app.run()
    app.switch_page("views/delivery.py")
    app.run()
    assert app.multiselect(key="f_states_0").value == ["RJ"]
    assert not app.exception


def _text(at) -> str:
    """Everything the page says, without the style sheets."""
    html = " ".join(str(h.value) for h in at.get("html"))
    return re.sub(r"<style.*?</style>", "", html, flags=re.S)


def _filter(at, months=("2017-01", "2018-08"), states=(), categories=()):
    """Set the filters on the page that is open, whatever keys the widgets have now."""
    def widget(kind, label):
        return next(w for w in at.get(kind) if w.label == label)

    widget("select_slider", "Months to include").set_value(months)
    widget("multiselect", "Only customers in").set_value(list(states))
    widget("multiselect", "Only these categories").set_value(list(categories))
    at.run()


def test_show_everything_rebuilds_the_filter_widgets():
    """The browser keeps its own copy of a widget, so a reset must give the widgets new keys."""
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    at.switch_page("views/overview.py")
    at.run()
    _filter(at, months=("2017-03", "2017-06"), states=["BA"], categories=["Auto"])
    next(b for b in at.button if b.label == "Show everything").click().run()
    assert at.multiselect(key="f_states_1").value == []
    assert at.multiselect(key="f_categories_1").value == []
    assert tuple(at.select_slider(key="f_months_1").value) == ("2017-01", "2018-08")
    at.switch_page("views/delivery.py")
    at.run()
    assert at.multiselect(key="f_states_1").value == []
    assert "All states" in _text(at)


@pytest.mark.parametrize("page", ["overview", "sales", "customers", "delivery", "sellers"])
def test_small_selections_show_no_nan(page):
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    at.switch_page(f"views/{page}.py")
    at.run()
    for chosen in (dict(states=["BA"], categories=["Security and services", "Signaling and security"]),
                   dict(months=("2016-09", "2016-09")), dict(months=("2016-12", "2016-12")),
                   dict(months=("2017-01", "2017-01")), dict(states=["RR"], categories=["Security and services"])):
        _filter(at, **chosen)
        assert not at.exception, (chosen, [e.value for e in at.exception])
        assert not re.search(r"(?<![\w-])(nan|inf|None|NaT)(?![\w-])", _text(at)), chosen


def test_sql_playground_runs_the_example(app):
    app.switch_page("views/sql_playground.py")
    app.run()
    app.button[0].click().run()
    assert not app.exception
    assert any("rows" in c.value for c in app.caption)


STORE_TABS = ["To-do list", "Summary", "Profit", "Compare months", "Products", "Customers", "Locations",
              "Payments & returns", "Delivery", "Download"]


def _no_warnings(at) -> list[str]:
    """Sections that failed are drawn as a warning; none should fail on the sample store."""
    return [w.value for w in at.warning if "couldn't be worked out" in w.value]


@pytest.mark.parametrize("tab", STORE_TABS)
def test_every_store_tab_renders_on_the_sample(app, tab):
    app.switch_page("views/analyze.py")
    app.run()
    app.session_state["az_tab"] = tab
    app.run()
    assert not app.exception, [e.value for e in app.exception]
    assert not _no_warnings(app)


def test_entering_costs_turns_on_profit_advice(app):
    app.switch_page("views/analyze.py")
    app.session_state["az_tab"] = "Profit"
    app.run()
    assert any("starting guesses" in n.value for n in app.get("html")) or app.expander
    app.number_input(key="az_cost_product_cost_pct_0").set_value(80.0)
    app.button(key="FormSubmitter:az_cost_form-Update profit").click().run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.session_state["az_costs_set"] is True
    assert app.session_state["az_costs"]["costs"].product_cost_pct == pytest.approx(0.8)
    app.session_state["az_tab"] = "To-do list"
    app.run()
    assert any(m.value.startswith(":") and "Profit" in m.value for m in app.markdown)


def test_going_back_to_the_starting_guesses_resets_the_fields():
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    at.switch_page("views/analyze.py")
    at.session_state["az_tab"] = "Profit"
    at.run()
    start = at.number_input(key="az_cost_product_cost_pct_0").value
    at.number_input(key="az_cost_product_cost_pct_0").set_value(80.0)
    at.button(key="FormSubmitter:az_cost_form-Update profit").click().run()
    at.button(key="az_cost_reset").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.number_input(key="az_cost_product_cost_pct_1").value == start
    assert "az_costs_set" not in at.session_state


def test_seller_panels_update_on_their_own(app):
    app.switch_page("views/sellers.py")
    app.run()
    app.slider(key="seller_min_orders").set_value(50).run()
    assert not app.exception, [e.value for e in app.exception]
    app.text_input(key="seller_search").input("SP").run()
    assert not app.exception, [e.value for e in app.exception]
    shown = app.dataframe[-1].value
    assert len(shown) > 0 and set(shown["seller_state"]) == {"SP"}
    app.toggle(key="seller_only_flagged").set_value(True).run()
    assert not app.exception
