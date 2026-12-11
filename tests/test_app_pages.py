"""Smoke test: every page of the Streamlit app renders without an exception."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from pipeline import config

pytestmark = pytest.mark.skipif(not (config.APP_DATA_DIR / "orders.parquet").exists(),
                                reason="app data not exported: run python -m pipeline.run_all")

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")
PAGES = ["overview", "sales", "customers", "delivery", "sellers", "sql_playground", "about"]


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
