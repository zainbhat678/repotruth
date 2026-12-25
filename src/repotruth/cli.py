"""Command-line interface.

Exit codes:
    0  scan completed, no policy violation
    1  strict mode and at least one CONTRADICTED finding
    2  invalid arguments, path or configuration
    3  internal scanner failure
"""

from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path

from . import __version__
from .config import KNOWN_CATEGORIES, load_config
from .engine import ScanError, scan
from .models import Verdict
from .reporters import render_html, render_json, render_terminal


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repotruth",
        description="Verify whether a repository actually delivers what "
        "its documentation promises. Don't trust the README. "
        "Verify it.",
    )
    parser.add_argument("--version", action="version", version=f"repotruth {__version__}")
    sub = parser.add_subparsers(dest="command")

    scan_parser = sub.add_parser("scan", help="Scan a repository (read-only, static by default).")
    scan_parser.add_argument(
        "path", nargs="?", default=".", help="Repository directory (default: .)"
    )
    scan_parser.add_argument(
        "--format", choices=("terminal", "json", "html"), default="terminal", help="Report format."
    )
    scan_parser.add_argument(
        "--output", metavar="FILE", help="Write the report to FILE instead of stdout."
    )
    scan_parser.add_argument(
        "--strict", action="store_true", help="Exit 1 if any check is CONTRADICTED."
    )
    scan_parser.add_argument(
        "--verbose", action="store_true", help="Show explanations and n/a checks."
    )
    scan_parser.add_argument(
        "--category",
        action="append",
        metavar="NAME",
        help="Only run this category (repeatable): " + ", ".join(sorted(KNOWN_CATEGORIES)),
    )
    scan_parser.add_argument(
        "--verify-build",
        action="store_true",
        help="Also build the package in a disposable copy. WARNING: this "
        "executes the project's build backend (untrusted code) with "
        "your user privileges; a temp directory is not a sandbox.",
    )

    sub.add_parser("version", help="Print the RepoTruth version.")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):
                reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2
    if args.command == "version":
        print(f"repotruth {__version__}")
        return 0
    categories: set[str] | None = None
    if args.category:
        categories = set(args.category)
        unknown = categories - KNOWN_CATEGORIES
        if unknown:
            print(f"error: unknown category: {', '.join(sorted(unknown))}", file=sys.stderr)
            return 2
    root = Path(args.path)
    try:
        config = load_config(root.resolve()) if root.is_dir() else None
        report = scan(
            root, categories=categories, verify_build_flag=args.verify_build, config=config
        )
    except ScanError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 3
    except Exception as exc:  # internal failure: report, never traceback-spam
        print(f"internal scanner failure: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3
    if args.format == "json":
        output = render_json(report)
    elif args.format == "html":
        output = render_html(report)
    else:
        output = render_terminal(report, verbose=args.verbose)
    if args.output:
        try:
            Path(args.output).write_text(output + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write report: {exc}", file=sys.stderr)
            return 2
        print(f"Report written to {args.output}", file=sys.stderr)
    else:
        print(output)
    strict = args.strict or (config.strict if config else False)
    if strict and any(r.verdict is Verdict.CONTRADICTED for r in report.results):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
