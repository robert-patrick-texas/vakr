# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Start a long command in a process group of its own, and stop it so that it cleans up.

A long test makes containers and networks, and removes them itself when it is told to
stop. So a stop reaches the whole group, and the tool waits until the group is empty:
``make`` can be gone while the script under it still removes a container.

Dependencies:
    subprocess, os, signal: Process groups and signals.

Safety:
    Argument lists, never a shell. Signals go only to groups that ``start`` made. A
    group that does not end in time is named and left alone: a kill would leave its
    containers behind.

Example:
    >>> clean({"MPOS_QUICK": "1", "HOME": "/root"}, ["MPOS_*"])
    {'HOME': '/root'}
"""

import os
import signal
import subprocess
import time
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from pathlib import Path
from types import FrameType

STOP_SECONDS = 180.0
"""The longest wait for stopped tests to remove what they made."""
STOPS = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)
"""Ctrl-C, a stop, and a terminal that is gone: the tests must not run on without a record."""
TAIL_LINES = 15


class StoppedError(Exception):
    """A signal asked the tool to stop; its number is the only argument."""


@dataclass(frozen=True, slots=True)
class Job:
    """A command that was started. Immutable; the process it names is not.

    Attributes:
        name: The step or the test.
        size: The test's size; empty for a step.
        log: Its output.
        process: The leader of the group.
        start: When it started.
        clock: The monotonic clock at the start.
    """

    name: str
    size: str
    log: Path
    process: subprocess.Popen[bytes]
    start: datetime
    clock: float

    def seconds(self) -> float:
        """Return how long ago it started.

        Args:
            None

        Returns:
            float: Seconds.

        Raises:
            None
        """
        return time.monotonic() - self.clock


def clean(environ: Mapping[str, str], unset: Sequence[str]) -> dict[str, str]:
    """Drop the variables that would change what a build or a test does.

    Args:
        environ: The environment.
        unset: Patterns of names, such as ``MPOS_*``.

    Returns:
        dict[str, str]: The rest.

    Raises:
        None
    """
    return {k: v for k, v in environ.items() if not any(fnmatchcase(k, p) for p in unset)}


def catch_stops() -> None:
    """Turn the first signal of ``STOPS`` into ``StoppedError``, and ignore the next ones.

    ``nohup`` starts a program with SIGHUP ignored, and then it stays so.

    Args:
        None

    Returns:
        None

    Raises:
        ValueError: If this is not the main thread.
    """

    def stop(number: int, _frame: FrameType | None) -> None:
        """Ignore further signals, so that the clean-up ends, and unwind.

        Args:
            number: The signal.
            _frame: Where the program was; not used.

        Returns:
            None

        Raises:
            StoppedError: Always.
        """
        for each in STOPS:
            signal.signal(each, signal.SIG_IGN)
        raise StoppedError(number)

    for each in STOPS:
        if each != signal.SIGHUP or signal.getsignal(each) != signal.SIG_IGN:
            signal.signal(each, stop)


def start(
    name: str, size: str, command: Sequence[str], cwd: Path, env: Mapping[str, str], log: Path
) -> Job:
    """Start a command with its output in a log.

    Args:
        name: The step or the test.
        size: The test's size, or empty.
        command: Argument list.
        cwd: Its working folder.
        env: Its environment.
        log: The file for its output.

    Returns:
        Job: The running command.

    Raises:
        OSError: If the program or the log cannot be opened.
    """
    with log.open("wb") as out:
        process = subprocess.Popen(  # noqa: S603 - argument list from the configuration, no shell
            list(command),
            cwd=cwd,
            env=dict(env),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return Job(name, size, log, process, datetime.now(UTC), time.monotonic())


def _lives(job: Job) -> bool:
    """Tell whether a job's group still has a process.

    Args:
        job: The job.

    Returns:
        bool: False when the group is empty.

    Raises:
        None
    """
    job.process.poll()  # takes the leader's status, so that it does not count as alive
    try:
        os.killpg(job.process.pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # a process of the group runs as another user
        return True
    return True


def stop(jobs: Sequence[Job], wait: float = STOP_SECONDS) -> list[Job]:
    """Ask jobs to stop, and wait until they removed what they made.

    Args:
        jobs: The jobs.
        wait: The longest wait, in seconds.

    Returns:
        list[Job]: Those that still run after the wait.

    Raises:
        None
    """
    for job in jobs:
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(job.process.pid, signal.SIGTERM)
    end = time.monotonic() + wait
    left = list(jobs)
    while (left := [job for job in left if _lives(job)]) and time.monotonic() < end:
        time.sleep(0.2)
    return left


def tail(log: Path) -> str:
    """Return the last lines of a log, indented.

    Args:
        log: The log.

    Returns:
        str: At most ``TAIL_LINES`` lines.

    Raises:
        OSError: If it cannot be read.
    """
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()[-TAIL_LINES:]
    return "\n".join(f"    {line}" for line in lines)
