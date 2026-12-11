"""Tests for the warehouse built by the pipeline (python -m pipeline.run_all)."""
import duckdb
import pandas as pd
import pytest

from pipeline import config
from pipeline.quality_checks import run_checks

pytestmark = pytest.mark.skipif(not config.WAREHOUSE_PATH.exists(),
                                reason="warehouse not built: run python -m pipeline.run_all")


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(config.WAREHOUSE_PATH), read_only=True)
    yield connection
    connection.close()


def scalar(con, sql):
    return con.execute(sql).fetchone()[0]


def test_no_critical_data_quality_failures():
    report = run_checks(fail_on_error=False)
    assert (report["status"] != "FAIL").all(), report[report["status"] == "FAIL"]


def test_fact_tables_have_the_declared_grain(con):
    assert scalar(con, "SELECT count(*) - count(DISTINCT order_id) FROM core.fact_orders") == 0
    assert scalar(con, "SELECT count(*) - count(DISTINCT (order_id, order_item_id)) FROM core.fact_order_items") == 0


def test_order_keys_are_dense_integers(con):
    n, lo, hi = con.execute("SELECT count(*), min(order_key), max(order_key) FROM core.fact_orders").fetchone()
    assert (lo, hi) == (1, n)


def test_analysis_scope_respects_window(con):
    lo, hi = con.execute("SELECT min(purchase_date), max(purchase_date) FROM core.orders_in_scope").fetchone()
    assert lo >= config.ANALYSIS_START and hi <= config.ANALYSIS_END
    assert scalar(con, "SELECT count(*) FROM core.orders_in_scope WHERE NOT is_valid_order") == 0


def test_customer_sequence_starts_at_one_for_every_customer(con):
    assert scalar(con, """
        SELECT count(*) FROM (
            SELECT customer_unique_id, min(customer_order_seq) AS first_seq
            FROM core.fact_orders WHERE is_valid_order GROUP BY 1
        ) WHERE first_seq <> 1
    """) == 0


def test_late_flag_matches_delay_days(con):
    # is_late must be exactly "delivered after the promised calendar day"
    assert scalar(con, "SELECT count(*) FROM core.fact_orders WHERE is_delivered AND is_late <> (delay_days > 0)") == 0


def test_kpi_summary_matches_a_direct_calculation(con):
    kpi = pd.read_csv(config.RESULTS_DIR / "01_kpi_summary.csv").iloc[0]
    orders, gmv = con.execute("SELECT count(*), sum(order_value) FROM core.orders_in_scope").fetchone()
    assert kpi.orders == orders
    assert kpi.gmv_brl == pytest.approx(gmv, abs=0.01)


def test_rfm_segments_cover_every_customer_once(con):
    seg = pd.read_csv(config.RESULTS_DIR / "06_rfm_segments.csv")
    customers = scalar(con, "SELECT count(DISTINCT customer_unique_id) FROM core.orders_in_scope")
    assert seg.customers.sum() == customers
    assert seg.customer_share_pct.sum() == pytest.approx(100, abs=0.5)


def test_category_pareto_is_complete(con):
    pareto = pd.read_csv(config.RESULTS_DIR / "03_category_pareto.csv")
    assert pareto.cumulative_share_pct.iloc[-1] == pytest.approx(100, abs=0.01)
    assert pareto.gmv_brl.is_monotonic_decreasing
