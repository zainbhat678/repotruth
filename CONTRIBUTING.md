# Contributing to RepoTruth

Thanks for helping make documentation honest.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

On Windows, activate with `.venv\Scripts\activate` instead.

## Before opening a pull request

```bash
ruff check src tests
mypy
pytest --cov=repotruth --cov-report=term-missing
repotruth scan . --strict
```

RepoTruth scans itself in CI. If your change adds a documented claim,
the scan must still pass — that is the point of the tool.

## Adding a check

1. Add the check function to `src/repotruth/checks.py` and register it
   in `ALL_CHECKS`.
2. Follow the verdict discipline: VERIFIED only with positive evidence,
   CONTRADICTED only on conflict, UNVERIFIED when static analysis
   cannot decide, NOT_APPLICABLE when irrelevant.
3. Never execute scanned code or README commands.
4. Add tests for the verified, contradicted and unverified paths, plus
   a security test if the check touches paths or subprocesses.
5. Document the check in `docs/checks.md`.

## Ground rules

- Zero runtime dependencies. New dependencies need a strong case.
- Deterministic output: same repository, same report (timestamps aside).
- No fabricated claims in docs, badges or examples.
