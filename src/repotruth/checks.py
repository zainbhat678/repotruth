"""Verification checks. Each returns structured, evidence-backed results.

Verdict discipline:
- VERIFIED only when evidence positively supports the claim.
- CONTRADICTED only when evidence conflicts with the claim.
- UNVERIFIED when static analysis cannot decide (never a soft pass).
- NOT_APPLICABLE when the check does not apply to this repository.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import extractors
from .ci import WorkflowInfo, builds_package, runs_tests
from .cli_discovery import CliSurface
from .discovery import RepoInfo
from .models import CheckResult, Evidence, Severity, Verdict
from .packaging import PackageMeta, normalize_name, python_floor, python_versions_from_spec
from .security import is_within, iter_files, safe_read_text

KNOWN_PROGRAMS = {
    "pip",
    "pip3",
    "pipx",
    "python",
    "python3",
    "py",
    "git",
    "cd",
    "ls",
    "mkdir",
    "rm",
    "cp",
    "mv",
    "echo",
    "export",
    "source",
    "uv",
    "poetry",
    "hatch",
    "npm",
    "npx",
    "yarn",
    "pnpm",
    "node",
    "cargo",
    "go",
    "make",
    "docker",
    "curl",
    "wget",
    "pytest",
    "ruff",
    "mypy",
    "twine",
    "build",
    "pre-commit",
    "coverage",
    "tox",
    "nox",
    "brew",
    "apt",
    "sudo",
    "chmod",
    "tar",
    "unzip",
    "zip",
    "cat",
    "open",
    "code",
    "virtualenv",
    "activate",
}
ROOT_FILES = {
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "package.json",
    "Dockerfile",
    "Makefile",
    "LICENSE",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
}


README_DEPENDENT_CHECKS = frozenset(
    {
        "repo.readme",
        "docs.relative_links",
        "docs.local_images",
        "docs.referenced_paths",
        "docs.install_command",
        "docs.env_vars",
        "docs.code_examples",
        "cli.documented_program",
        "cli.documented_options",
        "compatibility.readme_python",
        "compatibility.ci_os",
    }
)
WORKFLOW_DEPENDENT_CHECKS = frozenset(
    {
        "ci.workflows",
        "ci.runs_tests",
        "ci.builds_package",
        "compatibility.ci_python",
        "compatibility.ci_os",
    }
)


@dataclass
class Context:
    info: RepoInfo
    readme_text: str
    meta: PackageMeta | None
    workflows: list[WorkflowInfo]
    cli: CliSurface
    max_file_bytes: int
    readme_truncated: bool = False
    readme_truncation: str | None = None

    @property
    def workflows_truncated(self) -> bool:
        return any(wf.truncated for wf in self.workflows)

    @property
    def workflow_truncation(self) -> str | None:
        details = [f"{wf.path}: {wf.truncation}" for wf in self.workflows if wf.truncated]
        return "; ".join(details) or None

    @property
    def root(self) -> Path:
        return self.info.root

    @property
    def readme_rel(self) -> str:
        if self.info.readme:
            return str(self.info.readme.relative_to(self.root))
        return "README.md"


def _r(
    check_id: str,
    title: str,
    category: str,
    verdict: Verdict,
    severity: Severity,
    message: str,
    explanation: str = "",
    evidence: tuple[Evidence, ...] = (),
    file_path: str | None = None,
    line_number: int | None = None,
    recommendation: str = "",
    execution_status: str = "static",
) -> CheckResult:
    return CheckResult(
        check_id=check_id,
        title=title,
        category=category,
        verdict=verdict,
        severity=severity,
        message=message,
        explanation=explanation,
        evidence=evidence,
        file_path=file_path,
        line_number=line_number,
        recommendation=recommendation,
        execution_status=execution_status,
    )


# ---------------------------------------------------------------- repository
def check_readme(ctx: Context) -> list[CheckResult]:
    if ctx.info.readme is None:
        return [
            _r(
                "repo.readme",
                "README present",
                "repository",
                Verdict.CONTRADICTED,
                Severity.HIGH,
                "No README file found in the repository root.",
                recommendation="Add a README.md explaining install and usage.",
            )
        ]
    words = len(ctx.readme_text.split())
    if words < 30:
        return [
            _r(
                "repo.readme",
                "README present",
                "repository",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                f"README exists but is only {words} words; too thin to verify claims against.",
                file_path=ctx.readme_rel,
                recommendation="Document installation and basic usage.",
            )
        ]
    return [
        _r(
            "repo.readme",
            "README present",
            "repository",
            Verdict.VERIFIED,
            Severity.INFO,
            f"README found ({words} words).",
            evidence=(Evidence("README present with substantive content", ctx.readme_rel),),
            file_path=ctx.readme_rel,
        )
    ]


def check_git(ctx: Context) -> list[CheckResult]:
    if not ctx.info.is_git:
        return [
            _r(
                "repo.git",
                "Git repository",
                "repository",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "Not a Git repository; commit-based evidence unavailable.",
            )
        ]
    if ctx.info.commit:
        return [
            _r(
                "repo.git",
                "Git repository",
                "repository",
                Verdict.VERIFIED,
                Severity.INFO,
                f"Git repository at commit {ctx.info.commit[:12]}.",
                evidence=(Evidence(f"HEAD = {ctx.info.commit}"),),
            )
        ]
    return [
        _r(
            "repo.git",
            "Git repository",
            "repository",
            Verdict.UNVERIFIED,
            Severity.LOW,
            "Git metadata present but HEAD could not be read "
            "(empty repository or git unavailable).",
        )
    ]


# ---------------------------------------------------------------------- docs
def _link_results(ctx: Context, images: bool) -> list[CheckResult]:
    kind = "images" if images else "relative links"
    check_id = "docs.local_images" if images else "docs.relative_links"
    if ctx.info.readme is None:
        return [
            _r(
                check_id,
                f"README {kind}",
                "docs",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "No README to check.",
            )
        ]
    links = [
        ln
        for ln in extractors.extract_links(ctx.readme_text)
        if ln.is_image is images and extractors.is_local_target(ln.target)
    ]
    if not links:
        return [
            _r(
                check_id,
                f"README {kind}",
                "docs",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                f"README contains no local {kind}.",
            )
        ]
    base = ctx.info.readme.parent
    broken: list[CheckResult] = []
    for link in links:
        target = unquote(urlsplit(link.target).path)
        if not target:
            continue
        candidate = base / target
        if not is_within(ctx.root, candidate):
            broken.append(
                _r(
                    check_id,
                    f"README {kind}",
                    "docs",
                    Verdict.CONTRADICTED,
                    Severity.MEDIUM,
                    f"Link target escapes the repository: {link.target}",
                    file_path=ctx.readme_rel,
                    line_number=link.line,
                    evidence=(
                        Evidence("target resolves outside scan root", ctx.readme_rel, link.line),
                    ),
                    recommendation="Use a path inside the repository.",
                )
            )
        elif not candidate.exists():
            broken.append(
                _r(
                    check_id,
                    f"README {kind}",
                    "docs",
                    Verdict.CONTRADICTED,
                    Severity.MEDIUM,
                    f"Broken local {'image' if images else 'link'}: {link.target} does not exist.",
                    file_path=ctx.readme_rel,
                    line_number=link.line,
                    evidence=(
                        Evidence(
                            f"{target} not found relative to README", ctx.readme_rel, link.line
                        ),
                    ),
                    recommendation="Fix the path or add the missing file.",
                )
            )
    if broken:
        return broken
    return [
        _r(
            check_id,
            f"README {kind}",
            "docs",
            Verdict.VERIFIED,
            Severity.INFO,
            f"All {len(links)} local {kind} in the README resolve.",
            evidence=(Evidence(f"{len(links)} targets checked on disk", ctx.readme_rel),),
        )
    ]


def check_referenced_paths(ctx: Context) -> list[CheckResult]:
    if ctx.info.readme is None:
        return [
            _r(
                "docs.referenced_paths",
                "Referenced paths exist",
                "docs",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "No README to check.",
            )
        ]
    refs = [
        (p, n)
        for p, n in extractors.extract_referenced_paths(ctx.readme_text)
        if "/" in p or p in ROOT_FILES
    ]
    # de-duplicate, keep first line
    seen: dict[str, int] = {}
    for path, line in refs:
        seen.setdefault(path, line)
    if not seen:
        return [
            _r(
                "docs.referenced_paths",
                "Referenced paths exist",
                "docs",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "README references no repository paths in inline code.",
            )
        ]
    results = []
    for path, line in sorted(seen.items()):
        clean = path.rstrip("/")
        if "*" in clean or "<" in clean:
            continue
        if not (ctx.root / clean).exists():
            results.append(
                _r(
                    "docs.referenced_paths",
                    "Referenced paths exist",
                    "docs",
                    Verdict.CONTRADICTED,
                    Severity.MEDIUM,
                    f"README references `{path}` but it does not exist.",
                    file_path=ctx.readme_rel,
                    line_number=line,
                    evidence=(Evidence(f"{clean} not found", ctx.readme_rel, line),),
                    recommendation="Update the documentation or add the path.",
                )
            )
    if results:
        return results
    return [
        _r(
            "docs.referenced_paths",
            "Referenced paths exist",
            "docs",
            Verdict.VERIFIED,
            Severity.INFO,
            f"All {len(seen)} referenced paths exist.",
            evidence=(Evidence("paths checked on disk", ctx.readme_rel),),
        )
    ]


def _install_section_targets(text: str) -> list[tuple[str, int]]:
    """pip-install targets, preferring an Installation section when present
    so `pip install pytest` in a dev section is not mistaken for the
    project's own install command."""
    lines = text.splitlines()
    in_install = False
    install_lines: list[str] = []
    saw_install_heading = False
    for line in lines:
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            in_install = "install" in heading.group(2).lower()
            saw_install_heading = saw_install_heading or in_install
        install_lines.append(line if in_install else "")
    if saw_install_heading:
        return extractors.extract_install_targets("\n".join(install_lines))
    return extractors.extract_install_targets(text)


def check_install_command(ctx: Context) -> list[CheckResult]:
    cid, title = "docs.install_command", "Install command matches package"
    if ctx.info.readme is None or ctx.meta is None:
        return [
            _r(
                cid,
                title,
                "docs",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "No README/package metadata pair to compare.",
            )
        ]
    targets = _install_section_targets(ctx.readme_text)
    if not targets:
        return [
            _r(
                cid,
                title,
                "docs",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                "README documents no pip install command.",
                file_path=ctx.readme_rel,
                recommendation="Document how to install the package.",
            )
        ]
    results = []
    for target, line in targets:
        if target in {".", "./"} or target.startswith((".", "/")):
            ok = bool(ctx.info.pyproject or ctx.info.setup_py or ctx.info.setup_cfg)
            results.append(
                _r(
                    cid,
                    title,
                    "docs",
                    Verdict.VERIFIED if ok else Verdict.CONTRADICTED,
                    Severity.INFO if ok else Severity.HIGH,
                    f"`pip install {target}` is documented and "
                    + (
                        "packaging metadata exists to build from."
                        if ok
                        else "no packaging metadata exists to build from."
                    ),
                    file_path=ctx.readme_rel,
                    line_number=line,
                    evidence=(Evidence("local install target", ctx.readme_rel, line),),
                )
            )
        elif ctx.meta.name and normalize_name(target) == normalize_name(ctx.meta.name):
            results.append(
                _r(
                    cid,
                    title,
                    "docs",
                    Verdict.VERIFIED,
                    Severity.INFO,
                    f"Documented `pip install {target}` matches package name '{ctx.meta.name}'.",
                    file_path=ctx.readme_rel,
                    line_number=line,
                    evidence=(Evidence(f"package name from {ctx.meta.source}", ctx.meta.source),),
                )
            )
        elif ctx.meta.name:
            results.append(
                _r(
                    cid,
                    title,
                    "docs",
                    Verdict.CONTRADICTED,
                    Severity.HIGH,
                    f"README says `pip install {target}` but the package is "
                    f"named '{ctx.meta.name}'.",
                    file_path=ctx.readme_rel,
                    line_number=line,
                    evidence=(
                        Evidence(
                            f"package name '{ctx.meta.name}' from {ctx.meta.source}",
                            ctx.meta.source,
                        ),
                    ),
                    recommendation="Fix the install command or the package name.",
                )
            )
        else:
            results.append(
                _r(
                    cid,
                    title,
                    "docs",
                    Verdict.UNVERIFIED,
                    Severity.MEDIUM,
                    f"README says `pip install {target}` but no package name "
                    "could be read from metadata.",
                    file_path=ctx.readme_rel,
                    line_number=line,
                )
            )
    return results


def check_env_vars(ctx: Context) -> list[CheckResult]:
    cid, title = "docs.env_vars", "Documented environment variables"
    if ctx.info.readme is None:
        return [
            _r(cid, title, "docs", Verdict.NOT_APPLICABLE, Severity.INFO, "No README to check.")
        ]
    documented = extractors.extract_env_vars(ctx.readme_text)
    # Ignore names that are clearly not this project's config
    documented = {
        k: v for k, v in documented.items() if not k.startswith(("GITHUB_", "CI_", "RUNNER_"))
    }
    if not documented:
        return [
            _r(
                cid,
                title,
                "docs",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "README documents no environment variables.",
            )
        ]
    haystack = ""
    for path in iter_files(
        ctx.root, {".py", ".toml", ".cfg", ".ini", ".yml", ".yaml", ".txt", ".json"}, max_files=800
    ):
        if path == ctx.info.readme:
            continue
        text, _ = safe_read_text(path, ctx.root, ctx.max_file_bytes)
        if text:
            haystack += text + "\n"
    missing = {k: v for k, v in documented.items() if k not in haystack}
    if missing:
        return [
            _r(
                cid,
                title,
                "docs",
                Verdict.UNVERIFIED,
                Severity.LOW,
                "Documented environment variable(s) not referenced in "
                f"source or config: {', '.join(sorted(missing))}. They may "
                "be consumed by a framework or be stale documentation.",
                file_path=ctx.readme_rel,
                line_number=min(missing.values()),
                recommendation="Confirm each variable is actually read.",
            )
        ]
    return [
        _r(
            cid,
            title,
            "docs",
            Verdict.VERIFIED,
            Severity.INFO,
            f"All {len(documented)} documented environment variables are "
            "referenced in source/config.",
            evidence=(Evidence("names searched across source and config", ctx.readme_rel),),
        )
    ]


def check_code_examples(ctx: Context) -> list[CheckResult]:
    cid, title = "docs.code_examples", "Code examples"
    if ctx.info.readme is None:
        return [
            _r(cid, title, "docs", Verdict.NOT_APPLICABLE, Severity.INFO, "No README to check.")
        ]
    blocks = [
        b for b in extractors.extract_code_blocks(ctx.readme_text) if b.language in {"python", "py"}
    ]
    if not blocks:
        return [
            _r(
                cid,
                title,
                "docs",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "README contains no Python code examples.",
            )
        ]
    return [
        _r(
            cid,
            title,
            "docs",
            Verdict.UNVERIFIED,
            Severity.LOW,
            f"README contains {len(blocks)} Python example(s). RepoTruth "
            "does not execute documentation code, so they are unverified.",
            file_path=ctx.readme_rel,
            line_number=blocks[0].start_line,
            execution_status="not_run",
            recommendation="Cover examples with doctests or tests in CI.",
        )
    ]


# ----------------------------------------------------------------- packaging
def check_packaging_metadata(ctx: Context) -> list[CheckResult]:
    cid, title = "packaging.metadata", "Package metadata"
    if not ctx.info.is_python:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "Not a Python project; packaging checks do not apply. "
                f"Detected kinds: {', '.join(ctx.info.kinds())}.",
            )
        ]
    meta = ctx.meta
    assert meta is not None
    if meta.parse_error:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.CONTRADICTED,
                Severity.HIGH,
                f"Packaging metadata could not be parsed: {meta.parse_error}",
                file_path=meta.source,
                evidence=(Evidence(meta.parse_error, meta.source),),
                recommendation="Fix the metadata file so tools can read it.",
            )
        ]
    if not meta.name:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.CONTRADICTED,
                Severity.HIGH,
                f"No package name declared in {meta.source}.",
                file_path=meta.source,
                recommendation="Declare the project name in metadata.",
            )
        ]
    if not meta.version and not meta.dynamic_version:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                f"Package '{meta.name}' declares no version in {meta.source}.",
                file_path=meta.source,
                recommendation="Declare a version or mark it dynamic.",
            )
        ]
    version_note = (
        "dynamic version"
        if meta.dynamic_version and not meta.version
        else f"version {meta.version}"
    )
    return [
        _r(
            cid,
            title,
            "packaging",
            Verdict.VERIFIED,
            Severity.INFO,
            f"Package '{meta.name}' ({version_note}) declared in {meta.source}.",
            evidence=(Evidence(f"name/version from {meta.source}", meta.source),),
            file_path=meta.source,
        )
    ]


def check_build_backend(ctx: Context) -> list[CheckResult]:
    cid, title = "packaging.build_backend", "Build backend declared"
    if not ctx.info.is_python or ctx.meta is None:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "Not a Python project.",
            )
        ]
    if ctx.meta.build_backend:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.VERIFIED,
                Severity.INFO,
                f"Build backend declared: {ctx.meta.build_backend}.",
                evidence=(Evidence("build-system.build-backend", "pyproject.toml"),),
                file_path="pyproject.toml",
            )
        ]
    if ctx.info.setup_py and not ctx.info.pyproject:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.UNVERIFIED,
                Severity.LOW,
                "Legacy setup.py project with no declared build backend; "
                "builds rely on implicit setuptools behaviour.",
                file_path="setup.py",
                recommendation="Add a [build-system] table to pyproject.toml.",
            )
        ]
    return [
        _r(
            cid,
            title,
            "packaging",
            Verdict.UNVERIFIED,
            Severity.MEDIUM,
            "No build backend declared; PEP 517 builds will fall back to "
            "legacy setuptools behaviour.",
            file_path=ctx.meta.source,
            recommendation="Declare [build-system] in pyproject.toml.",
        )
    ]


def check_entry_points(ctx: Context) -> list[CheckResult]:
    cid, title = "packaging.entry_points", "Console entry points"
    if ctx.meta is None or not ctx.meta.scripts:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "No console scripts declared.",
            )
        ]
    results = []
    for script, target in sorted(ctx.meta.scripts.items()):
        module, _, func = target.partition(":")
        parts = module.split(".")
        candidates = [
            ctx.root / "src" / Path(*parts).with_suffix(".py"),
            ctx.root / Path(*parts).with_suffix(".py"),
            ctx.root / "src" / Path(*parts) / "__init__.py",
            ctx.root / Path(*parts) / "__init__.py",
        ]
        found = next((c for c in candidates if c.is_file()), None)
        if found is None:
            results.append(
                _r(
                    cid,
                    title,
                    "packaging",
                    Verdict.CONTRADICTED,
                    Severity.HIGH,
                    f"Console script '{script}' points at {target} but module "
                    f"'{module}' was not found in the repository.",
                    evidence=(Evidence("searched src/ and root layouts", ctx.meta.source),),
                    recommendation="Fix the entry point or add the module.",
                )
            )
            continue
        if func:
            text, _ = safe_read_text(found, ctx.root, ctx.max_file_bytes)
            if text is not None and not re.search(
                rf"^\s*(?:async\s+)?def\s+{re.escape(func)}\s*\(", text, re.M
            ):
                results.append(
                    _r(
                        cid,
                        title,
                        "packaging",
                        Verdict.CONTRADICTED,
                        Severity.HIGH,
                        f"Console script '{script}' points at {target} but "
                        f"'{func}' is not defined in {found.name}.",
                        evidence=(
                            Evidence(f"no def {func} in module", str(found.relative_to(ctx.root))),
                        ),
                        recommendation="Fix the entry point target.",
                    )
                )
                continue
        results.append(
            _r(
                cid,
                title,
                "packaging",
                Verdict.VERIFIED,
                Severity.INFO,
                f"Console script '{script}' -> {target} resolves to a real module"
                + (f" defining {func}()." if func else "."),
                evidence=(Evidence("module found on disk", str(found.relative_to(ctx.root))),),
            )
        )
    return results


def check_python_requires(ctx: Context) -> list[CheckResult]:
    cid, title = "packaging.python_requires", "Python version declared"
    if not ctx.info.is_python or ctx.meta is None:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "Not a Python project.",
            )
        ]
    if ctx.meta.requires_python:
        return [
            _r(
                cid,
                title,
                "packaging",
                Verdict.VERIFIED,
                Severity.INFO,
                f"requires-python declared: {ctx.meta.requires_python}.",
                evidence=(
                    Evidence(
                        "declared compatibility (not independently tested by this check)",
                        ctx.meta.source,
                    ),
                ),
                file_path=ctx.meta.source,
            )
        ]
    return [
        _r(
            cid,
            title,
            "packaging",
            Verdict.UNVERIFIED,
            Severity.MEDIUM,
            "No requires-python declared; users cannot tell which Python versions are supported.",
            file_path=ctx.meta.source,
            recommendation="Declare requires-python in packaging metadata.",
        )
    ]


# ----------------------------------------------------------------------- CLI
def _shell_commands(ctx: Context) -> list[tuple[str, int]]:
    if ctx.info.readme is None:
        return []
    return extractors.shell_lines(extractors.extract_code_blocks(ctx.readme_text))


def check_documented_program(ctx: Context) -> list[CheckResult]:
    cid, title = "cli.documented_program", "Documented CLI program"
    commands = _shell_commands(ctx)
    scripts = set(ctx.meta.scripts) if ctx.meta else set()
    invoked: dict[str, int] = {}
    for line, number in commands:
        tokens = line.split()
        if tokens:
            invoked.setdefault(tokens[0], number)
    unknown = {
        p: n
        for p, n in invoked.items()
        if p not in KNOWN_PROGRAMS and p not in scripts and not p.startswith((".", "/", "~"))
    }
    results = []
    for program, line_no in sorted(unknown.items()):
        # Only flag programs that look like this project's own CLI: named
        # like the package, or invoked with subcommands/flags repeatedly.
        package_like = bool(
            ctx.meta and ctx.meta.name and normalize_name(program) == normalize_name(ctx.meta.name)
        )
        if package_like:
            results.append(
                _r(
                    cid,
                    title,
                    "cli",
                    Verdict.CONTRADICTED,
                    Severity.HIGH,
                    f"README invokes `{program}` but no console script named "
                    f"'{program}' is declared in packaging metadata.",
                    file_path=ctx.readme_rel,
                    line_number=line_no,
                    recommendation="Declare the console script or fix the README.",
                )
            )
    documented_scripts = scripts & set(invoked)
    if documented_scripts:
        results.append(
            _r(
                cid,
                title,
                "cli",
                Verdict.VERIFIED,
                Severity.INFO,
                f"Documented program(s) {', '.join(sorted(documented_scripts))} "
                "match declared console script(s).",
                evidence=(Evidence("README invocations vs [project.scripts]", ctx.readme_rel),),
            )
        )
    elif scripts and not results:
        results.append(
            _r(
                cid,
                title,
                "cli",
                Verdict.UNVERIFIED,
                Severity.LOW,
                f"Console script(s) {', '.join(sorted(scripts))} declared but "
                "never shown in README shell examples.",
                file_path=ctx.readme_rel,
                recommendation="Show the CLI in the README quick-start.",
            )
        )
    elif not scripts and not results:
        results.append(
            _r(
                cid,
                title,
                "cli",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "No console script declared or documented.",
            )
        )
    return results


def check_documented_options(ctx: Context) -> list[CheckResult]:
    cid, title = "cli.documented_options", "Documented CLI options"
    scripts = list(ctx.meta.scripts) if ctx.meta else []
    if not scripts:
        return [
            _r(
                cid,
                title,
                "cli",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "No console script to compare options against.",
            )
        ]
    program = scripts[0]
    flags = extractors.documented_flags(_shell_commands(ctx), program)
    if not flags:
        return [
            _r(
                cid,
                title,
                "cli",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                f"README documents no --options for `{program}`.",
            )
        ]
    if not ctx.cli.frameworks:
        return [
            _r(
                cid,
                title,
                "cli",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                f"README documents {len(flags)} option(s) for `{program}` "
                "but no argparse/Click/Typer implementation was found by "
                "static analysis, so they cannot be verified.",
                file_path=ctx.readme_rel,
                recommendation="Ensure the CLI implementation is discoverable.",
            )
        ]
    missing = {f: n for f, n in flags.items() if f not in ctx.cli.options}
    if missing:
        return [
            _r(
                cid,
                title,
                "cli",
                Verdict.CONTRADICTED,
                Severity.HIGH,
                f"README documents option(s) {', '.join(sorted(missing))} "
                f"for `{program}` that do not exist in the "
                f"{'/'.join(sorted(ctx.cli.frameworks))} implementation.",
                file_path=ctx.readme_rel,
                line_number=min(missing.values()),
                evidence=(
                    Evidence(
                        f"discovered options: {', '.join(sorted(ctx.cli.options))}", ctx.readme_rel
                    ),
                ),
                recommendation="Remove the stale option or implement it.",
            )
        ]
    return [
        _r(
            cid,
            title,
            "cli",
            Verdict.VERIFIED,
            Severity.INFO,
            f"All {len(flags)} documented option(s) for `{program}` exist "
            f"in the {'/'.join(sorted(ctx.cli.frameworks))} implementation.",
            evidence=(
                Evidence(
                    "static AST discovery; dynamic options cannot be ruled out", ctx.readme_rel
                ),
            ),
        )
    ]


# -------------------------------------------------------------- compatibility
def _fmt_versions(versions: set[tuple[int, int]]) -> str:
    return ", ".join(f"{a}.{b}" for a, b in sorted(versions))


def check_readme_python(ctx: Context) -> list[CheckResult]:
    cid, title = "compatibility.readme_python", "README Python versions"
    if ctx.meta is None or ctx.info.readme is None:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "No README/metadata pair to compare.",
            )
        ]
    claimed = extractors.extract_python_versions(ctx.readme_text)
    if not claimed:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "README makes no Python version claim.",
            )
        ]
    floor = python_floor(ctx.meta.requires_python)
    declared = python_versions_from_spec(ctx.meta.requires_python)
    if floor is None:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                f"README mentions Python {_fmt_versions(claimed)} but "
                "metadata declares no requires-python to compare against.",
                file_path=ctx.readme_rel,
            )
        ]
    below = {v for v in claimed if v < floor}
    if below:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.CONTRADICTED,
                Severity.HIGH,
                f"README mentions Python {_fmt_versions(below)} but "
                f"requires-python is '{ctx.meta.requires_python}'.",
                file_path=ctx.readme_rel,
                evidence=(Evidence("requires-python", ctx.meta.source),),
                recommendation="Align the README with requires-python.",
            )
        ]
    if declared is not None and not claimed <= declared:
        extra = claimed - declared
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.CONTRADICTED,
                Severity.MEDIUM,
                f"README mentions Python {_fmt_versions(extra)} outside "
                f"declared range '{ctx.meta.requires_python}'.",
                file_path=ctx.readme_rel,
                recommendation="Align the README with requires-python.",
            )
        ]
    return [
        _r(
            cid,
            title,
            "compatibility",
            Verdict.VERIFIED,
            Severity.INFO,
            f"README Python claim ({_fmt_versions(claimed)}) is consistent "
            f"with requires-python '{ctx.meta.requires_python}'.",
            evidence=(Evidence("consistency only; not a runtime test", ctx.meta.source),),
        )
    ]


def check_ci_python(ctx: Context) -> list[CheckResult]:
    cid, title = "compatibility.ci_python", "CI Python matrix vs declared"
    if ctx.meta is None or not ctx.info.is_python:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "Not a Python project.",
            )
        ]
    ci_versions: set[tuple[int, int]] = set()
    for wf in ctx.workflows:
        ci_versions |= wf.python_versions
    declared = python_versions_from_spec(ctx.meta.requires_python)
    floor = python_floor(ctx.meta.requires_python)
    if not ctx.workflows:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                "No GitHub Actions workflows found, so declared Python "
                "compatibility is not evidenced by CI.",
                recommendation="Add CI covering the declared versions.",
            )
        ]
    if not ci_versions:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                "Workflows exist but no Python version matrix was found.",
                recommendation="Pin Python versions in CI explicitly.",
            )
        ]
    if floor and any(v < floor for v in ci_versions):
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.CONTRADICTED,
                Severity.MEDIUM,
                f"CI tests Python {_fmt_versions({v for v in ci_versions if v < floor})} "
                f"below the declared floor {floor[0]}.{floor[1]}.",
                recommendation="Align the CI matrix with requires-python.",
            )
        ]
    if declared is not None:
        untested = declared - ci_versions
        if untested:
            return [
                _r(
                    cid,
                    title,
                    "compatibility",
                    Verdict.UNVERIFIED,
                    Severity.MEDIUM,
                    f"Declared Python {_fmt_versions(declared)} but CI only "
                    f"tests {_fmt_versions(ci_versions)}; "
                    f"{_fmt_versions(untested)} is claimed, not evidenced.",
                    evidence=(
                        Evidence("workflow matrices parsed statically", ".github/workflows"),
                    ),
                    recommendation="Add the missing versions to the CI matrix "
                    "or narrow requires-python.",
                )
            ]
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.VERIFIED,
                Severity.INFO,
                f"CI matrix covers all declared Python versions ({_fmt_versions(declared)}).",
                evidence=(
                    Evidence(
                        "workflow matrices parsed statically; existence does not prove runs passed",
                        ".github/workflows",
                    ),
                ),
            )
        ]
    return [
        _r(
            cid,
            title,
            "compatibility",
            Verdict.VERIFIED,
            Severity.INFO,
            f"CI tests Python {_fmt_versions(ci_versions)}, consistent with "
            f"open-ended requires-python '{ctx.meta.requires_python}'. "
            "Versions above the matrix remain untested.",
            evidence=(Evidence("workflow matrices parsed statically", ".github/workflows"),),
        )
    ]


def check_ci_os(ctx: Context) -> list[CheckResult]:
    cid, title = "compatibility.ci_os", "CI operating systems vs README"
    if ctx.info.readme is None:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "No README to check.",
            )
        ]
    text = ctx.readme_text.lower()
    claimed = set()
    if "windows" in text:
        claimed.add("windows")
    if "macos" in text or "mac os" in text:
        claimed.add("macos")
    if "linux" in text or "ubuntu" in text:
        claimed.add("ubuntu")
    if not claimed:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "README makes no operating-system claim.",
            )
        ]
    ci_os: set[str] = set()
    for wf in ctx.workflows:
        ci_os |= wf.operating_systems
    if not ci_os:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                f"README mentions {', '.join(sorted(claimed))} but no CI "
                "operating-system matrix was found to evidence it.",
                file_path=ctx.readme_rel,
            )
        ]
    missing = claimed - ci_os
    if missing:
        return [
            _r(
                cid,
                title,
                "compatibility",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                f"README mentions {', '.join(sorted(missing))} but CI only "
                f"runs on {', '.join(sorted(ci_os))}; support is claimed, "
                "not evidenced.",
                file_path=ctx.readme_rel,
                recommendation="Add the OS to CI or soften the README claim.",
            )
        ]
    return [
        _r(
            cid,
            title,
            "compatibility",
            Verdict.VERIFIED,
            Severity.INFO,
            f"CI runs on {', '.join(sorted(ci_os))}, covering the README's "
            "operating-system mentions.",
            evidence=(Evidence("workflow OS matrices parsed statically", ".github/workflows"),),
        )
    ]


# ------------------------------------------------------------------------ CI
def check_workflows(ctx: Context) -> list[CheckResult]:
    cid, title = "ci.workflows", "GitHub Actions workflows"
    if not ctx.workflows:
        note = f" Other CI detected: {', '.join(ctx.info.other_ci)}." if ctx.info.other_ci else ""
        return [
            _r(
                cid,
                title,
                "ci",
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                "No GitHub Actions workflows found." + note,
                recommendation="Add CI so claims are tested on every change.",
            )
        ]
    problems = [(wf.path, p) for wf in ctx.workflows for p in wf.problems]
    if problems:
        return [
            _r(
                cid,
                title,
                "ci",
                Verdict.CONTRADICTED,
                Severity.HIGH,
                "Workflow file(s) look malformed: "
                + "; ".join(f"{p}: {msg}" for p, msg in problems),
                evidence=(Evidence("structural YAML check (subset parser)", problems[0][0]),),
                recommendation="Fix the workflow YAML.",
            )
        ]
    return [
        _r(
            cid,
            title,
            "ci",
            Verdict.VERIFIED,
            Severity.INFO,
            f"{len(ctx.workflows)} workflow(s) present and structurally "
            "sound. (Existence does not prove recent runs passed.)",
            evidence=tuple(Evidence("workflow file", wf.path) for wf in ctx.workflows),
        )
    ]


def check_ci_tests(ctx: Context) -> list[CheckResult]:
    cid, title = "ci.runs_tests", "CI runs the test suite"
    if not ctx.workflows:
        return [
            _r(cid, title, "ci", Verdict.NOT_APPLICABLE, Severity.INFO, "No workflows to inspect.")
        ]
    if runs_tests(ctx.workflows):
        cmds = [
            c
            for wf in ctx.workflows
            for c in wf.run_commands
            if any(m in c for m in ("pytest", "unittest", "tox", "nox"))
        ]
        return [
            _r(
                cid,
                title,
                "ci",
                Verdict.VERIFIED,
                Severity.INFO,
                "CI runs tests: " + "; ".join(cmds[:3]),
                evidence=(Evidence("run commands in workflows", ".github/workflows"),),
            )
        ]
    return [
        _r(
            cid,
            title,
            "ci",
            Verdict.CONTRADICTED,
            Severity.HIGH,
            "Workflows exist but none runs a recognisable test command (pytest/unittest/tox/nox).",
            evidence=(Evidence("run commands inspected statically", ".github/workflows"),),
            recommendation="Run the test suite in CI.",
        )
    ]


def check_ci_build(ctx: Context) -> list[CheckResult]:
    cid, title = "ci.builds_package", "CI builds the package"
    if not ctx.workflows or not ctx.info.is_python:
        return [
            _r(
                cid,
                title,
                "ci",
                Verdict.NOT_APPLICABLE,
                Severity.INFO,
                "No Python workflows to inspect.",
            )
        ]
    if builds_package(ctx.workflows):
        return [
            _r(
                cid,
                title,
                "ci",
                Verdict.VERIFIED,
                Severity.INFO,
                "CI includes a package build/install step.",
                evidence=(Evidence("build commands in workflows", ".github/workflows"),),
            )
        ]
    return [
        _r(
            cid,
            title,
            "ci",
            Verdict.UNVERIFIED,
            Severity.LOW,
            "No package build step found in CI; packaging breakage would "
            "only surface at release time.",
            recommendation="Add `python -m build` (and a wheel install smoke test) to CI.",
        )
    ]


# --------------------------------------------------------------------- tests
def check_test_discovery(ctx: Context) -> list[CheckResult]:
    cid, title = "tests.discovery", "Test suite present"
    config_hints = []
    pyproject_text = ""
    if ctx.info.pyproject:
        text, _ = safe_read_text(ctx.info.pyproject, ctx.root, ctx.max_file_bytes)
        pyproject_text = text or ""
    if "[tool.pytest" in pyproject_text:
        config_hints.append("pytest configured in pyproject.toml")
    if (ctx.root / "pytest.ini").exists() or (ctx.root / "tox.ini").exists():
        config_hints.append("pytest/tox ini present")
    if "[tool.coverage" in pyproject_text or (ctx.root / ".coveragerc").exists():
        config_hints.append("coverage configured")
    if ctx.info.test_files:
        return [
            _r(
                cid,
                title,
                "tests",
                Verdict.VERIFIED,
                Severity.INFO,
                f"{len(ctx.info.test_files)} test file(s) discovered"
                + (f"; {'; '.join(config_hints)}." if config_hints else "."),
                evidence=(
                    Evidence(
                        "test files on disk", str(ctx.info.test_files[0].relative_to(ctx.root))
                    ),
                ),
            )
        ]
    if ctx.info.is_python:
        return [
            _r(
                cid,
                title,
                "tests",
                Verdict.CONTRADICTED,
                Severity.MEDIUM,
                "Python project with no discoverable test files (tests/test_*.py).",
                recommendation="Add a test suite and run it in CI.",
            )
        ]
    return [
        _r(
            cid,
            title,
            "tests",
            Verdict.NOT_APPLICABLE,
            Severity.INFO,
            "No Python test suite expected for this project type.",
        )
    ]


def apply_truncation_policy(ctx: Context, result: CheckResult) -> CheckResult:
    """Downgrade verdicts that incomplete input could change.

    A VERIFIED (or NOT_APPLICABLE) result based on a truncated README or
    workflow is not evidence: the unseen remainder could contain a broken
    link, a stale flag, a missing matrix entry. Such results become
    UNVERIFIED with the reason attached. CONTRADICTED results stand --
    the conflicting evidence was actually seen -- and UNVERIFIED results
    gain the truncation context.
    """
    reasons: list[str] = []
    if ctx.readme_truncated and result.check_id in README_DEPENDENT_CHECKS:
        reasons.append(
            f"the README was truncated ({ctx.readme_truncation}), so unseen "
            "content could change this result"
        )
    if ctx.workflows_truncated and result.check_id in WORKFLOW_DEPENDENT_CHECKS:
        reasons.append(
            f"a workflow file was truncated ({ctx.workflow_truncation}), so "
            "unseen content could change this result"
        )
    if not reasons or result.verdict is Verdict.CONTRADICTED:
        return result
    from dataclasses import replace

    note = "Incomplete input: " + "; ".join(reasons) + "."
    explanation = f"{result.explanation} {note}".strip()
    if result.verdict is Verdict.UNVERIFIED:
        return replace(result, explanation=explanation)
    severity = Severity.MEDIUM if result.severity is Severity.INFO else result.severity
    recommendation = result.recommendation or (
        "Increase max_file_bytes in the RepoTruth config or reduce the file size, then re-scan."
    )
    return replace(
        result,
        verdict=Verdict.UNVERIFIED,
        severity=severity,
        explanation=explanation,
        recommendation=recommendation,
    )


ALL_CHECKS = [
    check_readme,
    check_git,
    lambda ctx: _link_results(ctx, images=False),
    lambda ctx: _link_results(ctx, images=True),
    check_referenced_paths,
    check_install_command,
    check_env_vars,
    check_code_examples,
    check_packaging_metadata,
    check_build_backend,
    check_entry_points,
    check_python_requires,
    check_documented_program,
    check_documented_options,
    check_readme_python,
    check_ci_python,
    check_ci_os,
    check_workflows,
    check_ci_tests,
    check_ci_build,
    check_test_discovery,
]
