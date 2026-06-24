from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from agent.tools.base import Tool, ToolResult
from agent.tools.file import _resolve_safe_path


class WriteSpreadsheetTool(Tool):
    name = "write_spreadsheet"
    description = "Write rows to a CSV or XLSX file in the workspace."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Destination .csv or .xlsx path"},
                "rows": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "List of row objects (keys become columns)",
                },
            },
            "required": ["path", "rows"],
        }

    def run(self, path: str, rows: list[dict[str, Any]], **_: Any) -> ToolResult:
        if not rows:
            return ToolResult(success=False, output="rows must not be empty")
        try:
            target = _resolve_safe_path(path)
        except PermissionError as exc:
            return ToolResult(success=False, output=str(exc))

        suffix = target.suffix.lower()
        target.parent.mkdir(parents=True, exist_ok=True)

        if suffix == ".csv":
            return _write_csv(target, rows)
        if suffix == ".xlsx":
            return _write_xlsx(target, rows)
        return ToolResult(success=False, output="path must end with .csv or .xlsx")


def _write_csv(target: Path, rows: list[dict[str, Any]]) -> ToolResult:
    headers = list(rows[0].keys())
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)
    return ToolResult(success=True, output=f"Wrote {len(rows)} rows to {target.name}")


def _write_xlsx(target: Path, rows: list[dict[str, Any]]) -> ToolResult:
    try:
        from openpyxl import Workbook
    except ImportError:
        return ToolResult(
            success=False,
            output="Install docs extra: pip install -e '.[docs]'",
        )

    headers = list(rows[0].keys())
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append([row.get(h, "") for h in headers])
    wb.save(target)
    return ToolResult(success=True, output=f"Wrote {len(rows)} rows to {target.name}")
