import json
from pathlib import Path

import pytest

from repotruth.cli import main
from tests.conftest import write


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["version"]) == 0
    assert "repotruth 0.1.0" in capsys.readouterr().out


def test_no_command_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2


def test_scan_good_project_exit_zero(
    good_project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["scan", str(good_project), "--strict"]) == 0
    assert "Consistency score" in capsys.readouterr().out


def test_strict_fails_on_contradiction(tmp_path: Path) -> None:
    write(tmp_path, "README.md", "# x\n\n[missing](nope.md) " + "word " * 40)
    assert main(["scan", str(tmp_path)]) == 0  # non-strict: report only
    assert main(["scan", str(tmp_path), "--strict"]) == 1


def test_invalid_path_and_category_exit_two(tmp_path: Path) -> None:
    assert main(["scan", str(tmp_path / "missing")]) == 2
    assert main(["scan", str(tmp_path), "--category", "nope"]) == 2


def test_json_output_file(good_project: Path, tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    assert main(["scan", str(good_project), "--format", "json", "--output", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["project"]["name"] == "demo"


def test_html_format(good_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", str(good_project), "--format", "html"]) == 0
    assert capsys.readouterr().out.startswith("<!DOCTYPE html>")


def test_category_flag(good_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", str(good_project), "--category", "packaging"]) == 0
    out = capsys.readouterr().out
    assert "PACKAGING" in out and "DOCS" not in out
