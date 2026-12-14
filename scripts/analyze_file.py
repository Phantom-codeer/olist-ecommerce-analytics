"""Analyse an orders file from the command line (same engine as the app's "Check your store" page).

    python scripts/analyze_file.py my_orders.csv
    python scripts/analyze_file.py shopify_orders.csv --product-cost 40 --ads 50000
    python scripts/analyze_file.py my_orders.xlsx --market Other --currency USD --out report.xlsx

Shopify, Amazon, WooCommerce, Flipkart and Meesho exports are recognised from their column names.
Customer e-mails and phone numbers are replaced by codes (C00001, ...) before any analysis.
"""
import argparse
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from lib.analyzer import DataError, Settings, analyze, build_insights, excel_report, prepare, read_file  # noqa: E402
from lib.analyzer.money import money  # noqa: E402
from lib.analyzer.profit import default_costs, profit  # noqa: E402
from lib.analyzer.sources import adapt, detect_source, suggest  # noqa: E402


def main() -> None:
    # Windows consoles default to cp1252, which cannot print the rupee sign.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--market", default="India", choices=["India", "Other"])
    ap.add_argument("--currency", default="INR")
    ap.add_argument("--date-format", default="auto", choices=["auto", "day_first", "month_first", "year_first"])
    ap.add_argument("--product-cost", type=float, help="what your products cost you, as %% of the selling price; "
                                                         "adds profit sheets to the report")
    ap.add_argument("--ads", type=float, default=None, help="ad spend per month (with --product-cost)")
    ap.add_argument("--out", type=Path, help="Excel report path (default: <file>_report.xlsx)")
    args = ap.parse_args()
    try:
        raw = read_file(args.file.read_bytes(), args.file.name)
        source = detect_source(raw.columns)
        raw = adapt(raw, source)
        mapping, level = suggest(raw, source)
        prep = prepare(raw, mapping, Settings(args.market, args.currency, args.date_format, level))
    except DataError as exc:
        sys.exit(f"Error: {exc}")
    r = analyze(prep)
    pr = None
    if args.product_cost is not None:
        costs = replace(default_costs(args.currency, r.kpis["aov"]), product_cost_pct=args.product_cost / 100)
        if args.ads is not None:
            costs = replace(costs, ads_per_month=args.ads)
        pr = profit(prep, prep.lines, costs)
    items = build_insights(r, prep, pr)
    print(f"Recognised as: {source.name if source else 'a general orders spreadsheet'}")
    print(f"Columns matched: {mapping}")
    print(f"{len(prep.lines):,} rows, {int(r.kpis['orders']):,} orders, {r.start} to {r.end}, "
          f"net revenue {money(r.kpis['net_revenue'], args.currency)}")
    if pr is not None:
        print(f"Profit {money(pr.totals['profit'], args.currency)} ({pr.totals['margin']:.1%} of revenue)")
    print()
    for i in items:
        print(f"[{i.priority}] {i.title}\n    {i.finding}\n    -> {i.action}\n")
    out = args.out or args.file.with_name(f"{args.file.stem}_report.xlsx")
    out.write_bytes(excel_report(r, items, prep, args.file.name, pr))
    print(f"Excel report: {out}")


if __name__ == "__main__":
    main()
