# RepoTruth

**Don't trust the README. Verify it.**

![Python 3.11–3.13](https://img.shields.io/badge/python-3.11%E2%80%933.13-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Version 0.1.0](https://img.shields.io/badge/version-0.1.0-informational)
![Zero runtime dependencies](https://img.shields.io/badge/runtime%20deps-0-brightgreen)

![RepoTruth demo: scanning a repository and catching broken README claims](docs/assets/demo.gif)

RepoTruth checks whether a software repository actually delivers what its
documentation promises. It connects README claims to evidence in the
repository itself: package metadata, entry points, CLI implementations,
CI matrices and the files on disk.

A README can say `pip install something`, document a `--flag` that was
removed two releases ago, claim Python 3.11–3.13 while CI only tests one
version, and link to files that no longer exist. Linters won't catch any
of that. RepoTruth will.

## What it does

- Verifies README relative links, local images and referenced paths exist.
- Compares the documented install command with the actual package name.
- Compares documented CLI options with the argparse / Click / Typer
  implementation, discovered statically via the AST.
- Compares README Python-version claims with `requires-python` and with
  the GitHub Actions version matrix.
- Checks whether CI actually runs tests and builds the package.
- Checks console entry points resolve to real modules and functions.
- Reports every finding as **VERIFIED**, **CONTRADICTED**, **UNVERIFIED**
  or **NOT_APPLICABLE**, with evidence and a recommendation.
- Emits terminal, JSON and self-contained HTML reports.

## What it does not do

- It never executes README commands or project code during a normal scan.
  Scanned repositories are treated as untrusted input.
- It does not modify the scanned project. Scans are read-only.
- It does not call any AI API, backend or account. It is local-first and
  works offline.
- It does not certify security, correctness or production readiness.
  A high score means documentation and implementation agree — nothing more.
- Static analysis cannot see dynamically generated CLI interfaces; those
  claims are reported UNVERIFIED, never guessed.

## Installation

RepoTruth is not yet published to PyPI. Install it from a checkout:

```bash
pip install .
```

Once published, installation will be:

```bash
pip install repotruth
```

Requires Python 3.11–3.13. There are zero runtime dependencies. It runs
on Linux, macOS and Windows.

## Quick start

```bash
repotruth scan .
repotruth scan /path/to/project
repotruth scan . --strict
repotruth scan . --verbose
repotruth scan . --category packaging
repotruth scan . --format json --output report.json
repotruth scan . --format html --output report.html
repotruth version
repotruth --help
```

Set `NO_COLOR=1` to disable terminal colours (also automatic when output
is piped, so CI logs stay clean).

Example output (real run against this repository, trimmed):

```text
RepoTruth — repotruth
Consistency score: 100/100   Coverage: 90% of applicable checks decided
✓ 19 verified   ✗ 0 contradicted   ? 2 unverified   – 2 n/a

DOCS
  ✓ [VERIFIED] All 10 local relative links in the README resolve.
  ✓ [VERIFIED] Documented `pip install repotruth` matches package name 'repotruth'.
CLI
  ✓ [VERIFIED] All 7 documented option(s) for `repotruth` exist in the argparse implementation.
COMPATIBILITY
  ✓ [VERIFIED] CI matrix covers all declared Python versions (3.11, 3.12, 3.13).
BUILD
  ? [UNVERIFIED] Build not executed. Static checks cannot prove the package builds.

UNVERIFIED means not checked, not passed.
```

## Verdicts

| Verdict | Meaning |
|---|---|
| VERIFIED | The claim was checked and evidence supports it. |
| CONTRADICTED | Evidence conflicts with the claim. Fix the docs or the code. |
| UNVERIFIED | The claim could not be checked reliably. Not a pass. |
| NOT_APPLICABLE | The check does not apply to this repository. |

## Scoring

```text
score    = 100 × verified / (verified + contradicted)
coverage = (verified + contradicted) / (total − not_applicable)
```

UNVERIFIED checks never count as verified; they lower coverage instead.
A repository can score 100 with 40% coverage — that means everything
RepoTruth could decide agreed, and most claims could not be decided.
Read both numbers. The score is not a security certification, proof of
bug-free software, or a guarantee of production readiness.

## Supported checks

Categories: `repository`, `docs`, `packaging`, `cli`, `compatibility`,
`ci`, `tests`, `build`. The full check list, with what each one can and
cannot prove, is in [docs/checks.md](docs/checks.md). The JSON report
format is documented in [docs/report-schema.md](docs/report-schema.md).

Example JSON finding (illustrative):

```json
{
  "check_id": "docs.install_command",
  "verdict": "CONTRADICTED",
  "severity": "HIGH",
  "message": "README says `pip install wrongname` but the package is named 'rightname'."
}
```

## Build verification (opt-in)

```bash
repotruth scan . --verify-build
```

This builds the package in a disposable copy with a sanitised
environment, no shell, and a hard timeout. Building executes the
project's build backend — untrusted code with your user privileges. A
temporary directory is not a sandbox. Only use it on repositories you
would run code from. Without the flag, the build check is honestly
reported UNVERIFIED.

## Security model

- Read-only, local-first, deterministic static analysis by default.
- Bounded file reads; truncated README/workflow files downgrade affected
  checks to UNVERIFIED instead of verifying on partial evidence. Paths
  and symlinks escaping the scan root are refused.
- No shell execution; subprocesses get a sanitised environment and timeouts.
- Secret-looking values are redacted from reports; HTML output escapes
  all repository-controlled content.
- Execution-based checks are explicit opt-ins, never defaults.

Details and limitations: [docs/security.md](docs/security.md).
Reporting a vulnerability: [SECURITY.md](SECURITY.md).

## Configuration

Optional, in `pyproject.toml` under `[tool.repotruth]` or in a
`repotruth.toml` file:

```toml
categories = ["docs", "packaging"]
exclude_checks = ["ci.builds_package"]
strict = true
```

## GitHub Actions

Run RepoTruth on pull requests with the example workflow in
[examples/github-actions/repotruth.yml](examples/github-actions/repotruth.yml).
It scans the checkout, supports strict mode, and uploads the JSON report
as an artifact. There is no Marketplace Action yet; the example installs
from the repository itself.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Scan completed, no policy violation. |
| 1 | Strict mode and at least one CONTRADICTED finding. |
| 2 | Invalid arguments, path or configuration. |
| 3 | Internal scanner failure. |

## Examples

- [examples/good-project](examples/good-project) — a small project whose
  documentation matches its implementation.
- [examples/broken-project](examples/broken-project) — deliberately broken
  claims for RepoTruth to catch.

```python
# RepoTruth can also be used as a library:
from pathlib import Path
from repotruth.engine import scan

report = scan(Path("."))
print(report.score)
```

## Limitations

- Python projects are the primary target in v0.1.0. Other ecosystems are
  detected and reported honestly, but most checks are NOT_APPLICABLE.
- The GitHub Actions reader is a deterministic YAML subset parser for
  matrices and run commands, not a full YAML implementation.
- A workflow file existing does not prove recent runs passed; RepoTruth
  says so in every CI finding.
- Documentation code examples are identified but not executed.

## Roadmap

- v0.2: deeper Python verification, better CLI extraction, config profiles.
- v0.3: JavaScript/TypeScript support, pull-request annotations.
- v0.4: commit-to-commit verification history, portable proof reports.
- v0.5: Rust and Go ecosystems, stronger isolated execution.
- v1.0: stable report schema and compatibility guarantees.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Release history is in
[CHANGELOG.md](CHANGELOG.md).

## License

MIT — see [LICENSE](LICENSE).
