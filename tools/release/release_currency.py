# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Preflight checks that a command of the project decides: updates, and long tests.

The release runs both itself when it starts, rather than trusting a check from the
preparation step or a person who remembers it.

- **Updates** (``update_check``). The project rule is to ship on the newest releases,
  whatever their age, unless one failed testing and is held by a recorded exception
  (ADR-036, TOOLS-002, TOOLS-004, TOOLS-005). Dependencies publish at any hour, and the
  release commit is what the tests ran on: a version that came out after it was in none of
  them. So the check gets the commit's time as ``--since``. It stops for what was out
  before, and names what came later for the next release.
- **Long tests** (``long_tests_check``). Some tests take too long for every push, and run
  only when what they prove may have changed (QG-016). The command compares the record of
  those tests with ``HEAD`` and exits 0 when none is due.

The commands are project data: for vakr they are ``tools/check-updates --gate`` and
``tools/longtests due``.

Dependencies:
    release_proc: Runs the command with an argument list.
    release_checks: The ``Outcome`` every preflight check returns.

Safety:
    Read-only for the release tool: it runs one configured command, with no shell, and
    reports its last output line. It never starts a long test. The command's own safety is
    its own; check-updates changes nothing in the repository.

Example:
    >>> long_tests_done(Runner(Path(".")), ["true"]).ok
    True
"""

from collections.abc import Sequence

from release_checks import Outcome
from release_proc import CommandError, Runner


def _ask(runner: Runner, name: str, command: Sequence[str], hint: str = "") -> Outcome:
    """Run a configured command and pass only when it exits 0.

    Args:
        runner: Command runner in the repository.
        name: The check, as preflight prints it.
        command: The command.
        hint: What to do after a failure, for the end of the line.

    Returns:
        Outcome: OK when the command exits 0. The detail is its last non-empty output line,
        or why the command could not start.

    Raises:
        None
    """
    try:
        result = runner.run(command, check=False)
    except CommandError as exc:
        return Outcome(name, False, str(exc))
    lines = [line.strip() for line in (result.stdout + result.stderr).splitlines()]
    last = next((line for line in reversed(lines) if line), "no output")
    if result.returncode != 0:
        last = f"{last} (exit {result.returncode}{hint})"
    return Outcome(name, result.returncode == 0, last)


def updates_current(runner: Runner, command: Sequence[str]) -> Outcome:
    """Run the update check and pass only when it exits 0.

    Args:
        runner: Command runner in the repository.
        command: ``update_check`` from the configuration. It gets
            ``--since`` and the committer time of ``HEAD`` as its last two
            arguments.

    Returns:
        Outcome: See ``_ask``. For check-updates the detail names what blocks
        and what the next release takes.

    Raises:
        None
    """
    name = "dependencies current at the release commit"
    hint = "; apply each update or record a failed test"
    try:
        committed = runner.run(["git", "log", "-1", "--format=%cI", "HEAD"]).stdout.strip()
    except CommandError as exc:
        return Outcome(name, False, str(exc))
    return _ask(runner, name, [*command, "--since", committed], hint)


def long_tests_done(runner: Runner, command: Sequence[str]) -> Outcome:
    """Ask whether a long test is due, and pass only when none is.

    Args:
        runner: Command runner in the repository.
        command: ``long_tests_check`` from the configuration.

    Returns:
        Outcome: See ``_ask``. For longtests the detail names the tests that
        are due and how to run them.

    Raises:
        None
    """
    return _ask(runner, "no long test is due", command)
