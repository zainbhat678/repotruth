# Security model

RepoTruth inspects repositories that may be malicious. The design rules:

1. **Read-only by default.** A scan never modifies the target, its Git
   history, or your Python environment.
2. **No automatic execution.** README commands and project code are
   claims to compare, never instructions to run. CLI discovery parses
   the AST; it does not import scanned modules.
3. **Bounded reads.** Files are read up to a size limit (configurable),
   directory walks are capped, and VCS/venv/build directories are skipped.
   Truncation is propagated, never hidden: any check whose verdict could
   change based on the unseen remainder of a truncated README or workflow
   is downgraded from VERIFIED (or NOT_APPLICABLE) to UNVERIFIED with the
   reason attached. CONTRADICTED findings from actually-seen evidence stand.
4. **Path containment.** Symlinked files are refused, link targets that
   resolve outside the scan root are refused and reported, and on POSIX
   files are opened with `O_NOFOLLOW` so a symlink swapped in after path
   validation cannot redirect the read (validation-then-open race).
5. **Safe subprocesses.** The only subprocesses are `git rev-parse`
   (read-only) and the opt-in build check. No shell is used, timeouts
   apply, and the environment is sanitised so API keys and tokens are
   not inherited.
6. **Output safety.** Secret-looking values are redacted from reports,
   and terminal escape/control sequences are stripped from
   repository-controlled text so a crafted README cannot inject ANSI
   codes into your terminal or CI log. HTML reports escape all
   repository-controlled content and load no external assets.
7. **Pinned CI actions.** Every third-party GitHub Action in this
   repository's workflows (and the shipped examples) is pinned to a full
   commit SHA, with least-privilege `contents: read` permissions.

## The build check is not a sandbox

`--verify-build` executes the project's build backend in a disposable
copy. That is arbitrary code execution with your user privileges: it can
read your files and use your network. The sanitised environment and
timeout reduce accidents; they do not contain a malicious project. Only
use it on code you would run anyway, or inside a disposable VM/container
you control. RepoTruth does not claim container isolation is secure
merely because a container is used, and v0.1.0 does not manage one.

## Limitations

- A symlinked *directory* component swapped mid-scan is a residual race
  on all platforms; the final file component is protected atomically on
  POSIX via `O_NOFOLLOW`, and symlinked files are refused everywhere.
- The workflow reader is a YAML subset parser. A crafted workflow could
  hide matrix values from it; results would be UNVERIFIED, not false
  VERIFIED, in the cases we know about.
- Secret redaction is pattern-based and best-effort. Do not publish
  reports from private repositories without reviewing them.
- Static CLI discovery cannot see dynamically generated interfaces.
