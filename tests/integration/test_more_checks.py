import os
import shutil
import subprocess
from pathlib import Path

import pytest

from repotruth.engine import scan
from repotruth.models import Verdict
from tests.conftest import GOOD_PYPROJECT, GOOD_README, write


def verdicts(report, check_id: str) -> list[Verdict]:
    return [r.verdict for r in report.results if r.check_id == check_id]


def test_env_vars_and_code_examples(tmp_path: Path) -> None:
    write(
        tmp_path,
        "README.md",
        GOOD_README
        + """
Set `DEMO_MODE` before running. Also `DEMO_MISSING_FLAG` is documented.

```python
import demo
```
""",
    )
    write(tmp_path, "pyproject.toml", GOOD_PYPROJECT)
    write(tmp_path, "src/demo/__init__.py", '"""Demo."""\n')
    write(
        tmp_path,
        "src/demo/cli.py",
        "import os\n\n\ndef main() -> int:\n    print(os.environ.get('DEMO_MODE'))\n    return 0\n",
    )
    report = scan(tmp_path)
    assert verdicts(report, "docs.env_vars") == [Verdict.UNVERIFIED]
    assert verdicts(report, "docs.code_examples") == [Verdict.UNVERIFIED]


def test_thin_readme_and_no_workflows(tmp_path: Path) -> None:
    write(tmp_path, "README.md", "# demo\n\nShort.\n")
    write(tmp_path, "pyproject.toml", GOOD_PYPROJECT)
    report = scan(tmp_path)
    assert verdicts(report, "repo.readme") == [Verdict.UNVERIFIED]
    assert verdicts(report, "ci.workflows") == [Verdict.UNVERIFIED]
    assert verdicts(report, "compatibility.ci_python") == [Verdict.UNVERIFIED]
    assert verdicts(report, "docs.install_command") == [Verdict.UNVERIFIED]


def test_legacy_setup_cfg_project(tmp_path: Path) -> None:
    write(tmp_path, "README.md", GOOD_README)
    write(
        tmp_path,
        "setup.cfg",
        """
[metadata]
name = demo
version = 0.1.0
[options]
python_requires = >=3.11
[options.entry_points]
console_scripts =
    demo = demo.cli:main
""",
    )
    write(tmp_path, "src/demo/__init__.py", '"""Demo."""\n')
    write(tmp_path, "src/demo/cli.py", "def main() -> int:\n    return 0\n")
    report = scan(tmp_path)
    assert verdicts(report, "packaging.metadata") == [Verdict.VERIFIED]
    assert verdicts(report, "packaging.build_backend") == [Verdict.UNVERIFIED]


def test_git_commit_reported(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git unavailable")
    write(tmp_path, "README.md", GOOD_README)
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "PATH": os.environ.get("PATH", ""),
    }
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, env=env, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, env=env, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=tmp_path, env=env, check=True)
    report = scan(tmp_path)
    assert report.commit and len(report.commit) == 40
    assert verdicts(report, "repo.git") == [Verdict.VERIFIED]


def test_documented_program_without_script(tmp_path: Path) -> None:
    write(tmp_path, "README.md", GOOD_README)
    write(
        tmp_path,
        "pyproject.toml",
        GOOD_PYPROJECT.replace('[project.scripts]\ndemo = "demo.cli:main"\n', ""),
    )
    report = scan(tmp_path)
    assert verdicts(report, "cli.documented_program") == [Verdict.CONTRADICTED]
