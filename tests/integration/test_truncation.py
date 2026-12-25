"""Regression tests: truncated input must never produce VERIFIED.

An oversized README/workflow is read partially (bounded reads). Checks
that depend on the unseen remainder must downgrade to UNVERIFIED with a
clear explanation, while CONTRADICTED findings from seen evidence stand.
"""

import re
from pathlib import Path

from repotruth.engine import scan
from repotruth.models import Verdict
from tests.conftest import GOOD_PYPROJECT, GOOD_README, GOOD_WORKFLOW, write

REPO_ROOT = Path(__file__).resolve().parents[2]


def _by_id(report, check_id: str):
    return [r for r in report.results if r.check_id == check_id]


def test_oversized_readme_downgrades_verified_to_unverified(tmp_path: Path) -> None:
    root = tmp_path / "demo"
    # Good claims first, then padding past the configured read bound; the
    # unseen tail could contain anything, so nothing README-based verifies.
    write(root, "README.md", GOOD_README + "\n" + "padding words here. " * 400)
    write(root, "pyproject.toml", GOOD_PYPROJECT)
    write(root, "src/demo/__init__.py", '"""Demo."""\n')
    write(
        root,
        "src/demo/cli.py",
        "import argparse\n\n\ndef main() -> int:\n"
        "    argparse.ArgumentParser().add_argument('--verbose')\n"
        "    return 0\n",
    )
    write(root, "tests/test_demo.py", "def test_demo() -> None:\n    assert True\n")
    write(root, ".github/workflows/ci.yml", GOOD_WORKFLOW)
    write(root, "repotruth.toml", "max_file_bytes = 1024\n")

    report = scan(root)
    readme_dependent = [
        r
        for r in report.results
        if r.check_id.startswith(("docs.", "cli."))
        or r.check_id in {"repo.readme", "compatibility.readme_python", "compatibility.ci_os"}
    ]
    assert readme_dependent, "expected README-dependent findings"
    for result in readme_dependent:
        assert result.verdict is not Verdict.VERIFIED, result
        assert result.verdict is not Verdict.NOT_APPLICABLE, result
    downgraded = [r for r in readme_dependent if "truncated" in r.explanation.lower()]
    assert downgraded, "downgraded findings must explain the truncation"
    assert report.metadata["truncated_inputs"]["readme"] is not None
    # Checks that do not depend on the README are unaffected.
    assert _by_id(report, "packaging.metadata")[0].verdict is Verdict.VERIFIED
    assert _by_id(report, "ci.runs_tests")[0].verdict is Verdict.VERIFIED


def test_oversized_workflow_downgrades_ci_checks(tmp_path: Path) -> None:
    root = tmp_path / "demo"
    write(root, "README.md", GOOD_README)
    write(root, "pyproject.toml", GOOD_PYPROJECT)
    write(root, "src/demo/__init__.py", '"""Demo."""\n')
    write(
        root,
        "src/demo/cli.py",
        "import argparse\n\n\ndef main() -> int:\n"
        "    argparse.ArgumentParser().add_argument('--verbose')\n"
        "    return 0\n",
    )
    write(root, "tests/test_demo.py", "def test_demo() -> None:\n    assert True\n")
    write(
        root, ".github/workflows/ci.yml", GOOD_WORKFLOW + "\n# " + "padding comment. " * 400 + "\n"
    )
    write(root, "repotruth.toml", "max_file_bytes = 1024\n")

    report = scan(root)
    for check_id in (
        "ci.workflows",
        "ci.runs_tests",
        "ci.builds_package",
        "compatibility.ci_python",
        "compatibility.ci_os",
    ):
        results = _by_id(report, check_id)
        assert results, check_id
        for result in results:
            assert result.verdict is not Verdict.VERIFIED, (check_id, result)
    explained = [r for r in report.results if "workflow file was truncated" in r.explanation]
    assert explained, "workflow truncation must be explained in findings"
    assert report.metadata["truncated_inputs"]["workflows"] is not None
    # README checks are unaffected by workflow truncation.
    assert _by_id(report, "docs.install_command")[0].verdict is Verdict.VERIFIED


def test_contradicted_finding_survives_truncation(tmp_path: Path) -> None:
    root = tmp_path / "demo"
    broken = GOOD_README.replace("pip install demo", "pip install wrong-name")
    write(root, "README.md", broken + "\n" + "padding words here. " * 400)
    write(root, "pyproject.toml", GOOD_PYPROJECT)
    write(root, "repotruth.toml", "max_file_bytes = 1024\n")
    report = scan(root)
    install = _by_id(report, "docs.install_command")
    assert install and install[0].verdict is Verdict.CONTRADICTED


def test_workflow_actions_pinned_to_commit_shas() -> None:
    workflows = [
        REPO_ROOT / ".github/workflows/ci.yml",
        REPO_ROOT / "examples/github-actions/repotruth.yml",
        REPO_ROOT / "examples/good-project/.github/workflows/ci.yml",
    ]
    uses_re = re.compile(r"uses:\s*(\S+)")
    sha_re = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")
    for workflow in workflows:
        text = workflow.read_text(encoding="utf-8")
        actions = uses_re.findall(text)
        assert actions, workflow
        for action in actions:
            assert sha_re.match(action), f"{workflow}: unpinned action {action}"
    ci = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "permissions:\n  contents: read" in ci
    example = (REPO_ROOT / "examples/github-actions/repotruth.yml").read_text(encoding="utf-8")
    assert "permissions:\n  contents: read" in example
