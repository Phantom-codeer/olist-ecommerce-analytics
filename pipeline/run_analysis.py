"""Step 4: run every business question in sql/analysis/ and save the answers.

Each NN_name.sql file becomes reports/results/NN_name.csv, so the results can
be checked in git, opened in Excel, or quoted in the findings report.

Run on its own with:  python -m pipeline.run_analysis
"""
import pandas as pd

from pipeline import config
from pipeline.sql_runner import connect, render


def run_all(verbose: bool = True) -> dict[str, pd.DataFrame]:
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    results: dict[str, pd.DataFrame] = {}
    with connect(read_only=True) as con:
        for path in sorted(config.ANALYSIS_SQL_DIR.glob("*.sql")):
            df = con.execute(render(path.read_text(encoding="utf-8"))).df()
            df.to_csv(config.RESULTS_DIR / f"{path.stem}.csv", index=False)
            results[path.stem] = df
            if verbose:
                print(f"\n=== {path.stem}  ({len(df):,} rows) ===")
                with pd.option_context("display.width", 200, "display.max_columns", 20):
                    print(df.head(12).to_string(index=False))
    print(f"\nSaved {len(results)} result files to {config.RESULTS_DIR}")
    return results


if __name__ == "__main__":
    run_all()
