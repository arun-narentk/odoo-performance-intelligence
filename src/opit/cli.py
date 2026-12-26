"""The ``opit`` command."""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from opit import __version__, compare
from opit.config import LOG_LEVELS, Config, load_config
from opit.ingestion import load_profile, size_from_name
from opit.logs import configure_logging
from opit.model import Run, ValidationError
from opit.plan import load_plan, to_dict
from opit.report import build, write, write_files

EXIT_OK = 0
EXIT_REGRESSION = 1
EXIT_BAD_INPUT = 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="opit", description="Find repeated queries and likely N+1 in Odoo 20 profiles."
    )
    parser.add_argument("--version", action="version", version=f"opit {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    analyze = commands.add_parser(
        "analyze",
        help="analyse profiler files and write a report",
        epilog="example: opit analyze read_10.json read_100.json --sizes 10,100",
    )
    analyze.add_argument("paths", nargs="+", type=Path, help="profile files, or folders of them")
    analyze.add_argument(
        "--sizes",
        help="record count of each file, comma separated (default: from <name>_<size>_<run>.json)",
    )
    analyze.add_argument("--out", type=Path, help="report folder (default: opit-report)")
    analyze.add_argument("--no-source", action="store_true", help="leave source lines out")
    difference = commands.add_parser(
        "compare",
        help="compare profiles taken before and after a change",
        epilog="example: opit compare before/ after/ --fail-on-regression",
    )
    difference.add_argument("before", type=Path, help="folder of profiles, or one file")
    difference.add_argument("after", type=Path, help="folder of profiles, or one file")
    difference.add_argument("--out", type=Path, help="report folder (default: opit-report)")
    difference.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="exit 1 on more queries or a new N+1 suspicion, 2 if runs are missing or incomplete",
    )
    difference.add_argument(
        "--allow", type=int, default=0, help="extra queries per workload still accepted"
    )
    check = commands.add_parser("validate", help="say whether profiler files can be analysed")
    check.add_argument("paths", nargs="+", type=Path, help="profile files, or folders of them")
    explain = commands.add_parser(
        "plan",
        help="read a saved EXPLAIN (FORMAT JSON) plan",
        epilog="example: opit plan explain.json --out report",
    )
    explain.add_argument("path", type=Path, help="JSON output of EXPLAIN (FORMAT JSON)")
    explain.add_argument("--out", type=Path, help="also write plan.json into this folder")
    for command in (analyze, difference, check, explain):
        command.add_argument("--config", type=Path, help="TOML settings file")
        command.add_argument("--log-level", choices=LOG_LEVELS)
        command.add_argument("--debug", action="store_true", help="show the full error trace")
    return parser


def _files(paths: Sequence[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            found = sorted(path.glob("*.json"))
            if not found:
                raise ValidationError(f"{path}: no .json files in this folder")
            files += found
        else:
            files.append(path)
    return files


def _sizes(text: str | None, files: Sequence[Path]) -> list[int | None]:
    if text is None:
        return [size_from_name(path) for path in files]
    try:
        sizes = [int(part) for part in text.split(",")]
    except ValueError:
        raise ValidationError("--sizes: expected whole numbers, such as 10,100") from None
    if len(sizes) != len(files):
        raise ValidationError(f"--sizes: {len(sizes)} numbers for {len(files)} files")
    return list(sizes)


def _config(arguments: argparse.Namespace) -> Config:
    """Command line wins over the settings file, which wins over the defaults."""
    config = load_config(arguments.config) if arguments.config else Config()
    if getattr(arguments, "out", None):
        config = replace(config, output_dir=arguments.out)
    if getattr(arguments, "no_source", False):
        config = replace(config, include_source=False)
    if arguments.log_level:
        config = replace(config, log_level=arguments.log_level)
    return config


def _analyze(arguments: argparse.Namespace) -> int:
    config = _config(arguments)
    configure_logging(config.log_level)
    files = _files(arguments.paths)
    runs: list[Run] = [
        load_profile(path, config.max_input_bytes, size)
        for path, size in zip(files, _sizes(arguments.sizes, files), strict=True)
    ]
    report = build(runs, config)
    _, page = write(report, config.output_dir)

    queries = sum(len(run.queries) for run in runs)
    lines = [f"{len(runs)} run(s), {queries} queries, {len(report['findings'])} finding(s)"]
    if any(run.size is None for run in runs):
        lines.append("Record counts are unknown for some files, so growth cannot be checked.")
    for item in report["findings"]:
        location = item["location"]
        place = f"{location['path']}:{location['line']}" if location else "line unknown"
        counts = "/".join(str(count) for count in item["evidence"]["counts"])
        lines.append(f"  {item['verdict']:22} {item['severity']:6} {counts:>12} queries  {place}")
    lines.append(f"Report: {page}")
    sys.stdout.write("\n".join(lines) + "\n")
    return EXIT_OK


def _load(paths: Sequence[Path], config: Config) -> list[Run]:
    files = _files(paths)
    return [load_profile(path, config.max_input_bytes, size_from_name(path)) for path in files]


def _compare(arguments: argparse.Namespace) -> int:
    config = _config(arguments)
    configure_logging(config.log_level)
    if arguments.allow < 0:
        raise ValidationError("--allow: cannot be below 0")
    result = compare.compare(
        _load([arguments.before], config),
        _load([arguments.after], config),
        config,
        arguments.allow,
    )
    page = config.output_dir / "compare.md"
    write_files(
        {
            config.output_dir / "compare.json": compare.to_json(result) + "\n",
            page: compare.to_markdown(result),
        }
    )
    lines = [f"Result: {result['result']} ({result['comparability']})"]
    lines += [
        f"  {w['operation']} at {w['size']}: {w['queries_before']} -> {w['queries_after']} queries"
        for w in result["workloads"]
    ]
    found = result["findings"]
    lines.append(f"Findings: {len(found['new'])} new, {len(found['resolved'])} resolved")
    lines += [f"  regression: {reason}" for reason in result["regression_reasons"]]
    lines += [f"  incomplete: {item}" for item in result["incomplete"]]
    lines.append(f"Report: {page}")
    sys.stdout.write("\n".join(lines) + "\n")

    if not arguments.fail_on_regression:
        return EXIT_OK
    if result["regression_reasons"]:
        return EXIT_REGRESSION
    # a missing workload must not pass quietly
    if result["comparability"] == "not_comparable" or result["only_before"] or result["incomplete"]:
        sys.stderr.write("opit: cannot pass, runs after are missing or incomplete\n")
        return EXIT_BAD_INPUT
    return EXIT_OK


def _validate(arguments: argparse.Namespace) -> int:
    config = _config(arguments)
    configure_logging(config.log_level)
    bad = 0
    for path in _files(arguments.paths):
        try:
            run = load_profile(path, config.max_input_bytes, size_from_name(path))
        except ValidationError as error:
            bad += 1
            sys.stdout.write(f"cannot analyse: {error}\n")
            continue
        size = run.size if run.size is not None else "unknown"
        sys.stdout.write(
            f"ok: {path}: {len(run.queries)} queries, {run.skipped} skipped, records {size}\n"
        )
    return EXIT_BAD_INPUT if bad else EXIT_OK


def _plan(arguments: argparse.Namespace) -> int:
    config = _config(arguments)
    configure_logging(config.log_level)
    report = load_plan(arguments.path, config.max_input_bytes)
    real = "real run figures" if report.analyzed else "estimates only"
    lines = [f"{report.nodes} plan node(s), {real}, {len(report.notes)} note(s)"]
    for note in report.notes:
        lines.append(f"  {note.rule}: {note.node} {note.relation}".rstrip())
        lines.append(f"    {note.observed}. {note.investigate}")
    if not report.analyzed:
        lines.append("Without ANALYZE, row counts and sorts cannot be checked.")
    if arguments.out:
        target = arguments.out / "plan.json"
        write_files({target: json.dumps(to_dict(report), indent=2, sort_keys=True) + "\n"})
        lines.append(f"Report: {target}")
    sys.stdout.write("\n".join(lines) + "\n")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        handlers = {"analyze": _analyze, "compare": _compare, "validate": _validate, "plan": _plan}
        return handlers[arguments.command](arguments)
    except (ValidationError, OSError) as error:
        if arguments.debug:
            raise
        sys.stderr.write(f"opit: {error}\n")
        return EXIT_BAD_INPUT
