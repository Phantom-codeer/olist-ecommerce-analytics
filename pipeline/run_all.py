"""Run the whole pipeline with one command:

    python -m pipeline.run_all

    1. download   raw CSVs from Kaggle (skipped if already in data/raw/)
    2. build      DuckDB warehouse: staging tables -> star schema
    3. check      data quality tests (stops on any critical failure)
    4. analyse    12 business-question SQL files -> reports/results/*.csv
    5. export     Parquet files for the web app -> data/app/
"""
import sys
import time
from pathlib import Path

from pipeline import build_warehouse, export_app_data, quality_checks, run_analysis

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import download_data  # noqa: E402


def main() -> None:
    started = time.perf_counter()
    steps = [
        ("1/5 Download raw data", download_data.download),
        ("2/5 Build warehouse", build_warehouse.build),
        ("3/5 Data quality checks", quality_checks.run_checks),
        ("4/5 Business analyses", lambda: run_analysis.run_all(verbose=False)),
        ("5/5 Export app data", export_app_data.export),
    ]
    for title, step in steps:
        print(f"\n--- {title} ---")
        step()
    print(f"\nPipeline finished in {time.perf_counter() - started:.1f}s. "
          "Start the dashboard with:  streamlit run app/streamlit_app.py")


if __name__ == "__main__":
    main()
