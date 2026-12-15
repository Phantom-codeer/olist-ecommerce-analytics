"""Tests for the web app's SQL layer: filters, consistency with the pipeline, sandbox safety."""
from datetime import date

import duckdb
import pandas as pd
import pytest

from pipeline import config

pytestmark = pytest.mark.skipif(not (config.APP_DATA_DIR / "orders.parquet").exists(),
                                reason="app data not exported: run python -m pipeline.run_all")

from lib import notes  # noqa: E402
from lib import queries as q  # noqa: E402
from lib.db import run_user_sql  # noqa: E402
from lib.filters import Filters  # noqa: E402

DEFAULT = Filters(start=config.ANALYSIS_START, end=config.ANALYSIS_END)


def test_previous_period_is_the_same_length_and_adjacent():
    f = Filters(start=date(2018, 1, 1), end=date(2018, 6, 30))
    prev = f.previous_period()
    assert (prev.start, prev.end) == (date(2017, 7, 1), date(2017, 12, 31))
    assert prev.months == f.months == 6
    assert DEFAULT.previous_period().start == date(2015, 5, 1)  # 20 months back


def test_app_kpis_match_the_pipeline_report():
    report = pd.read_csv(config.RESULTS_DIR / "01_kpi_summary.csv").iloc[0]
    k = q.kpis(DEFAULT)
    assert k.orders == report.orders
    assert k.gmv == pytest.approx(report.gmv_brl, abs=0.01)
    assert k.customers == report.customers


def test_app_rfm_segments_match_the_pipeline_report():
    report = pd.read_csv(config.RESULTS_DIR / "06_rfm_segments.csv").set_index("segment")["customers"]
    app = q.rfm_customers(DEFAULT)["segment"].value_counts()
    assert app.sort_index().to_dict() == report.sort_index().to_dict()


def test_category_revenue_adds_up_without_double_counting():
    total = q.kpis(DEFAULT).gmv
    cats = q.categories(DEFAULT)
    assert cats.gmv.sum() == pytest.approx(total, rel=1e-9)
    # filtering to one category counts only that category's items, not whole baskets
    top = cats.iloc[0]
    only_top = q.kpis(Filters(DEFAULT.start, DEFAULT.end, categories=(top.category,)))
    assert only_top.gmv == pytest.approx(top.gmv, rel=1e-9)


def test_state_filter_partitions_orders():
    states = q.states(DEFAULT)
    assert states.orders.sum() == q.kpis(DEFAULT).orders
    sp = q.kpis(Filters(DEFAULT.start, DEFAULT.end, states=("SP",)))
    assert sp.orders == states.set_index("state").loc["SP", "orders"]


def test_empty_selection_returns_zero_orders():
    k = q.kpis(Filters(start=date(2016, 11, 1), end=date(2016, 11, 30)))  # no orders that month
    assert k.orders == 0


def test_delivery_buckets_show_late_orders_rated_lower():
    b = q.delivery_buckets(DEFAULT).set_index("bucket")
    assert b.loc["15+ days late", "avg_review"] < b.loc["8–14 days early", "avg_review"]


# ----------------------------------------------------------- SQL sandbox
def test_sandbox_runs_select():
    df, truncated = run_user_sql("SELECT count(*) AS n FROM orders")
    assert df.n.iloc[0] == q.kpis(Filters(date(2016, 1, 1), date(2018, 12, 31))).orders
    assert not truncated


def test_sandbox_truncates_large_results():
    df, truncated = run_user_sql("SELECT * FROM order_items")
    assert len(df) == 1_000 and truncated


@pytest.mark.parametrize("sql", [
    "DROP TABLE orders",
    "CREATE TABLE x AS SELECT 1",
    "INSERT INTO states VALUES ('XX', 'x', 'x', 0, 0)",
    "COPY orders TO 'leak.csv'",
    "SET enable_external_access = true",
    "SELECT 1; SELECT 2",
])
def test_sandbox_rejects_anything_but_one_select(sql):
    with pytest.raises((ValueError, duckdb.Error)):
        run_user_sql(sql)


def test_sandbox_cannot_read_local_files():
    with pytest.raises(duckdb.Error):
        run_user_sql("SELECT * FROM read_csv('pyproject.toml')")


def test_user_sql_renames_repeated_columns():
    df, _ = run_user_sql("SELECT * FROM orders o JOIN order_items i ON o.order_key = i.order_key LIMIT 5")
    assert len(df) == 5 and df.columns.is_unique and {"order_key", "order_key_2"} <= set(df.columns)
    df, _ = run_user_sql("SELECT 1 AS a, 2 AS a, 3 AS a_2, 4 AS a")
    assert list(df.columns)[0] == "a" and "a_2" in df.columns and df.columns.is_unique
    assert df.iloc[0].tolist() == [1, 2, 3, 4] and df["a_2"].iloc[0] == 3


def test_monthly_growth_skips_gaps():
    """No orders exist for Nov 2016, so December 2016 has no previous month to compare with."""
    m = q.monthly(Filters(start=date(2016, 9, 1), end=date(2017, 2, 28))).set_index("month")["gmv_mom_growth"]
    assert pd.isna(m[pd.Timestamp(2016, 12, 1)]) and pd.notna(m[pd.Timestamp(2017, 2, 1)])


def test_notes_follow_the_filter():
    bahia = Filters(DEFAULT.start, DEFAULT.end, states=("BA",))
    assert "Saturday is the quietest" in notes.shopping_times(q.weekday_hour(DEFAULT))
    assert "Sunday is the quietest" in notes.shopping_times(q.weekday_hour(bahia))
    assert "Nov 2017, Feb 2018 and Mar 2018" in notes.late_months(q.monthly(DEFAULT))
    assert "May 2018" in notes.late_months(q.monthly(bahia))
    assert "stay above 4" in notes.delivery_promise(q.delivery_summary(DEFAULT), q.delivery_buckets(DEFAULT))
    tiny = Filters(DEFAULT.start, DEFAULT.end, states=("BA",), categories=("Signaling and security",))
    assert "No order in this selection arrived late" in notes.delivery_promise(q.delivery_summary(tiny),
                                                                                q.delivery_buckets(tiny))
    assert "levelled off" in notes.black_friday(q.monthly(DEFAULT))
    assert "levelled off" not in notes.black_friday(q.monthly(bahia))


def test_plural():
    assert (notes.plural(1, "row"), notes.plural(0, "row"), notes.plural(1200, "row")) == ("1 row", "0 rows", "1,200 rows")
