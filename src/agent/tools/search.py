from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.tools.base import Tool, ToolResult
from agent.tools.file import MAX_FILE_BYTES, _resolve_safe_path

MAX_MATCH_LINES = 5


class SearchFilesTool(Tool):
    name = "search_files"
    description = (
        "Search files in the workspace by glob pattern and optional text content query."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Glob pattern, e.g. **/*.py",
                },
                "query": {
                    "type": "string",
                    "description": "Optional text to search inside files",
                },
                "path": {
                    "type": "string",
                    "description": "Directory to search under",
                    "default": ".",
                },
            },
            "required": ["pattern"],
        }

    def run(
        self,
        pattern: str,
        query: str | None = None,
        path: str = ".",
        **_: Any,
    ) -> ToolResult:
        try:
            base = _resolve_safe_path(path)
            if not base.is_dir():
                return ToolResult(success=False, output=f"Not a directory: {path}")

            workspace = _resolve_safe_path(".")
            matches: list[str] = []
            for candidate in base.glob(pattern):
                if not candidate.is_file():
                    continue
                try:
                    rel_path = str(candidate.relative_to(workspace))
                except ValueError:
                    rel_path = str(candidate)

                if candidate.stat().st_size > MAX_FILE_BYTES:
                    matches.append(f"{rel_path} (skipped: file too large)")
                    continue

                if not query:
                    matches.append(rel_path)
                    continue

                text = candidate.read_text(encoding="utf-8", errors="replace")
                hit_lines: list[str] = []
                for i, line in enumerate(text.splitlines(), start=1):
                    if query in line:
                        hit_lines.append(f"  L{i}: {line.strip()[:120]}")
                    if len(hit_lines) >= MAX_MATCH_LINES:
                        break
                if hit_lines:
                    matches.append(f"{rel_path}\n" + "\n".join(hit_lines))

            if not matches:
                return ToolResult(success=True, output="No matches found.")
            return ToolResult(success=True, output="\n\n".join(matches[:50]))
        except PermissionError as exc:
            return ToolResult(success=False, output=str(exc))
        except OSError as exc:
            return ToolResult(success=False, output=f"Search failed: {exc}")
