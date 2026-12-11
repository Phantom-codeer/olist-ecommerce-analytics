"""Step 3: run the data quality checks in sql/03_quality_checks.sql.

Errors stop the pipeline; warnings are printed and saved to
reports/results/data_quality_report.csv.

Run on its own with:  python -m pipeline.quality_checks
"""
import re
from dataclasses import dataclass

import pandas as pd

from pipeline import config
from pipeline.sql_runner import connect, render

CHECK_HEADER = re.compile(r"^--\s*check:\s*(?P<name>[\w]+)\s*\|\s*(?P<severity>error|warn)\s*\|\s*(?P<description>.+)$")


@dataclass
class Check:
    name: str
    severity: str
    description: str
    sql: str


def load_checks() -> list[Check]:
    checks: list[Check] = []
    current: Check | None = None
    for line in (config.SQL_DIR / "03_quality_checks.sql").read_text(encoding="utf-8").splitlines():
        match = CHECK_HEADER.match(line.strip())
        if match:
            current = Check(sql="", **match.groupdict())
            checks.append(current)
        elif current is not None and not line.strip().startswith("--"):
            current.sql += line + "\n"
    return checks


def run_checks(fail_on_error: bool = True) -> pd.DataFrame:
    rows = []
    with connect(read_only=True) as con:
        for check in load_checks():
            failing = con.execute(render(check.sql)).fetchone()[0]
            status = "PASS" if failing == 0 else ("FAIL" if check.severity == "error" else "WARN")
            rows.append(
                {"check": check.name, "severity": check.severity, "status": status,
                 "failing_rows": failing, "description": check.description}
            )

    report = pd.DataFrame(rows)
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    report.to_csv(config.RESULTS_DIR / "data_quality_report.csv", index=False)

    print("Data quality checks")
    for row in report.itertuples():
        print(f"  [{row.status:<4}] {row.check:<36} {row.failing_rows:>8,}  {row.description}")

    failed = report[report.status == "FAIL"]
    if fail_on_error and not failed.empty:
        raise SystemExit(f"{len(failed)} data quality check(s) failed: {', '.join(failed.check)}")
    return report


if __name__ == "__main__":
    run_checks()
