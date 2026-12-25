"""Repository discovery: what kind of project is this, and where are things?"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .security import run_command

README_NAMES = ("README.md", "README.rst", "README.txt", "README", "readme.md")
CI_DIRS = (".github/workflows", ".gitlab-ci.yml", ".circleci", "azure-pipelines.yml")


@dataclass
class RepoInfo:
    root: Path
    is_git: bool = False
    commit: str | None = None
    readme: Path | None = None
    docs_dir: Path | None = None
    pyproject: Path | None = None
    setup_py: Path | None = None
    setup_cfg: Path | None = None
    requirements: list[Path] = field(default_factory=list)
    package_json: Path | None = None
    workflows: list[Path] = field(default_factory=list)
    other_ci: list[str] = field(default_factory=list)
    test_dirs: list[Path] = field(default_factory=list)
    test_files: list[Path] = field(default_factory=list)

    @property
    def is_python(self) -> bool:
        return bool(self.pyproject or self.setup_py or self.setup_cfg or self.requirements)

    @property
    def project_name(self) -> str:
        return self.root.name or str(self.root)

    def kinds(self) -> list[str]:
        kinds = []
        if self.is_python:
            kinds.append("python")
        if self.package_json:
            kinds.append("javascript")
        if (self.root / "Cargo.toml").exists():
            kinds.append("rust")
        if (self.root / "go.mod").exists():
            kinds.append("go")
        return kinds or ["unknown"]


def _git_commit(root: Path) -> str | None:
    code, out = run_command(["git", "rev-parse", "HEAD"], cwd=root, timeout=10)
    if code == 0:
        commit = out.strip().splitlines()[0].strip() if out.strip() else ""
        return commit or None
    return None


def discover(root: Path) -> RepoInfo:
    root = root.resolve()
    info = RepoInfo(root=root)
    info.is_git = (root / ".git").exists()
    if info.is_git:
        info.commit = _git_commit(root)
    for name in README_NAMES:
        candidate = root / name
        if candidate.is_file():
            info.readme = candidate
            break
    for name in ("docs", "doc", "documentation"):
        if (root / name).is_dir():
            info.docs_dir = root / name
            break
    if (root / "pyproject.toml").is_file():
        info.pyproject = root / "pyproject.toml"
    if (root / "setup.py").is_file():
        info.setup_py = root / "setup.py"
    if (root / "setup.cfg").is_file():
        info.setup_cfg = root / "setup.cfg"
    info.requirements = sorted(p for p in root.glob("requirements*.txt") if p.is_file())
    if (root / "package.json").is_file():
        info.package_json = root / "package.json"
    workflow_dir = root / ".github" / "workflows"
    if workflow_dir.is_dir():
        info.workflows = sorted(
            p
            for p in workflow_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".yml", ".yaml"}
        )
    for rel in CI_DIRS[1:]:
        if (root / rel).exists():
            info.other_ci.append(rel)
    for name in ("tests", "test"):
        if (root / name).is_dir():
            info.test_dirs.append(root / name)
    seen: set[Path] = set()
    for base in info.test_dirs or [root]:
        pattern = "**/test_*.py" if base != root else "test_*.py"
        for path in sorted(base.glob(pattern)):
            if ".venv" not in path.parts and path not in seen:
                seen.add(path)
                info.test_files.append(path)
        pattern2 = "**/*_test.py" if base != root else "*_test.py"
        for path in sorted(base.glob(pattern2)):
            if ".venv" not in path.parts and path not in seen:
                seen.add(path)
                info.test_files.append(path)
    info.test_files = info.test_files[:500]
    return info
