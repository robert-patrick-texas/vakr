# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Keep the record of the long tests: one JSON line for each run that ended.

The record lives in git's common folder, so every worktree of a clone shares it and
git never tracks it. It only grows. A line says which test ran, at which size, on
which commit and package, how it was started, how it ended, and where its log is.

A record that is wrong must cost time and never hide a fault. So a line that cannot
be read makes every line before it worthless: it may have been the failure.

Dependencies:
    json: The form of a line.

Safety:
    Appends in one write, so runs of two worktrees can end at the same moment.

Example:
    >>> parse(['{"test": "a"'])
    ([], 1)
"""

import json
import os
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

PASS, FAIL = "pass", "fail"


@dataclass(frozen=True, slots=True)
class Run:
    """One run of one long test. Immutable.

    Attributes:
        test: The test's name.
        size: The size it ran at.
        commit: The commit under test, in full.
        result: ``pass`` or ``fail``.
        start: When it started, ISO 8601 with the offset of UTC.
        seconds: How long it took.
        package: SHA-256 of the package under test.
        log: Path of its log.
        command: How it was built and started (``Config.recipe``).
    """

    test: str
    size: str
    commit: str
    result: str
    start: str
    seconds: int
    package: str
    log: str
    command: str

    @property
    def passed(self) -> bool:
        """Tell whether the run passed.

        Args:
            None

        Returns:
            bool: True for a pass; anything else counts as a failure.

        Raises:
            None
        """
        return self.result == PASS

    def started(self) -> datetime:
        """Return the start as a time.

        Args:
            None

        Returns:
            datetime: With its time zone.

        Raises:
            ValueError: If ``start`` is no ISO 8601 time with an offset.
        """
        start = datetime.fromisoformat(self.start)
        if start.tzinfo is None:
            raise ValueError(f"no time zone in {self.start}")
        return start


def _run_of(line: str) -> Run:
    """Read one line.

    Args:
        line: The JSON text.

    Returns:
        Run: The run.

    Raises:
        ValueError: If the line is not a whole run.
        TypeError: If a key is missing or unknown.
    """
    data = json.loads(line)
    if not isinstance(data, dict):
        raise TypeError("not an object")
    run = Run(**data)
    texts = (run.test, run.size, run.commit, run.result, run.package, run.log, run.command)
    if not all(isinstance(t, str) for t in texts) or run.result not in (PASS, FAIL):
        raise ValueError("not a run")
    run.started()
    return run


def parse(lines: Iterable[str]) -> tuple[list[Run], int]:
    """Read the record's lines, oldest first.

    Args:
        lines: The lines.

    Returns:
        tuple[list[Run], int]: The runs after the last line that cannot be read, and that
        line's number, or 0.

    Raises:
        None
    """
    runs: list[Run] = []
    bad = 0
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            runs.append(_run_of(line))
        except ValueError, TypeError:
            runs, bad = [], number
    return runs, bad


def read(path: Path) -> tuple[list[Run], int]:
    """Read the record.

    Args:
        path: The record; it may not exist yet.

    Returns:
        tuple[list[Run], int]: As ``parse`` gives them; a missing file holds no run.

    Raises:
        OSError: If the file is there and cannot be read.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return [], 0
    return parse(text.split("\n"))


def append(path: Path, run: Run) -> None:
    """Add one run, on a line of its own.

    Args:
        path: The record.
        run: The run.

    Returns:
        None

    Raises:
        OSError: If the line cannot be written.
    """
    line = json.dumps(asdict(run)) + "\n"
    descriptor = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)
    with os.fdopen(descriptor, "r+b", buffering=0) as handle:
        # A torn last line, from a full disk, must not swallow this one.
        if (end := handle.seek(0, os.SEEK_END)) and os.pread(descriptor, 1, end - 1) != b"\n":
            line = "\n" + line
        handle.write(line.encode())
        os.fsync(descriptor)
