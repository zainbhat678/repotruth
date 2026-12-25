import json
from pathlib import Path

import pytest

from repotruth.engine import ScanError, scan
from repotruth.models import Verdict
from repotruth.reporters import render_html, render_json, render_terminal
from tests.conftest import GOOD_PYPROJECT, GOOD_README, write


def verdicts(report, check_id: str) -> list[Verdict]:
    return [r.verdict for r in report.results if r.check_id == check_id]


def test_good_project_has_no_contradictions(good_project: Path) -> None:
    report = scan(good_project)
    contradicted = [r for r in report.results if r.verdict is Verdict.CONTRADICTED]
    assert contradicted == [], [r.message for r in contradicted]
    assert report.score.score == 100.0
    # Build is honestly unverified without --verify-build.
    assert verdicts(report, "build.package_build") == [Verdict.UNVERIFIED]


def test_broken_claims_are_caught(tmp_path: Path) -> None:
    root = tmp_path / "broken"
    write(
        root,
        "README.md",
        """# demo

Documentation with enough words to be substantive for the scanner to
evaluate claims against the implementation in this test repository.
Requires Python 3.8. Runs on Windows. See [guide](docs/guide.md)
and ![logo](assets/logo.png). Config: `config/settings.toml`.

## Installation

```bash
pip install wrong-name
```

## Usage

```bash
demo --turbo-mode
```
""",
    )
    write(root, "pyproject.toml", GOOD_PYPROJECT)
    write(root, "src/demo/__init__.py", '"""Demo."""\n')
    write(
        root,
        "src/demo/cli.py",
        "import argparse\n\n\ndef main() -> int:\n"
        "    argparse.ArgumentParser().add_argument('--verbose')\n"
        "    return 0\n",
    )
    report = scan(root)
    assert Verdict.CONTRADICTED in verdicts(report, "docs.relative_links")
    assert Verdict.CONTRADICTED in verdicts(report, "docs.local_images")
    assert Verdict.CONTRADICTED in verdicts(report, "docs.referenced_paths")
    assert Verdict.CONTRADICTED in verdicts(report, "docs.install_command")
    assert Verdict.CONTRADICTED in verdicts(report, "cli.documented_options")
    assert Verdict.CONTRADICTED in verdicts(report, "compatibility.readme_python")
    assert Verdict.CONTRADICTED in verdicts(report, "tests.discovery")
    assert report.score.score is not None and report.score.score < 100


def test_missing_readme_and_empty_repo(tmp_path: Path) -> None:
    report = scan(tmp_path)
    assert verdicts(report, "repo.readme") == [Verdict.CONTRADICTED]
    assert verdicts(report, "packaging.metadata") == [Verdict.NOT_APPLICABLE]


def test_non_python_repo(tmp_path: Path) -> None:
    write(tmp_path, "README.md", GOOD_README)
    write(tmp_path, "package.json", '{"name": "js-demo", "version": "1.0.0"}')
    report = scan(tmp_path)
    assert report.metadata["kinds"] == ["javascript"]
    assert verdicts(report, "packaging.metadata") == [Verdict.NOT_APPLICABLE]


def test_invalid_pyproject_and_workflow(tmp_path: Path) -> None:
    write(tmp_path, "README.md", GOOD_README)
    write(tmp_path, "pyproject.toml", "[project\nbroken = ")
    write(tmp_path, ".github/workflows/ci.yml", "name: CI\njobs:\n\ttest:\n")
    report = scan(tmp_path)
    assert verdicts(report, "packaging.metadata") == [Verdict.CONTRADICTED]
    assert verdicts(report, "ci.workflows") == [Verdict.CONTRADICTED]


def test_ci_matrix_gap_is_unverified_not_contradicted(good_project: Path) -> None:
    write(
        good_project,
        ".github/workflows/ci.yml",
        """name: CI
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.12"]
    steps:
      - run: pytest
""",
    )
    report = scan(good_project)
    assert verdicts(report, "compatibility.ci_python") == [Verdict.UNVERIFIED]


def test_entry_point_to_missing_module(tmp_path: Path) -> None:
    write(tmp_path, "README.md", GOOD_README)
    write(tmp_path, "pyproject.toml", GOOD_PYPROJECT)
    report = scan(tmp_path)
    assert verdicts(report, "packaging.entry_points") == [Verdict.CONTRADICTED]


def test_category_filter_and_config(good_project: Path) -> None:
    report = scan(good_project, categories={"docs"})
    assert {r.category for r in report.results} == {"docs"}
    write(good_project, "repotruth.toml", 'exclude_checks = ["build.package_build"]\n')
    report = scan(good_project)
    assert verdicts(report, "build.package_build") == []


def test_invalid_config_raises(tmp_path: Path) -> None:
    write(tmp_path, "repotruth.toml", 'categories = ["nope"]\n')
    with pytest.raises(ScanError):
        scan(tmp_path)


def test_scan_missing_path_raises(tmp_path: Path) -> None:
    with pytest.raises(ScanError):
        scan(tmp_path / "does-not-exist")


def test_json_report_schema(good_project: Path) -> None:
    data = json.loads(render_json(scan(good_project)))
    assert data["schema_version"] == "1.0"
    assert data["tool"]["name"] == "repotruth"
    assert data["score"]["formula"]
    assert data["checks"] and "evidence" in data["checks"][0]
    assert "\033[" not in render_json(scan(good_project))


def test_terminal_and_html_reports(good_project: Path) -> None:
    report = scan(good_project)
    terminal = render_terminal(report, verbose=True)
    assert "Consistency score" in terminal and "UNVERIFIED" in terminal
    page = render_html(report)
    assert page.startswith("<!DOCTYPE html>") and "RepoTruth" in page
    assert "http://" not in page and "https://" not in page  # self-contained


def test_examples_in_repo() -> None:
    examples = Path(__file__).resolve().parents[2] / "examples"
    good = scan(examples / "good-project")
    assert not [r for r in good.results if r.verdict is Verdict.CONTRADICTED], [
        r.message for r in good.results if r.verdict is Verdict.CONTRADICTED
    ]
    broken = scan(examples / "broken-project")
    assert len([r for r in broken.results if r.verdict is Verdict.CONTRADICTED]) >= 5
