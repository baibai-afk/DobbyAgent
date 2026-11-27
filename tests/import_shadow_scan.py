"""Find local-import shadowing bugs: a name imported inside a function body
(makes it function-local) but *used* on a path where that import has not run.

This is a branch-aware "definitely bound" analysis: after an ``if`` without an
``else`` the names bound inside the branch are NOT considered bound, which is
exactly how ``loop.py`` broke (an ``empty_response`` message key referenced a
helper imported only on the non-subagent path).

Usage: python scratch_find_unbound.py <dir-or-file> ...
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path


class Scope:
    def __init__(self) -> None:
        self.problems: list[tuple[str, int, str]] = []


def _target_names(node: ast.AST) -> list[str]:
    names: list[str] = []
    if isinstance(node, ast.Name):
        names.append(node.id)
    elif isinstance(node, (ast.Tuple, ast.List)):
        for elt in node.elts:
            names.extend(_target_names(elt))
    elif isinstance(node, ast.Starred):
        names.extend(_target_names(node.value))
    return names


def _import_names(node: ast.AST) -> list[str]:
    out: list[str] = []
    if isinstance(node, ast.Import):
        for alias in node.names:
            out.append(alias.asname or alias.name.split(".")[0])
    elif isinstance(node, ast.ImportFrom):
        for alias in node.names:
            if alias.name == "*":
                continue
            out.append(alias.asname or alias.name)
    return out


def _param_names(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    a = node.args
    names = {arg.arg for arg in list(a.posonlyargs) + list(a.args) + list(a.kwonlyargs)}
    if a.vararg:
        names.add(a.vararg.arg)
    if a.kwarg:
        names.add(a.kwarg.arg)
    return names


class Analyzer:
    """Tracks names that are definitely bound at each point of a statement list."""

    def __init__(self, path: Path, func_name: str) -> None:
        self.path = path
        self.func_name = func_name
        self.problems: list[tuple[int, str]] = []

    def _check_loads(self, node: ast.AST, bound: set[str]) -> None:
        """Report Load uses of not-yet-bound names, ignoring nested scopes."""
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            inner = set(bound)
            for gen in node.generators:
                self._check_loads(gen.iter, inner)
                inner |= set(_target_names(gen.target))
                for cond in gen.ifs:
                    self._check_loads(cond, inner)
            for field in ("elt", "key", "value"):
                sub = getattr(node, field, None)
                if sub is not None:
                    self._check_loads(sub, inner)
            return
        if isinstance(node, ast.Lambda):
            inner = set(bound) | _param_names(node)
            self._check_loads(node.body, inner)
            return
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            if isinstance(child, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
                inner = set(bound)
                for gen in child.generators:
                    self._check_loads(gen.iter, inner)
                    # The target is bound before the `if` clauses are evaluated.
                    inner |= set(_target_names(gen.target))
                    for cond in gen.ifs:
                        self._check_loads(cond, inner)
                for field in ("elt", "key", "value"):
                    sub = getattr(child, field, None)
                    if sub is not None:
                        self._check_loads(sub, inner)
                continue
            if isinstance(child, ast.NamedExpr):
                # Walrus binds in the enclosing scope.
                self._check_loads(child.value, bound)
                continue
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):
                if child.id not in bound:
                    self.problems.append((child.lineno, child.id))
            self._check_loads(child, bound)

    TERMINAL = (ast.Return, ast.Raise, ast.Break, ast.Continue)

    def _falls_through(self, body: list[ast.stmt]) -> bool:
        """False when the block always exits (return/raise/break/continue)."""
        if not body:
            return True
        last = body[-1]
        if isinstance(last, self.TERMINAL):
            return False
        if isinstance(last, ast.If) and last.orelse:
            return not (
                not self._falls_through(last.body) and not self._falls_through(last.orelse)
            )
        if isinstance(last, (ast.Try,)) or last.__class__.__name__ == "TryStar":
            body_falls = self._falls_through(last.body)
            if last.orelse and not self._falls_through(last.orelse):
                body_falls = False
            if body_falls:
                return True
            return any(self._falls_through(h.body) for h in last.handlers)
        if isinstance(last, ast.With) or isinstance(last, ast.AsyncWith):
            return self._falls_through(last.body)
        return True

    def _merge(
        self,
        body_paths: list[tuple[bool, set[str]]],
        else_bound: set[str],
        has_else: bool,
        else_falls: bool,
    ) -> set[str]:
        paths: list[set[str]] = []
        for falls, bnd in body_paths:
            if falls:
                paths.append(bnd)
        if has_else:
            if else_falls:
                paths.append(else_bound)
        elif all(not f for f, _ in body_paths):
            pass  # no continuing path at all
        else:
            paths.append(else_bound)
        if not paths:
            merged = set(else_bound)
            for _f, bnd in body_paths:
                merged |= bnd
            return merged
        merged = set(paths[0])
        for extra in paths[1:]:
            merged &= extra
        return merged

    def walk(self, body: list[ast.stmt], bound: set[str]) -> set[str]:
        """Process statements in order; return the set definitely bound afterwards."""
        for stmt in body:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                bound = bound | set(_import_names(stmt))
                continue
            if isinstance(stmt, ast.Assign):
                self._check_loads(stmt.value, bound)
                for tgt in stmt.targets:
                    bound = bound | set(_target_names(tgt))
                continue
            if isinstance(stmt, ast.AnnAssign):
                if stmt.value is not None:
                    self._check_loads(stmt.value, bound)
                bound = bound | set(_target_names(stmt.target))
                continue
            if isinstance(stmt, ast.AugAssign):
                self._check_loads(stmt.value, bound)
                self._check_loads(stmt.target, bound)
                bound = bound | set(_target_names(stmt.target))
                continue
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                # Nested scope: analyze independently with the names visible now.
                inner = Analyzer(self.path, stmt.name)
                seed = set(bound)
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    seed = (seed - _locally_bound(stmt)) | _param_names(stmt) | {stmt.name}
                if stmt.body:
                    # Default values evaluate in the ENCLOSING scope.
                    for dflt in list(stmt.args.defaults if isinstance(stmt, ast.FunctionDef) else []):
                        self._check_loads(dflt, bound)
                inner.walk(stmt.body, seed)
                self.problems.extend(inner.problems)
                bound = bound | {stmt.name}
                continue
            if isinstance(stmt, ast.If):
                self._check_loads(stmt.test, bound)
                body_bound = self.walk(stmt.body, set(bound))
                else_bound = self.walk(stmt.orelse, set(bound)) if stmt.orelse else set(bound)
                bound = self._merge(
                    [(self._falls_through(stmt.body), body_bound)],
                    else_bound,
                    bool(stmt.orelse),
                    self._falls_through(stmt.orelse) if stmt.orelse else False,
                )
                continue
            if isinstance(stmt, (ast.For, ast.AsyncFor)):
                self._check_loads(stmt.iter, bound)
                bound = bound | set(_target_names(stmt.target))
                self.walk(stmt.body, set(bound))
                self.walk(stmt.orelse, set(bound))
                continue
            if isinstance(stmt, ast.While):
                self._check_loads(stmt.test, bound)
                self.walk(stmt.body, set(bound))
                continue
            if isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    self._check_loads(item.context_expr, bound)
                    if item.optional_vars is not None:
                        bound = bound | set(_target_names(item.optional_vars))
                bound = self.walk(stmt.body, bound)
                continue
            if isinstance(stmt, ast.Try) or stmt.__class__.__name__ == "TryStar":
                body_bound = self.walk(stmt.body, set(bound))
                body_falls = self._falls_through(stmt.body)
                handler_results = []
                for handler in stmt.handlers:
                    hb = set(bound)
                    if handler.name:
                        hb.add(handler.name)
                    handler_results.append(
                        (self._falls_through(handler.body), self.walk(handler.body, hb))
                    )
                if stmt.orelse:
                    else_bound = self.walk(stmt.orelse, set(bound))
                    else_falls = self._falls_through(stmt.orelse)
                else:
                    else_bound = body_bound
                    else_falls = body_falls
                # Paths that reach the statement after the try.
                paths: list[set[str]] = []
                if body_falls and else_falls:
                    paths.append(else_bound)
                for falls, hb in handler_results:
                    if falls:
                        paths.append(hb)
                if paths:
                    merged = set(paths[0])
                    for extra in paths[1:]:
                        merged &= extra
                    bound = merged
                else:  # unreachable code after the try — stay quiet
                    bound = body_bound | else_bound
                    for _falls, hb in handler_results:
                        bound |= hb
                self.walk(stmt.finalbody, set(bound))
                continue
            if isinstance(stmt, ast.Return):
                if stmt.value is not None:
                    self._check_loads(stmt.value, bound)
                continue
            if isinstance(stmt, (ast.Break, ast.Continue, ast.Pass, ast.Global, ast.Nonlocal)):
                continue
            if isinstance(stmt, ast.Raise):
                if stmt.exc is not None:
                    self._check_loads(stmt.exc, bound)
                continue
            self._check_loads(stmt, bound)
        return bound


def _locally_bound(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Names bound inside this function (excluding nested scopes).

    A local import or assignment makes a name function-local for the WHOLE
    function, which is what shadows a same-named module global.
    """
    names: set[str] = set()
    globals_declared: set[str] = set()
    stack: list[ast.AST] = list(node.body)
    while stack:
        cur = stack.pop()
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(cur.name)          # def makes the name local
            continue                     # but do not descend into it
        if isinstance(cur, ast.Lambda):
            continue
        if isinstance(cur, (ast.Import, ast.ImportFrom)):
            names |= set(_import_names(cur))
        elif isinstance(cur, ast.Name) and isinstance(cur.ctx, ast.Store):
            names.add(cur.id)
        elif isinstance(cur, ast.ExceptHandler) and cur.name:
            names.add(cur.name)
        elif isinstance(cur, ast.Global):
            globals_declared |= set(cur.names)
        elif isinstance(cur, ast.Nonlocal):
            globals_declared |= set(cur.names)
        stack.extend(ast.iter_child_nodes(cur))
    return names - globals_declared


def _module_bound(tree: ast.Module) -> set[str]:
    import builtins

    bound: set[str] = set(dir(builtins)) | {"__name__", "__file__", "__doc__", "__package__"}
    for stmt in tree.body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            bound |= set(_import_names(stmt))
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            for tgt in stmt.targets:
                bound |= set(_target_names(tgt))
        elif isinstance(stmt, ast.AnnAssign):
            bound |= set(_target_names(stmt.target))
    return bound


def check_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out: list[str] = []
    module_names = _module_bound(tree)

    def run(node: ast.FunctionDef | ast.AsyncFunctionDef, enclosing: set[str]) -> None:
        analyzer = Analyzer(path, node.name)
        visible = (set(enclosing) - _locally_bound(node)) | _param_names(node)
        analyzer.walk(node.body, visible)
        seen: set[tuple[int, str]] = set()
        for lineno, name in analyzer.problems:
            if (lineno, name) in seen:
                continue
            seen.add((lineno, name))
            out.append(
                f"{path}:{lineno} in {node.name}(): '{name}' may be unbound "
                f"(local import never ran on this path)"
            )

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            run(stmt, module_names)
        elif isinstance(stmt, ast.ClassDef):
            for sub in stmt.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    run(sub, module_names)
    return out
