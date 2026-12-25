# Changelog

All notable changes to RepoTruth are documented here. The format is
based on Keep a Changelog, and the project follows Semantic Versioning.

## [Unreleased]

### Fixed

- Truncated README/workflow handling: truncation status is now captured
  and propagated, and checks depending on incomplete input are downgraded
  from VERIFIED/NOT_APPLICABLE to UNVERIFIED with an explanation instead
  of verifying on partial evidence.
- Workflow parsing now honours the configured `max_file_bytes` bound.

### Security

- All GitHub Actions pinned to immutable commit SHAs (least-privilege
  permissions preserved), including shipped examples and pre-commit.
- Symlinked files refused; POSIX reads use `O_NOFOLLOW` to close the
  validation-then-open race on the final path component.
- Terminal escape/control sequences stripped from repository-controlled
  report text; subprocess timeouts kill the whole process group.

## [0.1.0] - 2026-12-25

### Added

- Local-first, read-only repository scanner with zero runtime dependencies.
- Verdict engine: VERIFIED, CONTRADICTED, UNVERIFIED, NOT_APPLICABLE,
  each with evidence, severity and recommendations.
- Transparent consistency score with coverage of decided checks.
- Checks for README links/images/referenced paths, install commands,
  documented environment variables, package metadata, build backend,
  console entry points, documented CLI program and options
  (argparse/Click/Typer via static AST analysis), README vs
  `requires-python` vs CI Python matrix, CI operating systems,
  workflow structure, CI test/build steps, and test discovery.
- Terminal, JSON (schema 1.0) and self-contained HTML reports.
- Strict mode and documented exit codes (0/1/2/3).
- Optional configuration via `[tool.repotruth]` or `repotruth.toml`.
- Opt-in `--verify-build` package build check in a disposable copy.
- GitHub Actions CI across Linux, macOS and Windows on Python
  3.11–3.13, including a self-scan and a clean-venv wheel smoke test.
- Example good/broken projects and an example pull-request workflow.
