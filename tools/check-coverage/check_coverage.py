# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Fail when a critical module's branch coverage drops under a floor.

A project's coverage total can stay high while the few modules that matter
most lose their tests. This gate reads the coverage data that the test run
already wrote, through coverage.py's own JSON report, and judges each listed
module alone by its branch figure: covered branches over all branches,
without the lines that coverage's total mixes in. A listed module that the
data does not hold fails too, so a move or a rename cannot drop it from the
gate. It is portable: the modules and the floor come from
``[tool.check-coverage]``, and nothing is imported from the project.

Dependencies:
    subprocess: Runs ``python -m coverage json`` with this interpreter (an
        argument list, no shell), so the coverage.py that wrote the data
        reads it.
    tomllib, json: Read the configuration and the report.

Safety:
    Read-only. coverage.py finds the data file as it always does:
    ``COVERAGE_FILE``, its own configuration, or ``.coverage``.

Example:
    $ uv run python tools/check-coverage/check_coverage.py
    check-coverage: 6 critical modules at or above 95% branch coverage
"""

import argparse
import json
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TABLE = "check-coverage"


@dataclass(frozen=True, slots=True)
class Config:
    """What the gate checks.

    Attributes:
        modules: Source files, relative to the project root.
        fail_under: The lowest branch coverage allowed, in percent.
    """

    modules: tuple[str, ...]
    fail_under: float


def load_config(path: Path) -> Config:
    """Read ``[tool.check-coverage]`` from a TOML file.

    Args:
        path: The file, such as ``pyproject.toml``.

    Returns:
        Config: The modules and the floor.

    Raises:
        OSError: If the file cannot be read.
        ValueError: If the TOML or the table is invalid, so a typo can't weaken the gate.
    """
    table = tomllib.loads(path.read_text(encoding="utf-8")).get("tool", {}).get(TABLE, {})
    where = f"{path}: [tool.{TABLE}]"
    unknown = sorted(set(table) - {"modules", "fail-under"})
    if unknown:
        raise ValueError(f"{where}: unknown key {', '.join(unknown)}")
    modules, floor = table.get("modules"), table.get("fail-under")
    if not isinstance(modules, list) or not modules or not all(_is_path(m) for m in modules):
        raise ValueError(f"{where}: modules must be a list of file paths, without commas")
    if isinstance(floor, bool) or not isinstance(floor, int | float) or not 0 <= floor <= 100:
        raise ValueError(f"{where}: fail-under must be a number from 0 to 100")
    return Config(tuple(modules), float(floor))


def _is_path(value: object) -> bool:
    """Tell whether a configured module is a usable path.

    Args:
        value: One entry of ``modules``.

    Returns:
        bool: A non-empty string without a comma, which coverage's
        ``--include`` list would split.

    Raises:
        None
    """
    return isinstance(value, str) and bool(value.strip()) and "," not in value


def read_report(modules: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    """Ask coverage.py for the figures of the given modules.

    Args:
        modules: Source files, relative to the current directory.

    Returns:
        dict[str, dict[str, Any]]: Each reported file's ``summary``, by resolved path.

    Raises:
        RuntimeError: If coverage.py fails, for example when there is no data
            file, or if the data was measured without branches.
    """
    done = subprocess.run(  # noqa: S603 - this interpreter, an argument list, no shell
        [sys.executable, "-m", "coverage", "json", "-q", "-o", "-", "--include", ",".join(modules)],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        said = (done.stderr.strip() or done.stdout.strip()).splitlines()
        raise RuntimeError(said[-1] if said else f"coverage exited with {done.returncode}")
    report = json.loads(done.stdout)
    if not report.get("meta", {}).get("branch_coverage"):
        raise RuntimeError("the coverage data has no branches: measure with branch = true")
    return {str(Path(name).resolve()): body["summary"] for name, body in report["files"].items()}


def shortfalls(config: Config, report: dict[str, dict[str, Any]]) -> list[str]:
    """Name each module under the floor, or missing from the data.

    A module with no branches has nothing to miss, so it passes.

    Args:
        config: The modules and the floor.
        report: Summaries by resolved path, from ``read_report``.

    Returns:
        list[str]: One line for each problem, in the configured order.

    Raises:
        None
    """
    problems: list[str] = []
    for module in config.modules:
        summary = report.get(str(Path(module).resolve()))
        if summary is None:
            problems.append(f"{module}: not in the coverage data (moved, renamed, or never run)")
            continue
        covered, total = summary["covered_branches"], summary["num_branches"]
        if covered * 100 < config.fail_under * total:
            problems.append(
                f"{module}: branch coverage {covered}/{total} ({100 * covered / total:.1f}%), "
                f"under {config.fail_under:g}%"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the gate.

    Args:
        argv: Command-line arguments without the program name.

    Returns:
        int: 0 when every module meets the floor, 1 when one does not, 2 on a
        usage or configuration error, or when coverage.py fails.

    Raises:
        None
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("pyproject.toml"),
                        help=f"TOML file with a [tool.{TABLE}] table")  # fmt: skip
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        report = read_report(config.modules)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"check-coverage: {exc}", file=sys.stderr)
        return 2
    problems = shortfalls(config, report)
    for problem in problems:
        print(problem)
    count, floor = len(config.modules), f"{config.fail_under:g}%"
    if problems:
        print(f"check-coverage: {len(problems)} of {count} critical modules under {floor} "
              "branch coverage")  # fmt: skip
        return 1
    print(f"check-coverage: {count} critical modules at or above {floor} branch coverage")
    return 0


if __name__ == "__main__":
    sys.exit(main())
