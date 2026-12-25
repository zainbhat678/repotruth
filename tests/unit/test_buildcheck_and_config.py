from pathlib import Path

import pytest

from repotruth import buildcheck
from repotruth.config import load_config
from repotruth.models import Verdict
from tests.conftest import write


def test_build_unverified_without_build_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(buildcheck, "run_command", lambda *a, **k: (1, "no module"))
    result = buildcheck.verify_build(tmp_path)
    assert result.verdict is Verdict.UNVERIFIED
    assert result.execution_status == "not_run"


def test_build_success_and_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def fake_run(argv, cwd, timeout=30.0):
        calls["n"] += 1
        if calls["n"] == 1:
            return 0, ""
        outdir = Path(argv[argv.index("--outdir") + 1])
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "demo-0.1.0-py3-none-any.whl").write_bytes(b"wheel")
        return 0, "built"

    monkeypatch.setattr(buildcheck, "run_command", fake_run)
    result = buildcheck.verify_build(tmp_path)
    assert result.verdict is Verdict.VERIFIED
    assert "whl" in result.message

    calls["n"] = 0

    def failing_run(argv, cwd, timeout=30.0):
        calls["n"] += 1
        return (0, "") if calls["n"] == 1 else (1, "error: boom")

    monkeypatch.setattr(buildcheck, "run_command", failing_run)
    result = buildcheck.verify_build(tmp_path)
    assert result.verdict is Verdict.CONTRADICTED


def test_build_environment_failure_is_unverified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = {"n": 0}

    def offline_run(argv, cwd, timeout=30.0):
        calls["n"] += 1
        if calls["n"] == 1:
            return 0, ""
        return 1, "ERROR: No matching distribution found for hatchling"

    monkeypatch.setattr(buildcheck, "run_command", offline_run)
    result = buildcheck.verify_build(tmp_path)
    assert result.verdict is Verdict.UNVERIFIED


def test_config_from_pyproject(tmp_path: Path) -> None:
    write(
        tmp_path,
        "pyproject.toml",
        """
[project]
name = "demo"
version = "0.1.0"
[tool.repotruth]
strict = true
categories = ["docs"]
""",
    )
    config = load_config(tmp_path)
    assert config.strict and config.categories == {"docs"}
    assert config.error is None


def test_config_standalone_wins_and_bad_toml(tmp_path: Path) -> None:
    write(tmp_path, "repotruth.toml", "strict = true\n")
    assert load_config(tmp_path).strict
    write(tmp_path, "repotruth.toml", "strict = [")
    assert load_config(tmp_path).error is not None
