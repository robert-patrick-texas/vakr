#!/usr/bin/env python3
# /// script
# requires-python = ">=3.15"
# dependencies = []
#
# # ty checks a PEP 723 script in its own environment; this lets it resolve
# # the sibling longtests_* modules, as Python does when running the script.
# [tool.ty.environment]
# extra-paths = ["."]
# ///
# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Say which long tests must run again, and run them.

A long test takes many minutes, and most changes cannot break what it proves. So each
run is put on a record with its commit, and a map says which paths belong to which
test. ``due`` compares the record with ``HEAD`` and names the tests that must run, and
why. ``run`` builds the package from ``HEAD``, runs those tests side by side and writes
the record. A release asks ``due`` before it starts. Everything that is specific to a
project comes from ``longtests.toml`` (section 29).

Dependencies:
    longtests_config, longtests_due, longtests_run, longtests_process, longtests_record,
    longtests_git: Sibling modules; standard library only.
    External: git, the build command and the tests.

Safety:
    ``due`` only reads. ``run`` starts the configured commands, without a shell, and
    writes to its work folder and to the record in git's common folder.

Example:
    $ uv run tools/longtests/longtests.py due
    $ uv run tools/longtests/longtests.py run --all --size night
"""

import argparse
import os
import sys
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path

from longtests_config import ConfigError, load_config
from longtests_due import Judge, Verdict
from longtests_git import Git, GitError
from longtests_model import Config
from longtests_process import StoppedError, catch_stops
from longtests_record import read
from longtests_run import RunError, Runner

DEFAULT_CONFIG = Path(__file__).with_name("longtests.toml")


def say(line: str) -> None:
    """Print one line at once, so that a log shows how far a run is.

    A terminal that is gone must not keep ``run`` from stopping its tests, so a line that
    cannot be printed is dropped. The record and the logs hold the same.

    Args:
        line: The line, without the prefix.

    Returns:
        None

    Raises:
        None
    """
    with suppress(OSError):
        print(f"longtests: {line}", flush=True)


def judge_all(config: Config, git: Git, size: str) -> list[Verdict]:
    """Judge every test against ``HEAD``, and print each verdict.

    Args:
        config: The tests and the map.
        git: The repository.
        size: The size asked for.

    Returns:
        list[Verdict]: One for each test.

    Raises:
        GitError: If git fails.
        OSError: If the record cannot be read.
    """
    record = git.common_folder() / config.record
    runs, bad = read(record)
    if bad:
        say(f"line {bad} of {record} cannot be read, so it and the lines before it do not count")
    if git.dirty():
        say("the tree has changes that are not committed; only the map is read from them")
    judge = Judge(config, git, runs, git.head())
    verdicts = [judge.verdict(test, size) for test in config.tests.values()]
    for verdict in verdicts:
        state = f"DUE ({verdict.size})" if verdict.size else "not due"
        say(f"{verdict.test.name}: {state}. {verdict.reason}")
    return verdicts


def due(config: Config, git: Git, size: str) -> int:
    """Print which tests are due; the last line names them.

    Args:
        config: The tests and the map.
        git: The repository.
        size: The size asked for.

    Returns:
        int: 1 when a test is due, else 0.

    Raises:
        GitError: If git fails.
        OSError: If the record cannot be read.
    """
    names = [f"{v.test.name} ({v.size})" for v in judge_all(config, git, size) if v.size]
    if names:
        say(f"due: {', '.join(names)}. Run: {config.run_with}")
        return 1
    say(f"no long test is due at {git.head()[:12]}")
    return 0


def run(config: Config, git: Git, size: str, *, everything: bool) -> int:
    """Run the tests that are due, or every test.

    Args:
        config: The tests and the map.
        git: The repository.
        size: The size asked for.
        everything: Run every test, due or not.

    Returns:
        int: 0 when nothing was due or every test passed, else 1.

    Raises:
        ConfigError, GitError, RunError, OSError: If the run cannot start.
        StoppedError: If a signal came.
    """
    runner = Runner(config, git, os.environ, say)
    if everything:
        todo = [(test, config.fit(test, size)) for test in config.tests.values()]
    else:
        todo = [(v.test, v.size) for v in judge_all(config, git, size) if v.size]
    if not todo:
        say("no long test is due, so nothing runs")
        return 0
    good = runner.run(todo)
    say(f"{'all of them passed' if good else 'NOT all of them passed'}: {len(todo)} test(s)")
    return 0 if good else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments and do what they ask.

    Args:
        argv: Arguments without the program name; ``None`` means ``sys.argv``.

    Returns:
        int: 0, 1 when a test is due or did not pass, 2 for a usage, configuration or git
        error or a failed build, and 128 plus the signal's number after a stop.

    Raises:
        SystemExit: Raised by argparse for ``--help`` and usage errors.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    actions = parser.add_subparsers(dest="action", required=True)
    for name, text in (("due", "say which tests must run again"), ("run", "run those tests")):
        action = actions.add_parser(name, help=text)
        action.add_argument("--size", help="a size of the configuration file")
        if name == "run":
            action.add_argument("--all", action="store_true", help="run every test, due or not")
    args = parser.parse_args(argv)
    try:
        config, git = load_config(args.config), Git(args.root.resolve())
        size = args.size or config.size
        if size not in config.sizes:
            parser.error(f"--size must be one of {', '.join(config.sizes)}")
        if args.action == "due":
            return due(config, git, size)
        catch_stops()
        return run(config, git, size, everything=args.all)
    except StoppedError as exc:
        say("stopped; a test that was stopped is not on the record")
        return 128 + int(exc.args[0])
    except (ConfigError, GitError, RunError, OSError) as exc:
        print(f"longtests: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
