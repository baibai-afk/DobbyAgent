from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SlashCommand:
    name: str
    paths: list[str]
    parse: bool = False


def parse_slash_command(text: str) -> SlashCommand | None:
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None
    parts = stripped.split()
    if not parts:
        return None
    name = parts[0].lower()
    if name == "/attachments":
        return SlashCommand(name="attachments", paths=[])
    if name != "/attach":
        return None
    parse = "--parse" in parts
    paths = [p for p in parts[1:] if p != "--parse"]
    return SlashCommand(name="attach", paths=paths, parse=parse)
