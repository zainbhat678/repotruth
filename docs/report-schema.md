# JSON report schema (version 1.0)

`repotruth scan . --format json` emits a single JSON object with no
terminal formatting codes.

```json
{
  "schema_version": "1.0",
  "tool": {"name": "repotruth", "version": "0.1.0"},
  "scan": {
    "timestamp": "2026-01-01T00:00:00+00:00",
    "duration_seconds": 0.123,
    "root": "/absolute/path/scanned",
    "commit": "full git sha or null"
  },
  "project": {
    "name": "package or directory name",
    "kinds": ["python"],
    "is_git": true,
    "truncated_inputs": {"readme": null, "workflows": null},
    "package": {
      "name": "repotruth",
      "version": "0.1.0",
      "requires_python": ">=3.11,<3.14",
      "scripts": ["repotruth"]
    },
    "environment": {"python": "3.12.3", "platform": "Linux", "repotruth": "0.1.0"}
  },
  "score": {
    "score": 100.0,
    "coverage_percent": 90.9,
    "verified": 20,
    "contradicted": 0,
    "unverified": 2,
    "not_applicable": 0,
    "formula": "score = 100 * verified / (verified + contradicted); ..."
  },
  "summary": {"verified": 20, "contradicted": 0, "unverified": 2, "not_applicable": 0},
  "checks": [
    {
      "check_id": "docs.install_command",
      "title": "Install command matches package",
      "category": "docs",
      "verdict": "VERIFIED",
      "severity": "INFO",
      "message": "Documented `pip install repotruth` matches package name 'repotruth'.",
      "explanation": "",
      "evidence": [
        {"description": "package name from pyproject.toml",
         "file_path": "pyproject.toml", "line_number": null, "command": null}
      ],
      "file_path": "README.md",
      "line_number": 12,
      "recommendation": "",
      "execution_status": "static"
    }
  ]
}
```

Field notes:

- `score.score` is `null` when no check could be decided either way.
- `verdict` is one of VERIFIED, CONTRADICTED, UNVERIFIED, NOT_APPLICABLE.
- `severity` is one of CRITICAL, HIGH, MEDIUM, LOW, INFO.
- `execution_status` is `static`, `executed`, `not_run` or `failed`.
- Optional fields are `null` or empty strings when unavailable.
- Within schema 1.x, fields may be added but not removed or renamed.
