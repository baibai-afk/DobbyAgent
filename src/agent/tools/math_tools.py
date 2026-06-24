from __future__ import annotations

import ast
import math
import operator
import statistics
from typing import Any

from agent.tools.base import Tool, ToolResult

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_FUNCTIONS = {
    "sqrt": math.sqrt,
    "pow": pow,
    "abs": abs,
    "round": round,
    "log": math.log,
    "log10": math.log10,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "pi": lambda: math.pi,
    "e": lambda: math.e,
}


class _SafeEvaluator(ast.NodeVisitor):
    def visit(self, node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return self.visit(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return node.value
            raise ValueError(f"Unsupported constant: {node.value!r}")
        if isinstance(node, ast.BinOp):
            op_type = type(node.op)
            if op_type not in _BIN_OPS:
                raise ValueError(f"Unsupported operator: {op_type.__name__}")
            left = self.visit(node.left)
            right = self.visit(node.right)
            return _BIN_OPS[op_type](left, right)
        if isinstance(node, ast.UnaryOp):
            op_type = type(node.op)
            if op_type not in _UNARY_OPS:
                raise ValueError(f"Unsupported unary operator: {op_type.__name__}")
            return _UNARY_OPS[op_type](self.visit(node.operand))
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("Only simple function calls are allowed")
            name = node.func.id
            if name not in _FUNCTIONS:
                raise ValueError(f"Function not allowed: {name}")
            if node.keywords:
                raise ValueError("Keyword arguments are not allowed")
            args = [self.visit(arg) for arg in node.args]
            fn = _FUNCTIONS[name]
            if name in {"pi", "e"}:
                if args:
                    raise ValueError(f"{name} takes no arguments")
                return fn()
            return fn(*args)
        raise ValueError(f"Unsupported expression node: {type(node).__name__}")


def safe_evaluate(expression: str) -> float:
    tree = ast.parse(expression.strip(), mode="eval")
    result = _SafeEvaluator().visit(tree)
    if not isinstance(result, (int, float)):
        raise ValueError("Expression did not evaluate to a number")
    return float(result)


class CalculateTool(Tool):
    name = "calculate"
    description = (
        "Evaluate a safe math expression (numbers, + - * / // % **, parentheses, "
        "sqrt, pow, abs, round, log, sin, cos, tan, pi, e)."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "expression": {"type": "string", "description": "Math expression to evaluate"},
            },
            "required": ["expression"],
        }

    def run(self, expression: str, **_: Any) -> ToolResult:
        try:
            value = safe_evaluate(expression)
        except (SyntaxError, ValueError) as exc:
            return ToolResult(success=False, output=str(exc))
        if value.is_integer():
            return ToolResult(success=True, output=str(int(value)))
        return ToolResult(success=True, output=str(value))


class CalculateStatsTool(Tool):
    name = "calculate_stats"
    description = "Compute mean, median, stdev, min, max, sum, and count for numeric values."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "values": {
                    "type": "array",
                    "items": {"type": "number"},
                    "description": "List of numbers",
                },
            },
            "required": ["values"],
        }

    def run(self, values: list[float], **_: Any) -> ToolResult:
        if not values:
            return ToolResult(success=False, output="values must not be empty")
        nums = [float(v) for v in values]
        lines = [
            f"count: {len(nums)}",
            f"sum: {sum(nums)}",
            f"mean: {statistics.fmean(nums)}",
            f"median: {statistics.median(nums)}",
            f"min: {min(nums)}",
            f"max: {max(nums)}",
        ]
        if len(nums) >= 2:
            lines.append(f"stdev: {statistics.stdev(nums)}")
        return ToolResult(success=True, output="\n".join(lines))
