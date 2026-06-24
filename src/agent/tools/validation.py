from __future__ import annotations

from typing import Any


def validate_tool_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> str | None:
    try:
        from jsonschema import Draft202012Validator
        from jsonschema.exceptions import ValidationError
    except ImportError:
        return "jsonschema is not installed"

    wrapped = {"type": "object", **{k: v for k, v in schema.items() if k != "type"}}
    if "type" not in wrapped:
        wrapped["type"] = "object"

    validator = Draft202012Validator(wrapped)
    try:
        validator.validate(arguments)
    except ValidationError as exc:
        path = ".".join(str(p) for p in exc.absolute_path) if exc.absolute_path else "root"
        return f"{path}: {exc.message}"
    return None
