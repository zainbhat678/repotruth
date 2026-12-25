"""Terminal, JSON and HTML reporters. HTML is self-contained and every
repository-controlled string is escaped before rendering."""

from __future__ import annotations

import html
import json
import os
import sys
from collections import OrderedDict

from . import __version__
from .models import ScanReport, Verdict

_SYMBOLS = {
    Verdict.VERIFIED: "✓",
    Verdict.CONTRADICTED: "✗",
    Verdict.UNVERIFIED: "?",
    Verdict.NOT_APPLICABLE: "–",
}
_COLOURS = {
    Verdict.VERIFIED: "32",
    Verdict.CONTRADICTED: "31",
    Verdict.UNVERIFIED: "33",
    Verdict.NOT_APPLICABLE: "90",
}


def _use_colour() -> bool:
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"


def _paint(text: str, verdict: Verdict, colour: bool) -> str:
    if not colour:
        return text
    return f"\033[{_COLOURS[verdict]}m{text}\033[0m"


def render_terminal(report: ScanReport, verbose: bool = False) -> str:
    colour = _use_colour()
    score = report.score
    lines: list[str] = []
    lines.append(f"RepoTruth — {report.project_name}")
    lines.append(f"Path: {report.root}")
    if report.commit:
        lines.append(f"Commit: {report.commit[:12]}")
    score_text = "n/a (nothing decided)" if score.score is None else f"{score.score:.0f}/100"
    lines.append(
        f"Consistency score: {score_text}   "
        f"Coverage: {score.coverage * 100:.0f}% of applicable checks decided"
    )
    lines.append(
        f"✓ {score.verified} verified   ✗ {score.contradicted} contradicted   "
        f"? {score.unverified} unverified   – {score.not_applicable} n/a"
    )
    lines.append("")
    grouped: OrderedDict[str, list] = OrderedDict()
    for result in report.results:
        grouped.setdefault(result.category, []).append(result)
    for category, results in grouped.items():
        lines.append(category.upper())
        for result in results:
            if result.verdict is Verdict.NOT_APPLICABLE and not verbose:
                continue
            symbol = _paint(_SYMBOLS[result.verdict], result.verdict, colour)
            where = ""
            if result.file_path:
                where = f" ({result.file_path}"
                if result.line_number:
                    where += f":{result.line_number}"
                where += ")"
            lines.append(f"  {symbol} [{result.verdict.value}] {result.message}{where}")
            if verbose and result.explanation:
                lines.append(f"      {result.explanation}")
            if result.recommendation and result.verdict is not Verdict.VERIFIED:
                lines.append(f"      → {result.recommendation}")
        lines.append("")
    lines.append(
        f"Scanned in {report.duration_seconds:.2f}s. UNVERIFIED means not checked, not passed."
    )
    return "\n".join(lines)


def render_json(report: ScanReport) -> str:
    return json.dumps(report.to_dict(__version__), indent=2, ensure_ascii=False)


_HTML_CSS = """
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;
background:#0f1419;color:#e6edf3}
main{max-width:920px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:28px;margin:0 0 4px}.sub{color:#9fb0c0;margin:0 0 24px}
.cards{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:24px}
.card{background:#161d26;border:1px solid #26313f;border-radius:10px;
padding:16px 20px;min-width:130px}
.card .big{font-size:30px;font-weight:700}.card .label{color:#9fb0c0;font-size:13px}
table{width:100%;border-collapse:collapse;background:#161d26;border-radius:10px;
overflow:hidden}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid #26313f;
vertical-align:top;font-size:14px}
th{color:#9fb0c0;font-weight:600}
.v-VERIFIED{color:#3fb950;font-weight:700}.v-CONTRADICTED{color:#f85149;font-weight:700}
.v-UNVERIFIED{color:#d29922;font-weight:700}.v-NOT_APPLICABLE{color:#8b98a5;font-weight:700}
.meta{color:#9fb0c0;font-size:13px;margin-top:24px}
code{background:#0d1117;padding:1px 5px;border-radius:4px}
@media(max-width:640px){th:nth-child(3),td:nth-child(3){display:none}}
"""


def render_html(report: ScanReport) -> str:
    score = report.score
    esc = html.escape
    score_text = "n/a" if score.score is None else f"{score.score:.0f}/100"
    rows = []
    for r in report.results:
        where = esc(r.file_path or "")
        if r.line_number:
            where += f":{r.line_number}"
        evidence = "<br>".join(esc(e.description) for e in r.evidence)
        rows.append(
            f'<tr><td class="v-{r.verdict.value}">{esc(r.verdict.value)}</td>'
            f"<td>{esc(r.category)}</td><td>{esc(r.severity.value)}</td>"
            f"<td><strong>{esc(r.title)}</strong><br>{esc(r.message)}"
            + (f"<br><em>{esc(r.explanation)}</em>" if r.explanation else "")
            + (f"<br>→ {esc(r.recommendation)}" if r.recommendation else "")
            + f"</td><td>{where}<br>{evidence}</td></tr>"
        )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RepoTruth report — {esc(report.project_name)}</title>
<style>{_HTML_CSS}</style></head><body><main>
<h1>RepoTruth — {esc(report.project_name)}</h1>
<p class="sub">Don&rsquo;t trust the README. Verify it.</p>
<div class="cards">
<div class="card"><div class="big">{score_text}</div>
<div class="label">consistency score</div></div>
<div class="card"><div class="big">{score.coverage * 100:.0f}%</div>
<div class="label">coverage decided</div></div>
<div class="card"><div class="big">{score.verified}</div>
<div class="label">verified</div></div>
<div class="card"><div class="big">{score.contradicted}</div>
<div class="label">contradicted</div></div>
<div class="card"><div class="big">{score.unverified}</div>
<div class="label">unverified</div></div>
</div>
<table><thead><tr><th>Verdict</th><th>Category</th><th>Severity</th>
<th>Finding</th><th>Evidence</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<p class="meta">Scanned {esc(report.started_at)} · path <code>{esc(report.root)}</code>
· commit <code>{esc(report.commit or "unknown")}</code>
· RepoTruth {esc(__version__)} · UNVERIFIED means not checked, not passed.
The score is not a security certification.</p>
</main></body></html>
"""
