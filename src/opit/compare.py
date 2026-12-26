"""Compare runs taken before and after a change.

Only query counts and new N+1 suspicions can make a regression. Times are too
noisy for that and are only reported. A difference does not show its cause.
"""

import json
import statistics
from collections import Counter
from collections.abc import Sequence
from typing import Any

from opit.config import Config
from opit.detect import detect
from opit.fingerprint import fingerprint
from opit.model import Finding, Run, Verdict

# a time change is mentioned only when it passes all of these
MIN_TIME_CHANGE_SHARE = 0.3
MIN_TIME_CHANGE_SECONDS = 0.005
MIN_RUNS_FOR_TIME = 3

_N_PLUS_ONE = (Verdict.LIKELY_N_PLUS_ONE, Verdict.POSSIBLE_N_PLUS_ONE)

Workload = tuple[str, int | None]  # operation, record count


def compare(
    before: Sequence[Run], after: Sequence[Run], config: Config | None = None, allow: int = 0
) -> dict[str, Any]:
    """``allow`` is how many extra queries per workload are still accepted."""
    config = config or Config()
    old, new = _by_workload(before), _by_workload(after)
    shared = sorted(old.keys() & new.keys(), key=_order)
    only_before = sorted(old.keys() - new.keys(), key=_order)
    only_after = sorted(new.keys() - old.keys(), key=_order)
    notes = ["Odoo, PostgreSQL and data set are not recorded in the profiles, so not checked."]
    if not shared:
        comparability = "not_comparable"
    elif only_before or only_after:
        comparability = "partially_comparable"
    elif any(size is None for _, size in shared):
        comparability = "insufficient_metadata"
        notes.append("Some runs have no record count.")
    else:
        comparability = "comparable"

    workloads = [_workload(key, old[key], new[key], allow) for key in shared]
    incomplete = [
        f"{key[0]} at {key[1]}: {problem}"
        for key in shared
        if (problem := _incomplete(old[key], new[key]))
    ]
    old_findings = _findings([run for key in shared for run in old[key]], config)
    # workloads that exist only after are still checked for new N+1
    new_findings = _findings([run for key in shared + only_after for run in new[key]], config)
    findings = {
        "new": [new_findings[k] for k in sorted(new_findings.keys() - old_findings.keys())],
        "resolved": [old_findings[k] for k in sorted(old_findings.keys() - new_findings.keys())],
        "persistent": [new_findings[k] for k in sorted(new_findings.keys() & old_findings.keys())],
    }

    reasons = [
        f"{w['operation']} at {w['size']}: {w['queries_before']} -> {w['queries_after']} queries"
        for w in workloads
        if w["result"] == "more_queries"
    ]
    reasons += [
        f"new {item['verdict']} in {item['operation']} at {item['place']}"
        for item in findings["new"]
        if item["verdict"] in _N_PLUS_ONE
    ]
    better = any(w["result"] == "fewer_queries" for w in workloads) or bool(findings["resolved"])
    if not shared:
        result = "not_comparable"
    elif reasons:
        result = "mixed" if better else "regression"
    elif incomplete:
        result = "incomplete"  # never call a half recorded run an improvement
    else:
        result = "improvement" if better else "unchanged"

    return {
        "comparability": comparability,
        "result": result,
        "regression_reasons": reasons,
        "incomplete": incomplete,
        "workloads": workloads,
        "findings": findings,
        "only_before": [list(key) for key in only_before],
        "only_after": [list(key) for key in only_after],
        "notes": notes,
    }


def _order(key: Workload) -> tuple[str, int]:
    return key[0], key[1] or 0


def _by_workload(runs: Sequence[Run]) -> dict[Workload, list[Run]]:
    grouped: dict[Workload, list[Run]] = {}
    for run in runs:
        grouped.setdefault((run.operation, run.size), []).append(run)
    return grouped


def _incomplete(old: list[Run], new: list[Run]) -> str:
    """Why the runs after cannot be trusted, or an empty string."""
    if any(run.queries for run in old) and not all(run.queries for run in new):
        return "a run after has no queries"
    if max(run.skipped for run in new) > max(run.skipped for run in old):
        return "queries were skipped as unreadable after"
    unreadable = "(query that could not be read)"
    if _shapes(new)[unreadable] > _shapes(old)[unreadable]:
        return "more queries could not be read after"
    return ""


def _sql_time(run: Run) -> float | None:
    times = [query.duration for query in run.queries if query.duration is not None]
    return sum(times) if times else None


def _shapes(runs: Sequence[Run]) -> Counter[str]:
    """Most times each query shape ran in one run."""
    most: Counter[str] = Counter()
    for run in runs:
        seen: Counter[str] = Counter()
        for query in run.queries:
            try:
                seen[fingerprint(query.template).sql] += 1
            except ValueError:
                seen["(query that could not be read)"] += 1
        most |= seen
    return most


def _workload(key: Workload, old: list[Run], new: list[Run], allow: int) -> dict[str, Any]:
    old_counts = [len(run.queries) for run in old]
    new_counts = [len(run.queries) for run in new]
    before, after = max(old_counts), max(new_counts)
    if after > before + allow:
        result = "more_queries"
    elif after < before:
        result = "fewer_queries"
    else:
        result = "same"
    old_shapes, new_shapes = _shapes(old), _shapes(new)
    changes = [
        {"sql": sql, "before": old_shapes[sql], "after": new_shapes[sql]}
        for sql in sorted(old_shapes.keys() | new_shapes.keys())
        if old_shapes[sql] != new_shapes[sql]
    ]
    return {
        "operation": key[0],
        "size": key[1],
        "queries_before": before,
        "queries_after": after,
        "counts_vary": len(set(old_counts)) > 1 or len(set(new_counts)) > 1,
        "result": result,
        "changed_queries": changes,
        "time": _time(old, new),
    }


def _time(old: list[Run], new: list[Run]) -> dict[str, Any]:
    before = [run.duration for run in old]
    after = [run.duration for run in new]
    first, second = statistics.median(before), statistics.median(after)
    old_sql = [t for t in map(_sql_time, old) if t is not None]
    new_sql = [t for t in map(_sql_time, new) if t is not None]
    if min(len(before), len(after)) < MIN_RUNS_FOR_TIME:
        judgement = "too_few_runs"
    elif abs(second - first) < max(MIN_TIME_CHANGE_SECONDS, first * MIN_TIME_CHANGE_SHARE):
        judgement = "no_clear_change"
    elif min(after) > max(before):
        judgement = "slower"
    elif max(after) < min(before):
        judgement = "faster"
    else:
        judgement = "no_clear_change"  # the two ranges overlap
    return {
        "total_before": first,
        "total_after": second,
        "sql_before": statistics.median(old_sql) if old_sql else None,
        "sql_after": statistics.median(new_sql) if new_sql else None,
        "runs": [len(before), len(after)],
        "judgement": judgement,
    }


def _findings(runs: list[Run], config: Config) -> dict[tuple[str, ...], dict[str, Any]]:
    """Keyed without the line number, so moving code does not look like a change."""
    result = {}
    for finding in detect(runs, config):
        result[_identity(finding)] = {
            "operation": finding.operation,
            "verdict": str(finding.verdict),
            "severity": str(finding.severity),
            "place": _place(finding),
            "sql": finding.fingerprint,
        }
    return result


def _identity(finding: Finding) -> tuple[str, ...]:
    location = finding.location
    path, function = (location.path, location.function) if location else ("", "")
    return finding.operation, path, function, finding.fingerprint


def _place(finding: Finding) -> str:
    location = finding.location
    return f"{location.path}:{location.line}" if location else "an unknown line"


def to_json(result: dict[str, Any]) -> str:
    return json.dumps(result, sort_keys=True, indent=2, allow_nan=False)


def _cell(value: object) -> str:
    """Keep text from a profile inside one Markdown table cell, with no HTML."""
    text = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return " ".join(text.split()).replace("|", "\\|").replace("`", "'")


def to_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# Performance comparison",
        "",
        f"Result: **{result['result']}**. Comparability: **{result['comparability']}**.",
        "",
    ]
    if result["regression_reasons"]:
        lines += ["## Why it is a regression", ""]
        lines += [f"- {_cell(reason)}" for reason in result["regression_reasons"]]
        lines.append("")
    if result["incomplete"]:
        lines += ["## Incomplete runs", ""]
        lines += [f"- {_cell(item)}" for item in result["incomplete"]]
        lines.append("")
    lines += [
        "## Workloads",
        "",
        "| Operation | Records | Queries before | Queries after | ms before | ms after | Time |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in result["workloads"]:
        time = item["time"]
        lines.append(
            f"| {_cell(item['operation'])} | {_cell(item['size'] or 'not given')} "
            f"| {item['queries_before']} | {item['queries_after']} "
            f"| {time['total_before'] * 1000:.1f} | {time['total_after'] * 1000:.1f} "
            f"| {time['judgement']} |"
        )
    for name, title in (("new", "New"), ("resolved", "Resolved"), ("persistent", "Still there")):
        lines += ["", f"## {title} findings: {len(result['findings'][name])}", ""]
        lines += [
            f"- {item['verdict']} in {_cell(item['operation'])} at {_cell(item['place'])}"
            for item in result["findings"][name]
        ]
    for name, title in (("only_before", "before"), ("only_after", "after")):
        if result[name]:
            listed = ", ".join(f"{_cell(op)} at {size}" for op, size in result[name])
            lines += ["", f"Only in the {title} runs, not compared: {listed}"]
    lines += ["", "## Limits", ""] + [f"- {note}" for note in result["notes"]]
    lines.append("- A difference does not prove what caused it.")
    return "\n".join(lines) + "\n"
