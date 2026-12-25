from pathlib import Path

from repotruth.packaging import (
    normalize_name,
    parse_pyproject,
    parse_requirements,
    parse_setup_cfg,
    python_floor,
    python_versions_from_spec,
)
from tests.conftest import write


def test_normalize_name() -> None:
    assert normalize_name("My_Package.Name") == "my-package-name"


def test_parse_pyproject(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "pyproject.toml",
        """
[build-system]
build-backend = "hatchling.build"
[project]
name = "demo"
dynamic = ["version"]
requires-python = ">=3.11,<3.14"
dependencies = ["requests>=2"]
[project.optional-dependencies]
dev = ["pytest"]
[project.scripts]
demo = "demo.cli:main"
""",
    )
    meta = parse_pyproject(path, tmp_path)
    assert meta.name == "demo" and meta.dynamic_version
    assert meta.scripts == {"demo": "demo.cli:main"}
    assert meta.optional_dependencies == {"dev": ["pytest"]}
    assert meta.build_backend == "hatchling.build"


def test_parse_pyproject_invalid(tmp_path: Path) -> None:
    path = write(tmp_path, "pyproject.toml", "[project\nname = ")
    meta = parse_pyproject(path, tmp_path)
    assert meta.parse_error and "invalid TOML" in meta.parse_error


def test_parse_setup_cfg(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "setup.cfg",
        """
[metadata]
name = legacy
version = 1.0
[options]
python_requires = >=3.10
install_requires =
    requests
[options.entry_points]
console_scripts =
    legacy = legacy.cli:main
""",
    )
    meta = parse_setup_cfg(path, tmp_path)
    assert meta.name == "legacy" and meta.version == "1.0"
    assert meta.scripts == {"legacy": "legacy.cli:main"}
    assert meta.dependencies == ["requests"]


def test_parse_requirements(tmp_path: Path) -> None:
    path = write(tmp_path, "requirements.txt", "requests>=2  # http\n-r other.txt\n\nflask\n")
    assert parse_requirements(path, tmp_path) == ["requests>=2", "flask"]


def test_python_versions_from_spec() -> None:
    assert python_versions_from_spec(">=3.11,<3.14") == {(3, 11), (3, 12), (3, 13)}
    assert python_versions_from_spec(">=3.11") is None  # open-ended: unknown
    assert python_versions_from_spec(None) is None
    compatible = python_versions_from_spec("~=3.11")
    assert compatible is not None and (3, 11) in compatible
    assert all(v < (4, 0) for v in compatible)
    assert python_floor(">=3.11,<3.14") == (3, 11)
    assert python_floor(None) is None
