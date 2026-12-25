"""Shared fixture builders: realistic temporary repositories."""

from __future__ import annotations

from pathlib import Path

import pytest

GOOD_README = """# demo

A demo project used in RepoTruth tests, with enough words to count as
substantive documentation for scanning purposes in every test case.
Requires Python 3.11–3.13. Runs on Linux, macOS and Windows.

## Installation

```bash
pip install demo
```

## Usage

```bash
demo --help
demo --verbose
```
"""

GOOD_PYPROJECT = """[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "demo"
version = "0.1.0"
requires-python = ">=3.11,<3.14"
dependencies = []

[project.scripts]
demo = "demo.cli:main"

[tool.hatch.build.targets.wheel]
packages = ["src/demo"]
"""

GOOD_CLI = '''"""Demo CLI."""

import argparse


def main() -> int:
    parser = argparse.ArgumentParser(prog="demo")
    parser.add_argument("--verbose", action="store_true")
    parser.parse_args()
    return 0
'''

GOOD_WORKFLOW = """name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ${{ matrix.os }}
    strategy:
      matrix:
        os: [ubuntu-latest, macos-latest, windows-latest]
        python-version: ["3.11", "3.12", "3.13"]
    steps:
      - uses: actions/checkout@v4
      - run: pip install .
      - run: pytest
      - run: python -m build
"""


def write(root: Path, rel: str, content: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def make_good_project(root: Path) -> Path:
    write(root, "README.md", GOOD_README)
    write(root, "pyproject.toml", GOOD_PYPROJECT)
    write(root, "src/demo/__init__.py", '"""Demo."""\n')
    write(root, "src/demo/cli.py", GOOD_CLI)
    write(root, "tests/test_demo.py", "def test_demo() -> None:\n    assert True\n")
    write(root, ".github/workflows/ci.yml", GOOD_WORKFLOW)
    return root


@pytest.fixture()
def good_project(tmp_path: Path) -> Path:
    return make_good_project(tmp_path / "demo")
