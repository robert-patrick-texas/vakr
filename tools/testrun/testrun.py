# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Run pytest on as many workers as the host has free, on all or the changed tests.

A serial test suite makes every small change wait for the whole run. This
entry point runs pytest with pytest-xdist on one worker per idle CPU, as far
as free memory and a cap allow, and waits a bounded time when the host is
busy (``testrun_load``). With ``--changed`` it runs only the test files that
cover the files changed since a base ref (``testrun_select``), and every
test whenever a change cannot be mapped. Arguments after ``--`` go to pytest
unchanged. ``--print-workers`` prints the worker count and runs no test, so a
caller can measure the host before it starts other work beside the tests.
Every project value comes from ``[tool.testrun]`` and pytest's own
``[tool.pytest.ini_options]`` in ``pyproject.toml``.

Dependencies:
    argparse, subprocess: Read the command line; run git and pytest without
        a shell.
    testrun_config, testrun_load, testrun_select: Settings, worker count,
        and test selection.
    testrun_plugin: pytest loads it by name (``-p``), so its processes exit
        at once; it must be on pytest's ``pythonpath``.

Safety:
    Runs only ``python -m pytest`` with the interpreter running this script.
    Every wait is bounded (``max-wait-seconds``).

Example:
    $ uv run python tools/testrun/testrun.py -- --cov --cov-fail-under=90
    testrun: 8 workers (30.2 of 32 CPUs idle, 370 GiB memory free)
    $ uv run python tools/testrun/testrun.py --changed
    testrun: changed files: 3; test files selected: 12
    $ uv run python tools/testrun/testrun.py --print-workers
    testrun: 8 workers (30.2 of 32 CPUs idle, 370 GiB memory free)
    8
"""

import argparse
import subprocess
import sys
from pathlib import Path

from testrun_config import Config, ConfigError, load_config
from testrun_load import wait_for_workers
from testrun_select import Selection, select


def _git(repo: Path, *args: str) -> str:
    """Run one read-only git command.

    Args:
        repo: The repository root.
        *args: git arguments.

    Returns:
        str: The command's output.

    Raises:
        subprocess.CalledProcessError: If git fails, for example on an unknown ref.
    """
    return subprocess.run(  # noqa: S603 - fixed git arguments, no shell
        ["git", "-C", str(repo), *args],  # noqa: S607 - git from PATH, as check-version
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def changed_files(repo: Path, base: str) -> tuple[set[str], set[str]]:
    """List the files changed since the merge base of HEAD and ``base``.

    Args:
        repo: The repository root.
        base: The ref to compare with, such as ``origin/main``.

    Returns:
        tuple[set[str], set[str]]: Present (changed, added, or untracked)
        files, and deleted files, relative to ``repo``. A rename is both.

    Raises:
        subprocess.CalledProcessError: If git fails.
    """
    merge_base = _git(repo, "merge-base", "HEAD", base).strip()
    diff = ("diff", "-z", "--name-only", "--no-renames", merge_base)
    present = _git(repo, *diff, "--diff-filter=d") + _git(
        repo, "ls-files", "-z", "--others", "--exclude-standard"
    )
    deleted = _git(repo, *diff, "--diff-filter=D")
    return set(filter(None, present.split("\0"))), set(filter(None, deleted.split("\0")))


def log(message: str) -> None:
    """Write one ``testrun:`` line to stderr.

    Args:
        message: The line, without the prefix.

    Returns:
        None

    Raises:
        None
    """
    print(f"testrun: {message}", file=sys.stderr, flush=True)


def command(workers: int, config: Config, selection: Selection, extra: list[str]) -> list[str]:
    """Build the pytest command line, with ``testrun_plugin`` loaded.

    Args:
        workers: Worker processes; 1 runs pytest without xdist (``-n 0``).
        config: The ``dist`` mode for pytest-xdist.
        selection: The test files, or every test.
        extra: Arguments given after ``--``.

    Returns:
        list[str]: The argument vector.

    Raises:
        None
    """
    spread = ["-n", str(workers), "--dist", config.dist] if workers > 1 else ["-n", "0"]
    base = [sys.executable, "-m", "pytest", "-p", "testrun_plugin"]
    return [*base, *spread, *extra, *selection.tests]


def _positive(text: str) -> int:
    """Parse a worker count of at least 1.

    Args:
        text: The command-line value.

    Returns:
        int: The count.

    Raises:
        argparse.ArgumentTypeError: If it is not a whole number of at least 1.
    """
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"not a worker count: {text!r}")
    return int(text)


def parse_args(argv: list[str] | None) -> tuple[argparse.Namespace, list[str]]:
    """Split the command line into testrun's options and pytest's arguments.

    Args:
        argv: Arguments without the program name; ``sys.argv[1:]`` if None.

    Returns:
        tuple[argparse.Namespace, list[str]]: The options, and the arguments after ``--``.

    Raises:
        SystemExit: On a usage error (status 2).
    """
    args = sys.argv[1:] if argv is None else argv
    cut = args.index("--") if "--" in args else len(args)
    own, extra = args[:cut], args[cut + 1 :]
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--config", type=Path, default=Path("pyproject.toml"), help="TOML file")
    parser.add_argument(
        "--workers", type=_positive, help="use this many workers; skip the load check"
    )
    parser.add_argument("--changed", action="store_true", help="run only the changed areas' tests")
    parser.add_argument("--base", help="git ref to compare with (default: the configured base)")
    parser.add_argument(
        "--print-workers", action="store_true", help="print the worker count; run no test"
    )
    return parser.parse_args(own), extra


def _changed(repo: Path, config: Config, base: str | None) -> Selection:
    """Select the tests for the changes since ``base`` or the configured ref.

    Args:
        repo: The repository root: the folder of the config file.
        config: The mapping rules.
        base: A ref given on the command line, or None.

    Returns:
        Selection: The tests, or every test with the reason.

    Raises:
        subprocess.CalledProcessError: If git fails, for example on an unknown ref.
    """
    rules = config.rules if base is None else config.with_base(base).rules
    return select(repo, rules, *changed_files(repo, rules.base))


def main(argv: list[str] | None = None) -> int:
    """Run ``run``, and stop quietly with status 130 on Ctrl-C.

    Args:
        argv: Arguments without the program name; ``sys.argv[1:]`` if None.

    Returns:
        int: ``run``'s status, or 130 when interrupted.

    Raises:
        SystemExit: On a usage error (status 2).
    """
    try:
        return run(argv)
    except KeyboardInterrupt:
        log("interrupted")
        return 130


def run(argv: list[str] | None) -> int:
    """Choose the tests and the workers, then run pytest.

    Args:
        argv: Arguments without the program name; ``sys.argv[1:]`` if None.

    Returns:
        int: pytest's exit status; 0 when no test covers the changes or with
        ``--print-workers``; 2 on a configuration or git error, or when the
        host cannot be measured.

    Raises:
        SystemExit: On a usage error (status 2).
        KeyboardInterrupt: On Ctrl-C.
    """
    opts, extra = parse_args(argv)
    try:
        config = load_config(opts.config)
        selection = Selection((), everything=True, reason="")
        if opts.changed:
            selection = _changed(opts.config.resolve().parent, config, opts.base)
    except subprocess.CalledProcessError as exc:
        log(f"error: git failed: {exc.stderr.strip() or exc}")
        return 2
    except (ConfigError, OSError) as exc:
        log(f"error: {exc}")
        return 2
    if opts.changed:
        log(selection.reason)
    if not selection.everything and not selection.tests:
        return 0
    try:
        workers = opts.workers or wait_for_workers(config.limits, log)
    except (OSError, ValueError) as exc:
        log(f"error: cannot measure the host ({exc}); give the count with --workers")
        return 2
    if not selection.everything and workers > len(selection.tests):
        workers = len(selection.tests)  # a worker with no file to run only costs a start
        log(f"{workers} workers: one for each selected test file")
    if opts.print_workers:
        print(workers)  # the count alone on stdout; every log line goes to stderr
        return 0
    return subprocess.call(command(workers, config, selection, extra))  # noqa: S603


if __name__ == "__main__":
    sys.exit(main())
