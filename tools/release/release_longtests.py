# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Preflight check that no long test is due for the commit being released.

Some tests take too long for every push, and run only when what they prove
may have changed. A release must not rest on a person who remembers them
(QG-016). So the release asks the configured command, ``long_tests_check``,
which compares the record of the long tests with ``HEAD`` and exits 0 when
none is due. The command is project data: for vakr it is
``tools/longtests due``.

Dependencies:
    release_proc: Runs the command with an argument list.
    release_checks: The ``Outcome`` every preflight check returns.

Safety:
    Read-only for the release tool: it runs one configured command, with no
    shell, and reports its last output line. It never starts a long test.

Example:
    >>> long_tests_done(Runner(Path(".")), ["true"]).ok
    True
"""

from collections.abc import Sequence

from release_checks import Outcome
from release_proc import CommandError, Runner


def long_tests_done(runner: Runner, command: Sequence[str]) -> Outcome:
    """Ask whether a long test is due, and pass only when the command exits 0.

    Args:
        runner: Command runner in the repository.
        command: ``long_tests_check`` from the configuration.

    Returns:
        Outcome: OK when the command exits 0. The detail is its last
        non-empty output line, which for longtests names the tests that are
        due and how to run them.

    Raises:
        None
    """
    name = "no long test is due"
    try:
        result = runner.run(command, check=False)
    except CommandError as exc:
        return Outcome(name, False, str(exc))
    lines = [line.strip() for line in (result.stdout + result.stderr).splitlines()]
    last = next((line for line in reversed(lines) if line), "no output")
    ok = result.returncode == 0
    return Outcome(name, ok, last if ok else f"{last} (exit {result.returncode})")
