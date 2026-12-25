"""Python packaging metadata: pyproject.toml first, legacy best-effort."""

from __future__ import annotations

import configparser
import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .security import safe_read_text


@dataclass
class PackageMeta:
    name: str | None = None
    version: str | None = None
    requires_python: str | None = None
    dependencies: list[str] = field(default_factory=list)
    optional_dependencies: dict[str, list[str]] = field(default_factory=dict)
    scripts: dict[str, str] = field(default_factory=dict)
    build_backend: str | None = None
    source: str | None = None  # pyproject.toml | setup.cfg | setup.py
    parse_error: str | None = None
    dynamic_version: bool = False


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_pyproject(path: Path, root: Path) -> PackageMeta:
    meta = PackageMeta(source="pyproject.toml")
    text, error = safe_read_text(path, root)
    if text is None:
        meta.parse_error = error or "unreadable"
        return meta
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        meta.parse_error = f"invalid TOML: {exc}"
        return meta
    project = data.get("project", {})
    if isinstance(project, dict):
        meta.name = project.get("name")
        meta.version = project.get("version")
        meta.dynamic_version = "version" in (project.get("dynamic") or [])
        meta.requires_python = project.get("requires-python")
        deps = project.get("dependencies") or []
        meta.dependencies = [d for d in deps if isinstance(d, str)]
        optional = project.get("optional-dependencies") or {}
        if isinstance(optional, dict):
            meta.optional_dependencies = {
                str(k): [d for d in v if isinstance(d, str)]
                for k, v in optional.items()
                if isinstance(v, list)
            }
        scripts = project.get("scripts") or {}
        if isinstance(scripts, dict):
            meta.scripts = {str(k): str(v) for k, v in scripts.items()}
    build = data.get("build-system", {})
    if isinstance(build, dict):
        meta.build_backend = build.get("build-backend")
    # Poetry-style fallback
    poetry = data.get("tool", {}).get("poetry", {}) if isinstance(data.get("tool"), dict) else {}
    if isinstance(poetry, dict) and poetry:
        meta.name = meta.name or poetry.get("name")
        meta.version = meta.version or poetry.get("version")
        poetry_scripts = poetry.get("scripts") or {}
        if isinstance(poetry_scripts, dict):
            for key, value in poetry_scripts.items():
                meta.scripts.setdefault(str(key), str(value))
    return meta


def parse_setup_cfg(path: Path, root: Path) -> PackageMeta:
    meta = PackageMeta(source="setup.cfg")
    text, error = safe_read_text(path, root)
    if text is None:
        meta.parse_error = error or "unreadable"
        return meta
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error as exc:
        meta.parse_error = f"invalid setup.cfg: {exc}"
        return meta
    if parser.has_section("metadata"):
        meta.name = parser.get("metadata", "name", fallback=None)
        meta.version = parser.get("metadata", "version", fallback=None)
    if parser.has_section("options"):
        meta.requires_python = parser.get("options", "python_requires", fallback=None)
        raw = parser.get("options", "install_requires", fallback="") or ""
        meta.dependencies = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if parser.has_section("options.entry_points"):
        raw = parser.get("options.entry_points", "console_scripts", fallback="") or ""
        for line in raw.splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                meta.scripts[key.strip()] = value.strip()
    return meta


def parse_requirements(path: Path, root: Path) -> list[str]:
    text, _ = safe_read_text(path, root)
    if text is None:
        return []
    deps = []
    for line in text.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if stripped and not stripped.startswith("-"):
            deps.append(stripped)
    return deps


def parse_package_json(path: Path, root: Path) -> tuple[dict | None, str | None]:
    text, error = safe_read_text(path, root)
    if text is None:
        return None, error
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON: {exc}"
    return (data if isinstance(data, dict) else None), None


_VERSION_SPEC_RE = re.compile(r"(>=|<=|~=|==|>|<)\s*(\d+)\.(\d+)")


def python_versions_from_spec(spec: str | None) -> set[tuple[int, int]] | None:
    """Expand a requires-python spec like '>=3.11,<3.14' into concrete
    (major, minor) versions. None when it cannot be determined honestly
    (e.g. open-ended '>=3.11' has no upper bound)."""
    if not spec:
        return None
    lower: tuple[int, int] | None = None
    upper_exclusive: tuple[int, int] | None = None
    for op, major, minor in _VERSION_SPEC_RE.findall(spec):
        version = (int(major), int(minor))
        if op in (">=", "~=", "=="):
            lower = max(lower, version) if lower else version
            if op == "==":
                upper_exclusive = (version[0], version[1] + 1)
            if op == "~=":
                upper_exclusive = (version[0] + 1, 0)
        elif op == ">":
            lower = (
                max(lower, (version[0], version[1] + 1)) if lower else (version[0], version[1] + 1)
            )
        elif op == "<":
            upper_exclusive = version
        elif op == "<=":
            upper_exclusive = (version[0], version[1] + 1)
    if lower is None or upper_exclusive is None:
        return None
    versions: set[tuple[int, int]] = set()
    major, minor = lower
    while (major, minor) < upper_exclusive and len(versions) < 30:
        versions.add((major, minor))
        minor += 1
        if minor > 30:
            major, minor = major + 1, 0
    return versions or None


def python_floor(spec: str | None) -> tuple[int, int] | None:
    if not spec:
        return None
    floors = [
        (int(a), int(b)) for op, a, b in _VERSION_SPEC_RE.findall(spec) if op in (">=", "~=", "==")
    ]
    return max(floors) if floors else None
