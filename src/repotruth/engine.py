"""Scan orchestration: discovery -> extraction -> checks -> report."""

from __future__ import annotations

import platform
import time
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .buildcheck import verify_build
from .checks import ALL_CHECKS, Context, apply_truncation_policy
from .ci import parse_workflow
from .cli_discovery import CliSurface, discover_cli
from .config import Config, load_config
from .discovery import discover
from .models import CheckResult, ScanReport, Severity, Verdict
from .packaging import parse_pyproject, parse_setup_cfg
from .security import redact, safe_read_text


class ScanError(Exception):
    """Invalid scan target or configuration (exit code 2)."""


def scan(
    root: Path,
    categories: set[str] | None = None,
    verify_build_flag: bool = False,
    config: Config | None = None,
) -> ScanReport:
    if not root.exists():
        raise ScanError(f"path does not exist: {root}")
    if not root.is_dir():
        raise ScanError(f"path is not a directory: {root}")
    started = time.monotonic()
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    info = discover(root)
    cfg = config or load_config(info.root)
    if cfg.error:
        raise ScanError(cfg.error)
    readme_text = ""
    readme_truncation: str | None = None
    if info.readme:
        text, error = safe_read_text(info.readme, info.root, cfg.max_file_bytes)
        readme_text = text or ""
        if error is not None and error.startswith("truncated:"):
            readme_truncation = error
    meta = None
    if info.pyproject:
        meta = parse_pyproject(info.pyproject, info.root)
    elif info.setup_cfg:
        meta = parse_setup_cfg(info.setup_cfg, info.root)
    elif info.setup_py:
        from .packaging import PackageMeta

        meta = PackageMeta(source="setup.py")
    workflows = [parse_workflow(p, info.root, cfg.max_file_bytes) for p in info.workflows]
    cli_surface = discover_cli(info.root) if info.is_python else _empty_cli()
    ctx = Context(
        info=info,
        readme_text=readme_text,
        meta=meta,
        workflows=workflows,
        cli=cli_surface,
        max_file_bytes=cfg.max_file_bytes,
        readme_truncated=readme_truncation is not None,
        readme_truncation=readme_truncation,
    )
    wanted = categories if categories is not None else cfg.categories
    results: list[CheckResult] = []
    for check in ALL_CHECKS:
        for result in check(ctx):
            if wanted is not None and result.category not in wanted:
                continue
            if result.check_id in cfg.exclude_checks:
                continue
            results.append(_redacted(apply_truncation_policy(ctx, result)))
    if (wanted is None or "build" in wanted) and "build.package_build" not in cfg.exclude_checks:
        results.append(_redacted(_build_result(info.root, info.is_python, verify_build_flag)))
    duration = time.monotonic() - started
    return ScanReport(
        project_name=(meta.name if meta and meta.name else info.project_name),
        root=str(info.root),
        commit=info.commit,
        started_at=started_at,
        duration_seconds=duration,
        results=results,
        metadata={
            "kinds": info.kinds(),
            "is_git": info.is_git,
            "truncated_inputs": {
                "readme": readme_truncation,
                "workflows": ctx.workflow_truncation,
            },
            "package": {
                "name": meta.name if meta else None,
                "version": meta.version if meta else None,
                "requires_python": meta.requires_python if meta else None,
                "scripts": sorted(meta.scripts) if meta else [],
            },
            "environment": {
                "python": platform.python_version(),
                "platform": platform.system(),
                "repotruth": __version__,
            },
        },
    )


def _empty_cli() -> CliSurface:
    return CliSurface()


def _build_result(root: Path, is_python: bool, requested: bool) -> CheckResult:
    if not is_python:
        return CheckResult(
            check_id="build.package_build",
            title="Package builds",
            category="build",
            verdict=Verdict.NOT_APPLICABLE,
            severity=Severity.INFO,
            message="Not a Python project; package build check does not apply.",
            execution_status="not_run",
        )
    if not requested:
        return CheckResult(
            check_id="build.package_build",
            title="Package builds",
            category="build",
            verdict=Verdict.UNVERIFIED,
            severity=Severity.MEDIUM,
            message="Build not executed. Static checks cannot prove the package builds.",
            explanation="Building executes the project's build backend, so "
            "RepoTruth only does it on explicit request.",
            recommendation="repotruth scan . --verify-build",
            execution_status="not_run",
        )
    return verify_build(root)


def _redacted(result: CheckResult) -> CheckResult:
    from dataclasses import replace

    from .models import Evidence

    return replace(
        result,
        message=redact(result.message),
        explanation=redact(result.explanation),
        recommendation=redact(result.recommendation),
        evidence=tuple(
            Evidence(redact(e.description), e.file_path, e.line_number, e.command)
            for e in result.evidence
        ),
    )
