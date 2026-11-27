from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.file_snapshots import restore_snapshot, snapshot_before_write
from agent.ingest.parsers import is_document_path, parse_document
from agent.tools.base import Tool, ToolResult

MAX_FILE_BYTES = 100_000

READ_BEFORE_EDIT_HINT = (
    "WARNING: read_file was not called on this path in the current session. "
    "Read the file first to avoid wrong edits."
)


def _resolve_safe_path(path: str) -> Path:
    settings = get_settings()
    workspace = settings.resolve_workspace().resolve()
    target = (workspace / path).resolve()
    try:
        target.relative_to(workspace)
    except ValueError as exc:
        raise PermissionError(
            f"Path '{path}' is outside workspace root '{workspace}'"
        ) from exc
    return target


class ReadFileTool(Tool):
    name = "read_file"
    description = (
        "Read the contents of a file within the workspace. "
        "Text files return raw content; PDF/DOCX/XLSX use document parsers when "
        "pip install -e '.[docs]' is installed."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to the file"},
            },
            "required": ["path"],
        }

    def run(self, path: str, *, memory: Any = None, **_: Any) -> ToolResult:
        try:
            target = _resolve_safe_path(path)
            if not target.exists():
                return ToolResult(success=False, output=f"File not found: {path}")
            if not target.is_file():
                return ToolResult(success=False, output=f"Not a file: {path}")
            size = target.stat().st_size
            if size > MAX_FILE_BYTES and not is_document_path(target):
                return ToolResult(
                    success=False,
                    output=f"File too large ({size} bytes). Max {MAX_FILE_BYTES} bytes.",
                )
            if is_document_path(target):
                try:
                    result = parse_document(target)
                except (ValueError, RuntimeError) as exc:
                    return ToolResult(success=False, output=str(exc))
                header = f"[{result.format}]"
                if result.pages is not None:
                    header += f" pages={result.pages}"
                if result.truncated:
                    header += " (truncated)"
                if memory is not None and hasattr(memory, "mark_file_read"):
                    memory.mark_file_read(path)
                return ToolResult(success=True, output=f"{header}\n\n{result.text}")
            if size > MAX_FILE_BYTES:
                return ToolResult(
                    success=False,
                    output=f"File too large ({size} bytes). Max {MAX_FILE_BYTES} bytes.",
                )
            content = target.read_text(encoding="utf-8", errors="replace")
            if memory is not None and hasattr(memory, "mark_file_read"):
                memory.mark_file_read(path)
            return ToolResult(success=True, output=content)
        except PermissionError as exc:
            return ToolResult(success=False, output=str(exc))
        except OSError as exc:
            return ToolResult(success=False, output=f"Failed to read file: {exc}")


class WriteFileTool(Tool):
    name = "write_file"
    description = "Write content to a file within the workspace. Creates parent directories if needed."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to the file"},
                "content": {"type": "string", "description": "Content to write"},
            },
            "required": ["path", "content"],
        }

    def run(self, path: str, content: str, *, memory: Any = None, **_: Any) -> ToolResult:
        try:
            target = _resolve_safe_path(path)
            read_warning = ""
            if (
                target.exists()
                and target.is_file()
                and memory is not None
                and hasattr(memory, "file_was_read")
                and not memory.file_was_read(path)
            ):
                read_warning = READ_BEFORE_EDIT_HINT + "\n"
            target.parent.mkdir(parents=True, exist_ok=True)
            snapshot_before_write(memory, path, target)
            target.write_text(content, encoding="utf-8")
            if memory is not None and hasattr(memory, "mark_file_read"):
                memory.mark_file_read(path)
            return ToolResult(
                success=True,
                output=f"{read_warning}Wrote {len(content)} bytes to {path}",
            )
        except PermissionError as exc:
            return ToolResult(success=False, output=str(exc))
        except OSError as exc:
            return ToolResult(success=False, output=f"Failed to write file: {exc}")


class RevertFileTool(Tool):
    name = "revert_file"
    description = (
        "Undo the most recent write_file/edit_file on a file by restoring its "
        "pre-edit snapshot. Only works for edits made in the current session."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative path to the file to revert",
                },
            },
            "required": ["path"],
        }

    def run(self, path: str, *, memory: Any = None, **_: Any) -> ToolResult:
        try:
            target = _resolve_safe_path(path)
        except PermissionError as exc:
            return ToolResult(success=False, output=str(exc))
        ok, message = restore_snapshot(memory, path, target)
        return ToolResult(success=ok, output=message)


class ListDirectoryTool(Tool):
    name = "list_directory"
    description = "List files and directories within a workspace path."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative directory path (use '.' for workspace root)",
                    "default": ".",
                },
            },
            "required": [],
        }

    def run(self, path: str = ".", **_: Any) -> ToolResult:
        try:
            target = _resolve_safe_path(path)
            if not target.exists():
                return ToolResult(success=False, output=f"Directory not found: {path}")
            if not target.is_dir():
                return ToolResult(success=False, output=f"Not a directory: {path}")

            entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            lines: list[str] = []
            for entry in entries:
                kind = "dir" if entry.is_dir() else "file"
                lines.append(f"[{kind}] {entry.name}")
            if not lines:
                return ToolResult(success=True, output="(empty directory)")
            return ToolResult(success=True, output="\n".join(lines))
        except PermissionError as exc:
            return ToolResult(success=False, output=str(exc))
        except OSError as exc:
            return ToolResult(success=False, output=f"Failed to list directory: {exc}")
