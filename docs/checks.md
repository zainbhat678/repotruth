# Supported checks

Every check returns VERIFIED, CONTRADICTED, UNVERIFIED or
NOT_APPLICABLE, with evidence. UNVERIFIED is never a pass.

If the README or a workflow file exceeds the read bound
(`max_file_bytes`, default 1 MB) and is truncated, checks depending on
that file cannot return VERIFIED or NOT_APPLICABLE: they are downgraded
to UNVERIFIED with the truncation explained, because the unseen
remainder could change the result. CONTRADICTED findings based on
actually-seen evidence are kept.

## repository

- `repo.readme` — a substantive README exists.
- `repo.git` — Git metadata and HEAD commit, when present.

## docs

- `docs.relative_links` — local Markdown links resolve on disk.
  External links are never reported broken for lack of network.
- `docs.local_images` — local images referenced by the README exist.
- `docs.referenced_paths` — repository paths in inline code exist.
- `docs.install_command` — documented `pip install` targets (from the
  Installation section when present) match the package name, or a local
  install has packaging metadata to build from.
- `docs.env_vars` — documented environment variables are referenced in
  source or config. Absence is UNVERIFIED, not CONTRADICTED, because a
  framework may consume them.
- `docs.code_examples` — Python examples are identified and reported
  UNVERIFIED. Documentation code is never executed.

## packaging

- `packaging.metadata` — name and version parse from pyproject.toml
  (primary), setup.cfg (best-effort legacy), or setup.py (detected only).
- `packaging.build_backend` — a PEP 517 build backend is declared.
- `packaging.entry_points` — console scripts resolve to a real module
  defining the target function.
- `packaging.python_requires` — Python compatibility is declared.
  Declared is not the same as tested; see compatibility checks.

## cli

- `cli.documented_program` — a documented program matching the package
  name has a declared console script; declared scripts appear in docs.
- `cli.documented_options` — documented `--options` exist in the
  argparse / Click / Typer implementation, discovered by static AST
  analysis. Dynamically generated options cannot be seen; when no
  framework is found the result is UNVERIFIED.

## compatibility

- `compatibility.readme_python` — README Python claims are consistent
  with `requires-python`.
- `compatibility.ci_python` — the GitHub Actions Python matrix covers
  the declared versions. Declared-but-untested versions are UNVERIFIED.
- `compatibility.ci_os` — operating systems mentioned in the README are
  present in the CI matrix. Mentioned-but-untested is UNVERIFIED.

## ci

- `ci.workflows` — workflows exist and are structurally sound. This
  never proves recent runs passed.
- `ci.runs_tests` — a workflow runs pytest / unittest / tox / nox.
- `ci.builds_package` — a workflow builds or installs the package.

## tests

- `tests.discovery` — test files exist; pytest/coverage configuration
  is reported as evidence.

## build

- `build.package_build` — UNVERIFIED unless `--verify-build` is passed,
  in which case the package is built in a disposable copy. See the
  security documentation before using it on untrusted code.
