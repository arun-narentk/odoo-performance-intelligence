"""Turn findings and query groups into JSON and a single HTML file.

Every value put into HTML is escaped. The page has no script and loads nothing.
"""

import json
import os
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from html import escape
from pathlib import Path
from typing import Any

from opit import __version__
from opit.config import Config
from opit.detect import detect
from opit.hotspots import hotspots
from opit.model import Run
from opit.summary import summarize

TOP_QUERIES = 10

LIMITS = (
    "SQL counts cannot prove N+1. Check each finding against the code.",
    "Per record lookups whose values repeat may be reported only as repeated queries.",
    "Field names, cache hits and database query plans are not analysed.",
    "Times come from runs with the profiler on and vary from run to run.",
)

_STYLE = """
body{font:15px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:60rem;padding:0 1rem;
color:#1c1c1c;background:#fff}
table{border-collapse:collapse;width:100%;margin:.5rem 0}
th,td{border:1px solid #ccc;padding:.3rem .5rem;text-align:left;vertical-align:top}
code{font-size:.85em;word-break:break-word}
article{border:1px solid #ccc;border-radius:6px;padding:0 1rem;margin:1rem 0}
@media(prefers-color-scheme:dark){body{color:#e6e6e6;background:#181818}
th,td,article{border-color:#444}}
"""


def build(runs: Sequence[Run], config: Config) -> dict[str, Any]:
    findings = [asdict(f) for f in [*detect(runs, config), *hotspots(runs, config)]]
    summary = summarize(runs, config.min_repeats)
    if not config.include_source:
        for family in summary["families"]:
            family["examples"] = []
    return {
        "opit_version": __version__,
        "rules_version": summary["rules_version"],
        "runs": summary["runs"],
        "unreadable_queries": summary["unreadable_queries"],
        "findings": findings,
        "queries": summary["families"],
        "limitations": list(LIMITS),
    }


def to_json(report: dict[str, Any]) -> str:
    return json.dumps(report, sort_keys=True, indent=2, allow_nan=False)


def _text(value: object) -> str:
    return escape(str(value), quote=True)


def _milliseconds(seconds: float | None) -> str:
    return "not recorded" if seconds is None else f"{seconds * 1000:.2f} ms"


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """Cells must already be escaped."""
    top = "".join(f"<th>{_text(name)}</th>" for name in head)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><tr>{top}</tr>{body}</table>"


def _list(items: Sequence[str]) -> str:
    return "<ul>" + "".join(f"<li>{_text(item)}</li>" for item in items) + "</ul>"


def _finding(item: dict[str, Any]) -> str:
    evidence = item["evidence"]
    location = item["location"]
    place = "unknown"
    if location:
        place = f"{location['path']}:{location['line']} in {location['function']}"
    source = location["source"] if location else ""
    sized = evidence["growth"] is not None
    numbers = _table(
        ["Records", "Queries", "Different values", "SQL time"],
        [
            [
                _text(size if sized else "not given"),
                _text(count),
                _text(distinct),
                _text(_milliseconds(time)),
            ]
            for size, count, distinct, time in zip(
                evidence["sizes"],
                evidence["counts"],
                evidence["distinct_values"],
                evidence["sql_time"],
                strict=True,
            )
        ],
    )
    parts = [
        f"<article><h3>{_text(item['title'])}</h3>",
        f"<p><b>{_text(item['verdict'])}</b>, severity {_text(item['severity'])}, "
        f"confidence {_text(item['confidence'])}, id {_text(item['id'])}</p>",
        f"<p>{_text(item['description'])}</p>",
        f"<p>Line: <code>{_text(place)}</code></p>",
        f"<p><code>{_text(source)}</code></p>" if source else "",
        numbers,
        f"<p>Query shape: <code>{_text(item['fingerprint'])}</code></p>",
        "<p>Evidence that matched:</p>" + _list(item["matched"]),
        "<p>Evidence missing:</p>" + _list(item["missing"]) if item["missing"] else "",
        f"<p><b>Investigate:</b> {_text(item['investigate'])}</p>",
        f"<p><b>Possible change:</b> {_text(item['optimise'])}</p>",
        f"<p><b>Risk:</b> {_text(item['functional_risk'])}</p>",
        "<p><b>To verify:</b> record the same operation at the same record counts after the "
        "change and compare the query counts.</p></article>",
    ]
    return "".join(parts)


def to_html(report: dict[str, Any]) -> str:
    runs = _table(
        ["Operation", "Records", "Queries", "Skipped"],
        [
            [
                _text(run["operation"]),
                _text(run["size"] or "not given"),
                _text(run["queries"]),
                _text(run["skipped"]),
            ]
            for run in report["runs"]
        ],
    )
    queries = _table(
        ["Count in all runs", "Total SQL time", "Query shape"],
        [
            [
                _text(query["count"]),
                _text(_milliseconds(query["total_time"])),
                f"<code>{_text(query['sql'])}</code>",
            ]
            for query in report["queries"][:TOP_QUERIES]
        ],
    )
    findings = "".join(_finding(item) for item in report["findings"])
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>OPIT report</title><style>{_STYLE}</style></head><body>"
        "<h1>Odoo performance report</h1>"
        f"<p>OPIT {_text(report['opit_version'])}. Findings: {len(report['findings'])}. "
        f"Queries that could not be read: {_text(report['unreadable_queries'])}.</p>"
        f"<h2>Findings</h2>{findings or '<p>No finding.</p>'}"
        f"<h2>Most frequent queries</h2>{queries}"
        f"<h2>Runs</h2>{runs}"
        f"<h2>Limits</h2>{_list(report['limitations'])}"
        "</body></html>\n"
    )


def write(report: dict[str, Any], folder: Path) -> tuple[Path, Path]:
    """Write ``report.json`` and ``report.html``."""
    targets = (folder / "report.json", folder / "report.html")
    write_files(dict(zip(targets, (to_json(report) + "\n", to_html(report)), strict=True)))
    return targets


def write_files(files: dict[Path, str]) -> None:
    """Each file is complete or unchanged."""
    for target, text in files.items():
        folder = target.parent
        folder.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=folder, prefix=".opit-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(text)
            os.replace(name, target)
        finally:
            Path(name).unlink(missing_ok=True)
