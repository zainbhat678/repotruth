"""Deterministic extraction of claims from Markdown documentation.

Nothing extracted here is ever executed. Commands are treated as claims
to compare against the implementation, not as instructions to run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)")
_FENCE_RE = re.compile(r"^```(\w*)\s*$")
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_ENV_RE = re.compile(r"\b([A-Z][A-Z0-9]{2,}(?:_[A-Z0-9]+)+)\b")
_PY_VERSION_RE = re.compile(r"\bPython\s+(\d+)\.(\d+)(?:\s*(?:\+|or later|and above))?", re.I)
_PY_RANGE_RE = re.compile(r"\bPython\s+(\d+)\.(\d+)\s*[-–—]\s*(\d+)\.(\d+)\b", re.I)
_INSTALL_RE = re.compile(
    r"\b(?:pip|pip3|uv pip|pipx)\s+install\s+([^\s`]+(?:\s+--?[a-z-]+(?:=[^\s]+)?)*)"
)
_PATH_LIKE_RE = re.compile(
    r"^(?:[\w.-]+/)+[\w.-]+$|^[\w.-]+\.(?:toml|cfg|ini|ya?ml|json|md|txt|py)$"
)
_EXTERNAL_PREFIXES = ("http://", "https://", "mailto:", "ftp://", "//", "#", "data:")


@dataclass(frozen=True)
class MdLink:
    target: str
    line: int
    is_image: bool
    text: str


@dataclass(frozen=True)
class CodeBlock:
    language: str
    lines: tuple[str, ...]
    start_line: int


def extract_links(text: str) -> list[MdLink]:
    links: list[MdLink] = []
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        if _FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in _LINK_RE.finditer(line):
            links.append(MdLink(match.group(3), number, match.group(1) == "!", match.group(2)))
    return links


def is_local_target(target: str) -> bool:
    return not target.lower().startswith(_EXTERNAL_PREFIXES)


def extract_code_blocks(text: str) -> list[CodeBlock]:
    blocks: list[CodeBlock] = []
    current: list[str] | None = None
    language = ""
    start = 0
    for number, line in enumerate(text.splitlines(), start=1):
        fence = _FENCE_RE.match(line.strip())
        if fence and current is None:
            current, language, start = [], fence.group(1).lower(), number
        elif fence and current is not None:
            blocks.append(CodeBlock(language, tuple(current), start))
            current = None
        elif current is not None:
            current.append(line)
    if current is not None:  # unterminated fence: still a block, honestly
        blocks.append(CodeBlock(language, tuple(current), start))
    return blocks


SHELL_LANGUAGES = {"", "bash", "sh", "shell", "console", "zsh", "powershell", "cmd"}


def shell_lines(blocks: list[CodeBlock]) -> list[tuple[str, int]]:
    """(command_line, approx_line) for shell-looking blocks. Claims only."""
    out: list[tuple[str, int]] = []
    for block in blocks:
        if block.language not in SHELL_LANGUAGES:
            continue
        for offset, raw in enumerate(block.lines):
            line = raw.strip()
            if line.startswith("$ "):
                line = line[2:].strip()
            if line and not line.startswith("#"):
                out.append((line, block.start_line + 1 + offset))
    return out


def extract_install_targets(text: str) -> list[tuple[str, int]]:
    """Package names/paths from documented `pip install ...` lines."""
    targets: list[tuple[str, int]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        for match in _INSTALL_RE.finditer(line):
            for token in match.group(1).split():
                if token.startswith("-"):
                    continue
                # strip extras / version pins: name[extra]==1.2 -> name
                name = re.split(r"[\[<>=!~;\s]", token)[0].strip("'\"")
                if name:
                    targets.append((name, number))
    return targets


def extract_python_versions(text: str) -> set[tuple[int, int]]:
    versions: set[tuple[int, int]] = set()
    for match in _PY_RANGE_RE.finditer(text):
        major, lo, hi = int(match.group(1)), int(match.group(2)), int(match.group(4))
        if int(match.group(3)) == major and lo <= hi <= lo + 20:
            versions.update((major, minor) for minor in range(lo, hi + 1))
    for match in _PY_VERSION_RE.finditer(text):
        versions.add((int(match.group(1)), int(match.group(2))))
    return versions


def extract_env_vars(text: str) -> dict[str, int]:
    """Documented SCREAMING_SNAKE names -> first line. Filtered to names
    that look like configuration, not prose acronyms."""
    found: dict[str, int] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        for match in _ENV_RE.finditer(line):
            name = match.group(1)
            if name.endswith(("_MD", "_PY", "_TOML")):
                continue
            found.setdefault(name, number)
    return found


def extract_referenced_paths(text: str) -> list[tuple[str, int]]:
    """Inline-code spans that look like repository paths."""
    paths: list[tuple[str, int]] = []
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        if _FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in _INLINE_CODE_RE.finditer(line):
            token = match.group(1).strip()
            if " " in token or token.startswith(("http", "-", "$")):
                continue
            if _PATH_LIKE_RE.match(token):
                paths.append((token, number))
    return paths


def documented_flags(commands: list[tuple[str, int]], program: str) -> dict[str, int]:
    """--flags documented on invocations of `program`."""
    flags: dict[str, int] = {}
    for line, number in commands:
        tokens = line.split()
        if not tokens or tokens[0] != program:
            continue
        for token in tokens[1:]:
            if token.startswith("--"):
                flags.setdefault(token.split("=")[0], number)
    return flags


def documented_invocations(commands: list[tuple[str, int]], program: str) -> list[tuple[str, int]]:
    return [(line, n) for line, n in commands if line.split()[:1] == [program]]
