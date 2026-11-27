from __future__ import annotations

from typing import Any


def format_client_context_block(ctx: dict[str, Any] | None) -> str | None:
    if not ctx:
        return None

    window_title = str(ctx.get("window_title") or ctx.get("windowTitle") or "").strip()
    process_name = str(ctx.get("process_name") or ctx.get("processName") or "").strip()
    if not window_title and not process_name:
        return None

    exe_path = str(ctx.get("exe_path") or ctx.get("exePath") or "").strip()
    app_label = str(ctx.get("app_label") or ctx.get("appLabel") or "").strip()
    open_file_hint = str(ctx.get("open_file_hint") or ctx.get("openFileHint") or "").strip()
    page_title_hint = str(ctx.get("page_title_hint") or ctx.get("pageTitleHint") or "").strip()

    lines = [
        "Desktop context (user enabled; current foreground window):",
    ]
    if app_label:
        lines.append(f"- Application: {app_label}")
    if process_name:
        app_part = f" ({app_label})" if app_label and app_label.lower() not in process_name.lower() else ""
        lines.append(f"- Process: {process_name}{app_part}")
    if exe_path:
        lines.append(f"- Executable: {exe_path}")
    if window_title:
        lines.append(f"- Window title: {window_title}")
    if open_file_hint:
        lines.append(f"- Likely open file: {open_file_hint}")
    if page_title_hint:
        lines.append(f"- Page title hint: {page_title_hint}")

    lines.append(
        "Use this to tailor answers to the user's current work. "
        "Do not quote this block verbatim unless helpful."
    )
    return "\n".join(lines)
