import csv
import io
import json

from src.common.report_export import (
    escape_csv_formula,
    export_report_csv,
    export_report_json,
)


def read_csv(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_csv_export_escapes_common_formula_prefixes():
    rows = [
        {"name": "equals", "value": "=2+3"},
        {"name": "plus", "value": "+cmd"},
        {"name": "minus", "value": "-10"},
        {"name": "at", "value": "@SUM(A1:A2)"},
        {"name": "tab", "value": "\t=cmd"},
        {"name": "carriage-return", "value": "\r=cmd"},
        {"name": "newline", "value": "\n=cmd"},
    ]

    exported = read_csv(export_report_csv(rows, fields=["name", "value"]))

    assert [row["name"] for row in exported] == [row["name"] for row in rows]
    assert [row["value"] for row in exported] == [
        "'=2+3",
        "'+cmd",
        "'-10",
        "'@SUM(A1:A2)",
        "'\t=cmd",
        "'\r=cmd",
        "'\n=cmd",
    ]


def test_csv_export_preserves_safe_values_and_non_strings():
    rows = [
        {"name": "safe", "value": "plain text", "count": 3},
        {"name": "empty", "value": "", "count": 0},
        {"name": "none", "value": None, "count": 1},
    ]

    exported = read_csv(
        export_report_csv(rows, fields=["name", "value", "count"])
    )

    assert exported == [
        {"name": "safe", "value": "plain text", "count": "3"},
        {"name": "empty", "value": "", "count": "0"},
        {"name": "none", "value": "", "count": "1"},
    ]


def test_json_export_preserves_original_values():
    rows = [
        {"name": "formula", "value": "=2+3"},
        {"name": "tab", "value": "\t=cmd"},
        {"name": "safe", "value": "plain text"},
    ]

    assert json.loads(export_report_json(rows)) == rows


def test_csv_escaping_does_not_mutate_input_rows():
    rows = [{"value": "=2+3"}]

    assert escape_csv_formula(rows[0]["value"]) == "'=2+3"
    assert read_csv(export_report_csv(rows))[0]["value"] == "'=2+3"
    assert rows == [{"value": "=2+3"}]
