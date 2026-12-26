"""Machine readable view of grouped queries."""

import json
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from opit.aggregate import QueryFamily, aggregate
from opit.fingerprint import RULES_VERSION
from opit.model import Run


def summarize(runs: Sequence[Run], min_repeats: int = 5, top: int = 10) -> dict[str, Any]:
    """``repeated_within_a_run`` lists patterns to look at. It does not say N+1."""
    result = aggregate(runs)
    families = result.families
    timed = [family for family in families if family.total_time is not None]

    def ids(chosen: Sequence[QueryFamily]) -> list[str]:
        return [family.fingerprint for family in chosen[:top]]

    return {
        "rules_version": RULES_VERSION,
        "runs": [
            {
                "operation": run.operation,
                "size": run.size,
                "queries": len(run.queries),
                "skipped": run.skipped,
            }
            for run in runs
        ],
        "unreadable_queries": result.unreadable,
        "families": [asdict(family) for family in families],
        "most_frequent": ids(families),
        "highest_total_time": ids(sorted(timed, key=lambda f: -(f.total_time or 0))),
        "highest_average_time": ids(sorted(timed, key=lambda f: -(f.average_time or 0))),
        "in_more_than_one_run": [f.fingerprint for f in families if len(f.counts_by_run) > 1],
        "repeated_within_a_run": [
            {
                "fingerprint": f.fingerprint,
                "most_in_one_run": max(f.counts_by_run.values()),
                "distinct_values": f.distinct_values,
            }
            for f in families
            if max(f.counts_by_run.values()) >= min_repeats
        ],
    }


def to_json(summary: dict[str, Any]) -> str:
    return json.dumps(summary, sort_keys=True, indent=2, allow_nan=False)
