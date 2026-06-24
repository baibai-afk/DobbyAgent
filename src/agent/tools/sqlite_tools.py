from __future__ import annotations

import sqlite3
from typing import Any

from agent.db.sqlite_runner import run_sql
from agent.tools.base import Tool, ToolResult


class QuerySqliteTool(Tool):
    name = "query_sqlite"
    description = (
        "Run a read-only SQL query (SELECT/WITH/EXPLAIN) against a SQLite file in the workspace."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to .db or .sqlite file"},
                "sql": {"type": "string", "description": "Single SELECT/WITH/EXPLAIN statement"},
            },
            "required": ["path", "sql"],
        }

    def run(self, path: str, sql: str, **_: Any) -> ToolResult:
        try:
            output = run_sql(path, sql, readonly=True)
        except (ValueError, FileNotFoundError, PermissionError, sqlite3.Error) as exc:
            return ToolResult(success=False, output=str(exc))
        return ToolResult(success=True, output=output)


class ExecuteSqliteTool(Tool):
    name = "execute_sqlite"
    description = (
        "Execute a write SQL statement (INSERT/UPDATE/DELETE/CREATE/etc.) "
        "against a workspace SQLite database. Requires approval."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to .db or .sqlite file"},
                "sql": {"type": "string", "description": "Single write SQL statement"},
            },
            "required": ["path", "sql"],
        }

    def run(self, path: str, sql: str, **_: Any) -> ToolResult:
        try:
            output = run_sql(path, sql, readonly=False)
        except (ValueError, FileNotFoundError, PermissionError, sqlite3.Error) as exc:
            return ToolResult(success=False, output=str(exc))
        return ToolResult(success=True, output=output)
