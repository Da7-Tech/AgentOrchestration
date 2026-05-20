"""Helpers for exporting report rows to spreadsheet-safe CSV or JSON."""

import csv
import io
import json
from typing import Any, Iterable, List, Mapping, Optional, Sequence


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def escape_csv_formula(value: Any) -> Any:
    """Neutralize values that spreadsheet tools may evaluate as formulas."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def _fieldnames(
    rows: Sequence[Mapping[str, Any]],
    fields: Optional[Iterable[str]],
) -> List[str]:
    if fields is not None:
        return list(fields)

    names: List[str] = []
    seen = set()
    for row in rows:
        for key in row:
            if key not in seen:
                names.append(key)
                seen.add(key)
    return names


def export_report_csv(
    rows: Sequence[Mapping[str, Any]],
    fields: Optional[Iterable[str]] = None,
) -> str:
    """Serialize rows for spreadsheet downloads."""
    fieldnames = _fieldnames(rows, fields)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()

    for row in rows:
        writer.writerow({
            field: escape_csv_formula(row.get(field, ""))
            for field in fieldnames
        })

    return output.getvalue()


def export_report_json(rows: Sequence[Mapping[str, Any]]) -> str:
    """Serialize rows without changing field values."""
    return json.dumps(list(rows), ensure_ascii=False, separators=(",", ":"))
