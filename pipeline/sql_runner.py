"""Small helpers for running .sql files against DuckDB."""
from pathlib import Path

import duckdb

from pipeline import config


def render(sql: str) -> str:
    """Fill in the {placeholders} used inside the SQL files."""
    replacements = {
        "{raw_dir}": config.RAW_DIR.as_posix(),
        "{analysis_start}": config.ANALYSIS_START.isoformat(),
        "{analysis_end}": config.ANALYSIS_END.isoformat(),
    }
    for key, value in replacements.items():
        sql = sql.replace(key, value)
    return sql


def run_file(con: duckdb.DuckDBPyConnection, path: Path) -> None:
    """Run every statement in a SQL file."""
    con.execute(render(path.read_text(encoding="utf-8")))


def connect(read_only: bool = False) -> duckdb.DuckDBPyConnection:
    config.WAREHOUSE_DIR.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(config.WAREHOUSE_PATH), read_only=read_only)
