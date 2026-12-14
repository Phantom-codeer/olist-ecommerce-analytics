"""Analyse any e-commerce orders file: match columns, clean, analyse with SQL,
and turn the results into ranked recommendations. No Streamlit imports here,
so the same engine runs in the app, in scripts/analyze_file.py and in tests.

    raw = read_file(data, "orders.csv")
    prep = prepare(raw, detect_mapping(list(raw.columns)), Settings(market="India", currency="INR"))
    results = analyze(prep)
    for item in build_insights(results, prep): print(item.priority, item.title)
"""
from .fields import FIELD_BY_KEY, FIELDS, detect_mapping
from .insights import Insight, build_insights, insights_frame
from .metrics import Results, analyze
from .prepare import DataError, Prepared, Settings, filter_lines, list_sheets, prepare, read_file
from .report import excel_report

__all__ = ["FIELDS", "FIELD_BY_KEY", "detect_mapping", "DataError", "Prepared", "Settings", "filter_lines",
           "list_sheets", "prepare", "read_file", "Results", "analyze", "Insight", "build_insights",
           "insights_frame", "excel_report"]
