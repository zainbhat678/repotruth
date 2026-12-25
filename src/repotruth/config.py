"""Optional configuration: [tool.repotruth] in pyproject.toml, or
repotruth.toml in the scanned root.

Supported keys:
    categories = ["docs", "packaging"]   # only run these categories
    exclude_checks = ["ci.workflows"]    # skip specific check ids
    strict = true                        # default strict mode
    max_file_bytes = 500000              # per-file read bound
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .security import MAX_FILE_BYTES, safe_read_text

KNOWN_CATEGORIES = {
    "repository",
    "docs",
    "packaging",
    "cli",
    "compatibility",
    "ci",
    "tests",
    "build",
}


@dataclass
class Config:
    categories: set[str] | None = None
    exclude_checks: set[str] = field(default_factory=set)
    strict: bool = False
    max_file_bytes: int = MAX_FILE_BYTES
    error: str | None = None


def load_config(root: Path) -> Config:
    config = Config()
    data: dict = {}
    standalone = root / "repotruth.toml"
    pyproject = root / "pyproject.toml"
    if standalone.is_file():
        text, error = safe_read_text(standalone, root)
        if text is None:
            config.error = f"repotruth.toml: {error}"
            return config
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            config.error = f"repotruth.toml is invalid TOML: {exc}"
            return config
    elif pyproject.is_file():
        text, _ = safe_read_text(pyproject, root)
        if text:
            try:
                parsed = tomllib.loads(text)
            except tomllib.TOMLDecodeError:
                parsed = {}  # packaging check reports the invalid TOML itself
            tool = parsed.get("tool", {}) if isinstance(parsed, dict) else {}
            if isinstance(tool, dict) and isinstance(tool.get("repotruth"), dict):
                data = tool["repotruth"]
    if not isinstance(data, dict) or not data:
        return config
    categories = data.get("categories")
    if isinstance(categories, list):
        chosen = {str(c) for c in categories}
        unknown = chosen - KNOWN_CATEGORIES
        if unknown:
            config.error = f"unknown categories in config: {sorted(unknown)}"
            return config
        config.categories = chosen
    excluded = data.get("exclude_checks")
    if isinstance(excluded, list):
        config.exclude_checks = {str(c) for c in excluded}
    if isinstance(data.get("strict"), bool):
        config.strict = data["strict"]
    max_bytes = data.get("max_file_bytes")
    if isinstance(max_bytes, int) and 1024 <= max_bytes <= 50_000_000:
        config.max_file_bytes = max_bytes
    return config
