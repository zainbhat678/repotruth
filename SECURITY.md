# Security Policy

RepoTruth scans untrusted repositories, so security reports are taken
seriously.

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | Yes |

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's
private vulnerability reporting on this repository (Security tab →
"Report a vulnerability") once the repository is public. Include:

- what an attacker-controlled repository could make RepoTruth do,
- a minimal example repository or file that triggers it,
- the RepoTruth version and your operating system.

You should receive an acknowledgement within a week. Please give us a
reasonable window to fix the issue before public disclosure.

## Scope

In scope: code execution, path traversal, secret leakage into reports,
HTML injection in reports, and denial of service via crafted files
during a default (static) scan.

Out of scope: anything requiring `--verify-build`, which intentionally
executes the project's build backend and is documented as not a sandbox.
