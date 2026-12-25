"""GitHub Actions workflow inspection.

A deliberately small, deterministic YAML subset reader: it extracts
matrix values and run commands from typical workflows and flags grossly
malformed files. It is NOT a full YAML parser and says so in reports.
Existence of YAML never implies a workflow passed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .security import MAX_FILE_BYTES, safe_read_text

_PY_IN_MATRIX = re.compile(r"python-version\s*:\s*(.+)$")
_OS_IN_MATRIX = re.compile(r"\bos\s*:\s*(.+)$")
_RUN_RE = re.compile(r"^\s*-?\s*run\s*:\s*(.+)$")
_USES_RE = re.compile(r"^\s*-?\s*uses\s*:\s*(\S+)")
_VERSION_TOKEN = re.compile(r"['\"]?(\d+)\.(\d+)['\"]?")
_OS_TOKEN = re.compile(r"(ubuntu|windows|macos)[-\w.]*", re.I)


@dataclass
class WorkflowInfo:
    path: str
    python_versions: set[tuple[int, int]] = field(default_factory=set)
    operating_systems: set[str] = field(default_factory=set)
    run_commands: list[str] = field(default_factory=list)
    actions_used: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    truncated: bool = False
    truncation: str | None = None


def _matrix_values(rest: str, following: list[str]) -> str:
    """Inline list `[a, b]`, scalar, or block list on following lines."""
    rest = rest.strip()
    if rest and rest not in ("|", ">"):
        return rest
    collected = []
    for line in following:
        stripped = line.strip()
        if stripped.startswith("- "):
            collected.append(stripped[2:])
        elif stripped == "":
            continue
        else:
            break
    return ", ".join(collected)


def parse_workflow(path: Path, root: Path, max_bytes: int = MAX_FILE_BYTES) -> WorkflowInfo:
    rel = str(path.relative_to(root)) if path.is_relative_to(root) else path.name
    info = WorkflowInfo(path=rel)
    text, error = safe_read_text(path, root, max_bytes)
    if text is None:
        info.problems.append(error or "unreadable workflow")
        return info
    if error is not None and error.startswith("truncated:"):
        info.truncated = True
        info.truncation = error
    lines = text.splitlines()
    if "\t" in text:
        info.problems.append("contains tab characters (invalid YAML indentation)")
    if not any(re.match(r"^(on|true)\s*:", ln) for ln in lines):
        info.problems.append("no top-level 'on:' trigger found")
    if not any(re.match(r"^jobs\s*:", ln) for ln in lines):
        info.problems.append("no top-level 'jobs:' section found")
    for index, line in enumerate(lines):
        py = _PY_IN_MATRIX.search(line)
        if py:
            values = _matrix_values(py.group(1), lines[index + 1 : index + 12])
            for major, minor in _VERSION_TOKEN.findall(values):
                info.python_versions.add((int(major), int(minor)))
            # setup-python style single version also matches above
        os_match = _OS_IN_MATRIX.search(line)
        if os_match and "runs-on" not in line:
            values = _matrix_values(os_match.group(1), lines[index + 1 : index + 12])
            for token in _OS_TOKEN.findall(values):
                info.operating_systems.add(token.lower())
        if "runs-on:" in line:
            for token in _OS_TOKEN.findall(line):
                info.operating_systems.add(token.lower())
        run = _RUN_RE.match(line)
        if run:
            value = run.group(1).strip()
            if value in ("|", ">", "|-", ">-", "|+", ">+"):
                # Block scalar: following indented lines are the commands.
                base_indent = len(line) - len(line.lstrip())
                for follow in lines[index + 1 :]:
                    if follow.strip() == "":
                        continue
                    indent = len(follow) - len(follow.lstrip())
                    if indent <= base_indent:
                        break
                    info.run_commands.append(follow.strip())
            elif value:
                info.run_commands.append(value)
        uses = _USES_RE.match(line)
        if uses:
            info.actions_used.append(uses.group(1))
    return info


def runs_tests(workflows: list[WorkflowInfo]) -> bool:
    markers = (
        "pytest",
        "unittest",
        "tox",
        "nox",
        "coverage run",
        "npm test",
        "cargo test",
        "go test",
    )
    return any(any(m in cmd for m in markers) for wf in workflows for cmd in wf.run_commands)


def builds_package(workflows: list[WorkflowInfo]) -> bool:
    markers = (
        "python -m build",
        "pip install .",
        "twine",
        "uv build",
        "poetry build",
        "hatch build",
    )
    return any(any(m in cmd for m in markers) for wf in workflows for cmd in wf.run_commands)
