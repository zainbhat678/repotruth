"""Core data models: verdicts, evidence, check results and scoring."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Verdict(StrEnum):
    VERIFIED = "VERIFIED"
    CONTRADICTED = "CONTRADICTED"
    UNVERIFIED = "UNVERIFIED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Severity(StrEnum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


@dataclass(frozen=True)
class Evidence:
    """One concrete piece of evidence behind a verdict."""

    description: str
    file_path: str | None = None
    line_number: int | None = None
    command: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "description": self.description,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "command": self.command,
        }


@dataclass(frozen=True)
class CheckResult:
    check_id: str
    title: str
    category: str
    verdict: Verdict
    severity: Severity
    message: str
    explanation: str = ""
    evidence: tuple[Evidence, ...] = ()
    file_path: str | None = None
    line_number: int | None = None
    recommendation: str = ""
    execution_status: str = "static"  # static | executed | not_run | failed

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "title": self.title,
            "category": self.category,
            "verdict": self.verdict.value,
            "severity": self.severity.value,
            "message": self.message,
            "explanation": self.explanation,
            "evidence": [e.to_dict() for e in self.evidence],
            "file_path": self.file_path,
            "line_number": self.line_number,
            "recommendation": self.recommendation,
            "execution_status": self.execution_status,
        }


@dataclass(frozen=True)
class Score:
    """Transparent consistency score.

    score    = 100 * VERIFIED / (VERIFIED + CONTRADICTED), or None when
               nothing could be decided either way.
    coverage = (VERIFIED + CONTRADICTED) / (all checks - NOT_APPLICABLE),
               i.e. how much of the applicable surface was actually decided.
    UNVERIFIED is never counted as a pass.
    """

    score: float | None
    coverage: float
    verified: int
    contradicted: int
    unverified: int
    not_applicable: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": None if self.score is None else round(self.score, 1),
            "coverage_percent": round(self.coverage * 100, 1),
            "verified": self.verified,
            "contradicted": self.contradicted,
            "unverified": self.unverified,
            "not_applicable": self.not_applicable,
            "formula": (
                "score = 100 * verified / (verified + contradicted); "
                "coverage = (verified + contradicted) / "
                "(total - not_applicable); unverified never counts as verified"
            ),
        }


def compute_score(results: list[CheckResult]) -> Score:
    verified = sum(1 for r in results if r.verdict is Verdict.VERIFIED)
    contradicted = sum(1 for r in results if r.verdict is Verdict.CONTRADICTED)
    unverified = sum(1 for r in results if r.verdict is Verdict.UNVERIFIED)
    na = sum(1 for r in results if r.verdict is Verdict.NOT_APPLICABLE)
    decided = verified + contradicted
    applicable = decided + unverified
    score = (100.0 * verified / decided) if decided else None
    coverage = (decided / applicable) if applicable else 0.0
    return Score(score, coverage, verified, contradicted, unverified, na)


@dataclass
class ScanReport:
    project_name: str
    root: str
    commit: str | None
    started_at: str
    duration_seconds: float
    results: list[CheckResult] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def score(self) -> Score:
        return compute_score(self.results)

    def to_dict(self, tool_version: str) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "tool": {"name": "repotruth", "version": tool_version},
            "scan": {
                "timestamp": self.started_at,
                "duration_seconds": round(self.duration_seconds, 3),
                "root": self.root,
                "commit": self.commit,
            },
            "project": {"name": self.project_name, **self.metadata},
            "score": self.score.to_dict(),
            "summary": {
                v.value.lower(): sum(1 for r in self.results if r.verdict is v) for v in Verdict
            },
            "checks": [r.to_dict() for r in self.results],
        }
