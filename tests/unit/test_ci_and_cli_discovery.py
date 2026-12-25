from pathlib import Path

from repotruth.ci import builds_package, parse_workflow, runs_tests
from repotruth.cli_discovery import discover_cli
from tests.conftest import write


def test_parse_workflow_matrix_and_block_run(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        ".github/workflows/ci.yml",
        """name: CI
on: [push]
jobs:
  test:
    runs-on: ${{ matrix.os }}
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest]
        python-version: ["3.11", "3.12"]
    steps:
      - run: |
          pip install .
          pytest -q
          python -m build
""",
    )
    info = parse_workflow(path, tmp_path)
    assert info.python_versions == {(3, 11), (3, 12)}
    assert info.operating_systems == {"ubuntu", "windows"}
    assert runs_tests([info]) and builds_package([info])
    assert info.problems == []


def test_parse_workflow_block_matrix_and_problems(tmp_path: Path) -> None:
    path = write(tmp_path, ".github/workflows/bad.yml", "name: Bad\njobs:\n\ttest:\n")
    info = parse_workflow(path, tmp_path)
    assert any("tab" in p for p in info.problems)
    assert any("on:" in p for p in info.problems)


def test_discover_argparse_click_typer(tmp_path: Path) -> None:
    write(
        tmp_path,
        "a.py",
        """
import argparse
p = argparse.ArgumentParser()
p.add_argument("--verbose", action="store_true")
sub = p.add_subparsers()
sub.add_parser("scan")
""",
    )
    write(
        tmp_path,
        "b.py",
        """
import click
@click.command()
@click.option("--force", is_flag=True)
def go(force): pass
""",
    )
    write(
        tmp_path,
        "c.py",
        """
import typer
app = typer.Typer()
@app.command()
def hello(name: str = typer.Option("--name")): pass
""",
    )
    surface = discover_cli(tmp_path)
    assert {"argparse", "click", "typer"} <= surface.frameworks
    assert {"--verbose", "--force", "--help"} <= surface.options
    assert "scan" in surface.commands and "hello" in surface.commands


def test_discover_cli_syntax_error_recorded(tmp_path: Path) -> None:
    write(tmp_path, "broken.py", "def nope(:\n")
    surface = discover_cli(tmp_path)
    assert surface.parse_failures
