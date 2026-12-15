"""DuckDB connections for the web app.

The app loads the three Parquet files from data/app/ into an in-memory DuckDB
database once per server process, then answers every chart with SQL.
"""
import threading
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

APP_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "app"
TABLES = ("orders", "order_items", "states")


def _load_tables(con: duckdb.DuckDBPyConnection) -> None:
    missing = [t for t in TABLES if not (APP_DATA_DIR / f"{t}.parquet").exists()]
    if missing:
        raise FileNotFoundError(
            f"Missing app data: {missing}. Run `python -m pipeline.run_all` to build data/app/."
        )
    for table in TABLES:
        path = (APP_DATA_DIR / f"{table}.parquet").as_posix()
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet('{path}')")


@st.cache_resource(show_spinner="Loading 100k orders into DuckDB…")
def get_connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    _load_tables(con)
    return con


def query(sql: str, params: list | None = None) -> pd.DataFrame:
    """Run a parameterised query. Each call gets its own cursor, which keeps
    concurrent visitors of the web app from sharing one connection."""
    cursor = get_connection().cursor()
    try:
        return cursor.execute(sql, params or []).df()
    finally:
        cursor.close()


# ----------------------------------------------------------- SQL playground
@st.cache_resource(show_spinner=False)
def get_sandbox_connection() -> duckdb.DuckDBPyConnection:
    """A locked-down copy of the data for visitors' own SQL:
    no file or network access, settings frozen, limited memory and threads."""
    con = duckdb.connect(":memory:", config={"threads": 2, "memory_limit": "1GB"})
    _load_tables(con)
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def _unique_names(names: list[str]) -> list[str]:
    """Joins often return two columns with one name, which a table on screen can't show:
    order_key, order_key -> order_key, order_key_2"""
    taken, out = set(names), []
    for name in names:
        new, n = name, 2
        while new in out or (new != name and new in taken):
            new, n = f"{name}_{n}", n + 1
        out.append(new)
    return out


ALLOWED_STATEMENTS = {"SELECT", "EXPLAIN"}


def run_user_sql(sql: str, max_rows: int = 1_000, timeout_s: float = 15.0) -> tuple[pd.DataFrame, bool]:
    """Run one read-only statement typed by a visitor.
    Returns (rows, truncated). Raises ValueError for anything but SELECT."""
    con = get_sandbox_connection()
    statements = con.extract_statements(sql)
    if len(statements) != 1:
        raise ValueError("Run one statement at a time.")
    kind = statements[0].type.name
    if kind not in ALLOWED_STATEMENTS:
        raise ValueError(f"Only SELECT queries are allowed here (got {kind}).")

    cursor = con.cursor()
    timer = threading.Timer(timeout_s, cursor.interrupt)  # stop runaway queries
    timer.start()
    try:
        cursor.execute(sql)
        rows = cursor.fetchmany(max_rows + 1)
        columns = _unique_names([d[0] for d in cursor.description])
    finally:
        timer.cancel()
        cursor.close()
    frame = pd.DataFrame(rows[:max_rows], columns=columns)
    return frame, len(rows) > max_rows
