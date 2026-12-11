"""Step 2: load the raw CSVs into DuckDB and build the star schema.

Run on its own with:  python -m pipeline.build_warehouse
"""
import time

from pipeline import config
from pipeline.sql_runner import connect, run_file


def check_raw_files() -> None:
    missing = [name for name in config.RAW_FILES if not (config.RAW_DIR / name).exists()]
    if missing:
        raise SystemExit(
            "Missing raw files in data/raw/: " + ", ".join(missing)
            + "\nRun `python scripts/download_data.py` first."
        )


def build() -> dict[str, int]:
    check_raw_files()
    started = time.perf_counter()
    with connect() as con:
        run_file(con, config.SQL_DIR / "01_staging.sql")
        run_file(con, config.SQL_DIR / "02_core_model.sql")
        tables = con.execute(
            """
            SELECT table_schema || '.' || table_name
            FROM information_schema.tables
            WHERE table_schema IN ('staging', 'core') AND table_type = 'BASE TABLE'
            ORDER BY 1
            """
        ).fetchall()
        counts = {name: con.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for (name,) in tables}

    print(f"Warehouse built in {time.perf_counter() - started:.1f}s -> {config.WAREHOUSE_PATH}")
    for name, rows in counts.items():
        print(f"  {name:<32} {rows:>10,} rows")
    return counts


if __name__ == "__main__":
    build()
