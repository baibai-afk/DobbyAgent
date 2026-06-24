import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.tools.base import Tool, ToolRegistry, ToolResult
from agent.tools.validation import validate_tool_arguments


class SampleTool(Tool):
    name = "sample"
    description = "sample"

    def parameters_schema(self):
        return {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "count": {"type": "integer", "minimum": 1},
                "mode": {"type": "string", "enum": ["a", "b"]},
            },
            "required": ["name"],
        }

    def run(self, name: str, **_) -> ToolResult:
        return ToolResult(success=True, output=name)


class TestValidateToolArguments(unittest.TestCase):
    def test_valid_arguments(self) -> None:
        schema = SampleTool().parameters_schema()
        self.assertIsNone(validate_tool_arguments(schema, {"name": "x", "count": 2}))

    def test_missing_required(self) -> None:
        schema = SampleTool().parameters_schema()
        error = validate_tool_arguments(schema, {"count": 1})
        self.assertIsNotNone(error)
        self.assertIn("name", error or "")

    def test_wrong_type(self) -> None:
        schema = SampleTool().parameters_schema()
        error = validate_tool_arguments(schema, {"name": "x", "count": "two"})
        self.assertIsNotNone(error)

    def test_enum_violation(self) -> None:
        schema = SampleTool().parameters_schema()
        error = validate_tool_arguments(schema, {"name": "x", "mode": "z"})
        self.assertIsNotNone(error)


class TestRegistrySchemaValidation(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_validation_blocks_before_run(self) -> None:
        registry = ToolRegistry()
        tool = SampleTool()
        registry.register(tool)

        with patch("agent.config.get_settings") as mock_settings:
            mock_settings.return_value.tool_schema_validation = True
            result = registry.execute("sample", {"count": 1})

        self.assertFalse(result.success)
        self.assertIn("Schema validation", result.output)

    def test_validation_disabled_uses_type_error(self) -> None:
        registry = ToolRegistry()
        registry.register(SampleTool())

        with patch("agent.config.get_settings") as mock_settings:
            mock_settings.return_value.tool_schema_validation = False
            result = registry.execute("sample", {"count": 1})

        self.assertFalse(result.success)
        self.assertIn("Invalid arguments", result.output)


if __name__ == "__main__":
    unittest.main()
