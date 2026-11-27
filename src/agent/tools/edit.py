from __future__ import annotations

from typing import Any

from agent.file_snapshots import snapshot_before_write
from agent.tools.base import Tool, ToolResult
from agent.tools.file import READ_BEFORE_EDIT_HINT, _resolve_safe_path


class EditFileTool(Tool):
    name = "edit_file"
    description = (
        "Replace a unique string in a file. Prefer this over write_file for small edits. "
        "Always read_file the target file first."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to the file"},
                "old_string": {"type": "string", "description": "Text to replace"},
                "new_string": {"type": "string", "description": "Replacement text"},
                "replace_all": {
                    "type": "boolean",
                    "description": "Replace all occurrences",
                    "default": False,
                },
            },
            "required": ["path", "old_string", "new_string"],
        }

    def run(
        self,
        path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
        *,
        memory: Any = None,
        **_: Any,
    ) -> ToolResult:
        try:
            target = _resolve_safe_path(path)
            if not target.exists():
                return ToolResult(success=False, output=f"File not found: {path}")
            if not target.is_file():
                return ToolResult(success=False, output=f"Not a file: {path}")

            read_warning = ""
            if memory is not None and hasattr(memory, "file_was_read"):
                if not memory.file_was_read(path):
                    read_warning = READ_BEFORE_EDIT_HINT + "\n"

            content = target.read_text(encoding="utf-8")
            if old_string not in content:
                snippet = content[:200].replace("\n", "\\n")
                return ToolResult(
                    success=False,
                    output=(
                        f"old_string not found in {path}. "
                        f"File starts with: {snippet!r}"
                    ),
                )

            count = content.count(old_string)
            if not replace_all and count > 1:
                return ToolResult(
                    success=False,
                    output=(
                        f"old_string appears {count} times. "
                        "Provide more context or set replace_all=true."
                    ),
                )

            updated = content.replace(old_string, new_string, 1 if not replace_all else -1)
            snapshot_before_write(memory, path, target)
            target.write_text(updated, encoding="utf-8")
            if memory is not None and hasattr(memory, "mark_file_read"):
                memory.mark_file_read(path)
            replaced = count if replace_all else 1
            return ToolResult(
                success=True,
                output=f"{read_warning}Replaced {replaced} occurrence(s) in {path}",
            )
        except PermissionError as exc:
            return ToolResult(success=False, output=str(exc))
        except OSError as exc:
            return ToolResult(success=False, output=f"Failed to edit file: {exc}")
