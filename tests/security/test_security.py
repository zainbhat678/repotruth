import os
import sys
from pathlib import Path

import pytest

from repotruth.engine import scan
from repotruth.models import Verdict
from repotruth.reporters import render_html, render_json
from repotruth.security import is_within, redact, run_command, safe_read_text, sanitized_env
from tests.conftest import GOOD_README, write


def test_readme_commands_are_never_executed(tmp_path: Path) -> None:
    marker = tmp_path / "pwned.txt"
    write(
        tmp_path,
        "README.md",
        GOOD_README
        + f"""
```bash
touch {marker}
python -c "open(r'{marker}', 'w')"
```
""",
    )
    scan(tmp_path)
    assert not marker.exists()


def test_path_traversal_link_refused(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    write(root, "README.md", "# x\n\n[escape](../secret.txt) " + "word " * 40)
    write(tmp_path, "secret.txt", "secret")
    report = scan(root)
    link_results = [r for r in report.results if r.check_id == "docs.relative_links"]
    assert link_results[0].verdict is Verdict.CONTRADICTED
    assert "escapes" in link_results[0].message


def test_symlink_escaping_root_refused(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside = write(tmp_path, "outside.txt", "outside")
    link = root / "link.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    text, error = safe_read_text(link, root)
    assert text is None and error is not None
    assert not is_within(root, link)


def test_large_file_read_is_bounded(tmp_path: Path) -> None:
    path = write(tmp_path, "big.md", "x" * 5000)
    text, error = safe_read_text(path, tmp_path, max_bytes=1000)
    assert text is not None and len(text) == 1000
    assert error is not None and error.startswith("truncated")


def test_unreadable_and_missing_files(tmp_path: Path) -> None:
    text, error = safe_read_text(tmp_path / "missing.md", tmp_path)
    assert text is None and error is not None


def test_secret_redaction() -> None:
    assert "ghp_" not in redact("token ghp_" + "a" * 30)
    assert "[REDACTED]" in redact("api_key = hunter2hunter2")
    assert redact("ordinary text") == "ordinary text"


def test_malicious_markdown_escaped_in_html_and_redacted(tmp_path: Path) -> None:
    write(
        tmp_path,
        "README.md",
        "# <script>alert(1)</script>\n\n"
        + "word " * 40
        + "\n\n[click](<img src=x onerror=alert(1)>.md)\n"
        + "api_key = supersecretvalue123\n",
    )
    report = scan(tmp_path)
    page = render_html(report)
    assert "<script>alert(1)</script>" not in page
    assert "supersecretvalue123" not in page
    assert "supersecretvalue123" not in render_json(report)


def test_subprocess_timeout_and_no_shell(tmp_path: Path) -> None:
    code, output = run_command(
        [sys.executable, "-c", "import time; time.sleep(5)"], cwd=tmp_path, timeout=0.5
    )
    assert code is None and "timed out" in output
    # Shell metacharacters are inert arguments, not commands.
    code, output = run_command(
        [sys.executable, "-c", "import sys; print(sys.argv[1])", "; echo pwned"],
        cwd=tmp_path,
        timeout=10,
    )
    assert code == 0 and output.strip() == "; echo pwned"


def test_sanitized_env_drops_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MY_API_KEY", "secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    env = sanitized_env()
    assert "MY_API_KEY" not in env
    assert "AWS_SECRET_ACCESS_KEY" not in env
    assert "PATH" in env or os.name == "nt"


def test_internal_symlink_file_refused(tmp_path: Path) -> None:
    target = write(tmp_path, "real.txt", "real")
    link = tmp_path / "link.txt"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    text, error = safe_read_text(link, tmp_path)
    assert text is None and error is not None and "symlink" in error


def test_ansi_and_control_sequences_stripped() -> None:
    hostile = "\x1b[31mRED\x1b[0m \x1b]8;;https://evil.example\x07click\x1b]8;;\x07 \x07bell"
    cleaned = redact(hostile)
    assert "\x1b" not in cleaned and "\x07" not in cleaned
    assert "RED" in cleaned and "click" in cleaned
