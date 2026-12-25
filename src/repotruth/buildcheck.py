"""Optional package-build verification.

This EXECUTES the project's build backend, which is arbitrary code from
an untrusted repository. It therefore only runs when the user passes
--verify-build explicitly, works on a disposable copy, uses a sanitised
environment, no shell, and a hard timeout. A temp directory is NOT a
security sandbox; the CLI help and docs say so plainly.

Isolated builds need network access to fetch the build backend. When
that is unavailable, RepoTruth retries with --no-isolation (backend
already installed locally) and says so in the evidence. A failure caused
by the environment (no network, backend not installed) is UNVERIFIED,
never CONTRADICTED: it does not prove the package is broken.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from .models import CheckResult, Evidence, Severity, Verdict
from .security import run_command

_SKIP = shutil.ignore_patterns(
    ".git", "__pycache__", ".venv", "venv", "node_modules", "dist", "build", "*.egg-info"
)
_ENV_FAILURE_MARKERS = (
    "No matching distribution found",
    "Could not find a version that satisfies",
    "BackendUnavailable",
    "No module named",
    "Temporary failure in name resolution",
    "Network is unreachable",
)


def _result(verdict: Verdict, severity: Severity, message: str, **kw: object) -> CheckResult:
    return CheckResult(
        check_id="build.package_build",
        title="Package builds",
        category="build",
        verdict=verdict,
        severity=severity,
        message=message,
        **kw,  # type: ignore[arg-type]
    )


def _attempt(
    root: Path, tmp: Path, label: str, extra: list[str], timeout: float
) -> tuple[int | None, str, list[str]]:
    work = tmp / f"src-{label}"
    outdir = tmp / f"dist-{label}"
    shutil.copytree(root, work, ignore=_SKIP, symlinks=False)
    code, output = run_command(
        [sys.executable, "-m", "build", *extra, "--outdir", str(outdir), str(work)],
        cwd=tmp,
        timeout=timeout,
    )
    artifacts = sorted(p.name for p in outdir.glob("*")) if outdir.exists() else []
    return code, output, artifacts


def verify_build(root: Path, timeout: float = 180.0) -> CheckResult:
    probe_code, _ = run_command([sys.executable, "-c", "import build"], cwd=root, timeout=15)
    if probe_code != 0:
        return _result(
            Verdict.UNVERIFIED,
            Severity.MEDIUM,
            "Build not verified: the 'build' package is not installed.",
            explanation="Install it with `pip install build` and re-run with "
            "--verify-build. RepoTruth will not install anything "
            "into your environment for you.",
            execution_status="not_run",
            recommendation="pip install build, then repotruth scan . --verify-build",
        )
    with tempfile.TemporaryDirectory(prefix="repotruth-build-") as tmp_name:
        tmp = Path(tmp_name)
        try:
            code, output, artifacts = _attempt(root, tmp, "isolated", [], timeout)
            mode = "isolated build environment"
            if not (code == 0 and artifacts):
                # Isolated builds fetch the backend from the network; when
                # that fails, a locally installed backend can still prove
                # the package builds.
                code2, output2, artifacts2 = _attempt(
                    root, tmp, "local", ["--no-isolation"], timeout
                )
                if code2 == 0 and artifacts2:
                    code, output, artifacts = code2, output2, artifacts2
                    mode = (
                        "no-isolation (isolated build unavailable, likely no "
                        "network to fetch the backend; used locally installed backend)"
                    )
                elif any(marker in output2 for marker in _ENV_FAILURE_MARKERS) and any(
                    marker in output for marker in _ENV_FAILURE_MARKERS
                ):
                    return _result(
                        Verdict.UNVERIFIED,
                        Severity.MEDIUM,
                        "Build not verified: the build backend could not be "
                        "obtained in this environment (network or missing "
                        "backend), so the package itself was not judged.",
                        explanation="Last output lines: "
                        + " | ".join(output2.strip().splitlines()[-3:]),
                        execution_status="failed",
                        recommendation="Retry with network access, or install "
                        "the project's build backend locally.",
                    )
                else:
                    code, output, artifacts = code2, output2, artifacts2
                    mode = "no-isolation"
        except OSError as exc:
            return _result(
                Verdict.UNVERIFIED,
                Severity.MEDIUM,
                f"Build not verified: could not copy project ({exc}).",
                execution_status="failed",
            )
        evidence = (
            Evidence(
                description=f"python -m build, {mode}, disposable copy, "
                f"sanitised env, {timeout:.0f}s timeout; "
                f"artifacts: {artifacts or 'none'}",
                command="python -m build",
            ),
        )
        if code == 0 and artifacts:
            return _result(
                Verdict.VERIFIED,
                Severity.INFO,
                f"Package built successfully: {', '.join(artifacts)}.",
                evidence=evidence,
                execution_status="executed",
            )
        tail = output.strip().splitlines()[-3:] if output.strip() else []
        return _result(
            Verdict.CONTRADICTED,
            Severity.HIGH,
            "Package build failed in a disposable copy.",
            explanation="Last output lines: " + " | ".join(tail),
            evidence=evidence,
            execution_status="executed",
            recommendation="Run `python -m build` locally and fix the failure.",
        )
