"""Smoke test: every page of the Streamlit app renders without an exception."""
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
    app.multiselect(key="f_states").set_value(["RJ"]).run()
    app.switch_page("views/sql_playground.py")
    app.run()
    app.switch_page("views/delivery.py")
    app.run()
    assert app.multiselect(key="f_states").value == ["RJ"]
    assert not app.exception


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
    app.number_input(key="az_cost_product_cost_pct").set_value(80.0)
    app.button(key="FormSubmitter:az_cost_form-Update profit").click().run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.session_state["az_costs_set"] is True
    assert app.session_state["az_costs"]["costs"].product_cost_pct == pytest.approx(0.8)
    app.session_state["az_tab"] = "To-do list"
    app.run()
    assert any(m.value.startswith(":") and "Profit" in m.value for m in app.markdown)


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
