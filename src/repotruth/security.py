"""Safety primitives for scanning untrusted repositories.

Rules enforced here:
- bounded file reads (never load an unbounded file into memory)
- paths resolved inside the scan root; symlinked files are refused, and
  the final component is opened with O_NOFOLLOW where available so a
  symlink swapped in after validation cannot redirect the read
- secret-looking values redacted and terminal escape/control sequences
  stripped before repository-controlled text can reach a report
- subprocesses: no shell, timeouts that kill the whole process group,
  sanitised environment
"""

from __future__ import annotations

import contextlib
import os
import re
import signal
import stat
import subprocess
import sys
from pathlib import Path

MAX_FILE_BYTES = 1_000_000  # 1 MB per file is plenty for docs/config/source heads

_SECRET_PATTERNS = [
    re.compile(r"(?i)\b(api[_-]?key|secret|token|password|passwd|auth)\b\s*[:=]\s*\S+"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b.")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def redact(text: str) -> str:
    """Replace secret-looking values with a marker and strip terminal
    escape/control sequences, so repository-controlled text cannot inject
    ANSI codes into a terminal, log, or report. Applied to report text."""
    out = _CONTROL_RE.sub("", _ANSI_RE.sub("", text))
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub("[REDACTED]", out)
    return out


def is_within(root: Path, candidate: Path) -> bool:
    """True if candidate (after resolving symlinks) stays inside root."""
    try:
        candidate.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def safe_read_text(
    path: Path, root: Path, max_bytes: int = MAX_FILE_BYTES
) -> tuple[str | None, str | None]:
    """Read a text file bounded and contained.

    Returns (text, error). Exactly one is not None, except that an empty
    file returns ("", None). Truncation is reported in the error slot
    prefixed with "truncated:" while still returning the partial text;
    callers must not treat partial text as complete evidence.

    Symlinked files are refused outright. Validation-then-open is a
    classic race (swap the file for a symlink to /etc/passwd between the
    check and the open), so on POSIX the file is opened with O_NOFOLLOW,
    making the check atomic with the open for the final path component,
    and the size comes from fstat on the opened descriptor. A symlinked
    *directory* component swapped mid-scan remains a residual risk on all
    platforms; see docs/security.md.
    """
    if not is_within(root, path):
        return None, "path escapes scan root (symlink or traversal refused)"
    try:
        if stat.S_ISLNK(path.lstat().st_mode):
            return None, "symlinked file refused"
    except OSError as exc:
        return None, f"cannot stat file: {exc.strerror or exc}"
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        return None, f"cannot read file: {exc.strerror or exc}"
    try:
        size = os.fstat(fd).st_size
        chunks: list[bytes] = []
        remaining = max_bytes + 1
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
    except OSError as exc:
        return None, f"cannot read file: {exc.strerror or exc}"
    finally:
        os.close(fd)
    truncated = len(raw) > max_bytes or size > max_bytes
    text = raw[:max_bytes].decode("utf-8", errors="replace")
    if truncated:
        return text, f"truncated: file is {size} bytes, read first {max_bytes}"
    return text, None


def iter_files(
    root: Path,
    suffixes: set[str],
    max_files: int = 5000,
    skip_dirs: frozenset[str] = frozenset(
        {
            ".git",
            "__pycache__",
            ".venv",
            "venv",
            "node_modules",
            "dist",
            "build",
            ".tox",
            ".mypy_cache",
            ".pytest_cache",
            ".ruff_cache",
        }
    ),
) -> list[Path]:
    """Walk root deterministically, skipping VCS/venv/build noise and
    symlinked directories. Bounded so a huge tree cannot hang the scan."""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames if d not in skip_dirs and not (Path(dirpath) / d).is_symlink()
        )
        for name in sorted(filenames):
            if Path(name).suffix.lower() in suffixes:
                found.append(Path(dirpath) / name)
                if len(found) >= max_files:
                    return found
    return found


def sanitized_env() -> dict[str, str]:
    """Minimal environment for subprocesses: no API keys, no tokens."""
    keep = (
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "USERPROFILE",
        "PATHEXT",
    )
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["NO_COLOR"] = "1"
    return env


def run_command(argv: list[str], cwd: Path, timeout: float = 30.0) -> tuple[int | None, str]:
    """Run argv without a shell. Returns (exit_code, combined_output_tail).
    exit_code is None on timeout or launch failure. On timeout the whole
    process group is killed (POSIX), so grandchildren cannot outlive the
    scan holding files or network connections."""
    try:
        proc = subprocess.Popen(
            argv,
            cwd=str(cwd),
            env=sanitized_env(),
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=(sys.platform != "win32"),
        )
    except OSError as exc:
        return None, f"could not start: {exc.strerror or exc}"
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if sys.platform != "win32":
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                proc.kill()
        else:
            proc.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.communicate(timeout=5)
        return None, f"timed out after {timeout:.0f}s"
    output = redact((stdout or "") + (stderr or ""))
    return proc.returncode, output[-4000:]
