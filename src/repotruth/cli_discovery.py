"""Static CLI discovery for argparse / Click / Typer via the AST.

The scanned code is parsed, never imported or executed. Dynamically
generated interfaces cannot be fully discovered this way; callers must
report UNVERIFIED rather than guessing.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

from .security import iter_files, safe_read_text


@dataclass
class CliSurface:
    options: set[str] = field(default_factory=set)
    commands: set[str] = field(default_factory=set)
    frameworks: set[str] = field(default_factory=set)
    files_scanned: int = 0
    parse_failures: list[str] = field(default_factory=list)


def _string_constants(node: ast.AST) -> list[str]:
    return [
        n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]


def _scan_tree(tree: ast.AST, surface: CliSurface) -> None:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in {"argparse", "click", "typer"}:
                    surface.frameworks.add(root)
        elif isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            if root in {"argparse", "click", "typer"}:
                surface.frameworks.add(root)
        elif isinstance(node, ast.Call):
            func = node.func
            attr = (
                func.attr
                if isinstance(func, ast.Attribute)
                else (func.id if isinstance(func, ast.Name) else "")
            )
            if attr == "add_argument":
                for value in _string_constants(ast.Tuple(elts=list(node.args), ctx=ast.Load())):
                    if value.startswith("--"):
                        surface.options.add(value.split("=")[0])
            elif attr in {"option", "argument"}:  # click decorators
                for arg in node.args:
                    if (
                        isinstance(arg, ast.Constant)
                        and isinstance(arg.value, str)
                        and arg.value.startswith("--")
                    ):
                        surface.options.add(arg.value.split("=")[0])
            elif (
                attr in {"add_parser", "command"}
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                surface.commands.add(node.args[0].value)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                text = ast.dump(decorator)
                if "command" in text and ("typer" in text or "click" in text or "app" in text):
                    surface.commands.add(node.name.replace("_", "-"))


def discover_cli(root: Path, max_files: int = 400) -> CliSurface:
    surface = CliSurface()
    # argparse always provides -h/--help
    surface.options.add("--help")
    for path in iter_files(root, {".py"}, max_files=max_files):
        if "test" in path.name:
            continue
        text, error = safe_read_text(path, root)
        if text is None:
            surface.parse_failures.append(f"{path.name}: {error}")
            continue
        surface.files_scanned += 1
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            surface.parse_failures.append(f"{path.name}: syntax error line {exc.lineno}")
            continue
        _scan_tree(tree, surface)
    return surface
