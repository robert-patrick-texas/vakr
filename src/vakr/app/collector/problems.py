"""The recent-problems list and ``trouble.json``, the collector's own account of its trouble (E.44).

The collector keeps the latest problems it met (device, what failed, when),
one row per device and kind: at most ``PROBLEM_ROWS`` rows, none older than
``PROBLEM_HOURS``. At each health tick it writes its state, the reasons for
it, and this list to ``trouble.json`` beside the spool's ``status.json``.
``vakr check health`` and the API run in other processes, so they read the
file. A row is collector-side, such as a step that failed, or device-side,
such as a value the device sent that can't be stored. Nothing here is
stored in a database: the poll records already carry ``COLLECTOR_DEGRADED``
or ``MISSING_FIELDS``, and the step's name is only needed while the
problem is fresh (E.44 #15).

Dependencies:
    vakr.ingest.state: The advisory JSON file helpers.

Safety:
    Holds device names, kind codes, reason texts, and times; no addresses
    or secrets. Bounded in rows and in age.

Example:
    >>> rows = ProblemList(rows=2)
    >>> for i, name in enumerate(("a", "b", "c")):
    ...     rows.add(i, name, "stage2 ValidationError")
    >>> [p.device for p in rows.latest(3)]
    ['c', 'b']
"""

from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from vakr.ingest.fileops import FileOps
from vakr.ingest.state import read_json, write_json_atomic

PROBLEM_ROWS = 50
"""Rows the recent-problems list keeps; one row per device and kind (E.44 #15)."""
PROBLEM_HOURS = 24
"""Hours a problem stays in the list after it was last seen (E.44 #15)."""
TROUBLE_FILE = "trouble.json"


@dataclass(frozen=True, slots=True)
class Problem:
    """One row of the recent-problems list.

    Attributes:
        at_us: When it was last seen (epoch microseconds, UTC).
        device: The device's name.
        what: What failed, such as ``stage2 ValidationError``.
        count: Times seen since it entered the list.
    """

    at_us: int
    device: str
    what: str
    count: int = 1


class ProblemList:
    """The latest problems, one row per device and kind, newest kept (E.44 #15)."""

    def __init__(self, rows: int = PROBLEM_ROWS) -> None:
        """Start empty.

        Args:
            rows: Rows kept at most.

        Returns:
            None

        Raises:
            None
        """
        self._limit, self._rows = rows, OrderedDict[tuple[str, str], Problem]()

    def add(self, at_us: int, device: str, what: str) -> None:
        """Record a problem; the oldest row goes when the list is full.

        Args:
            at_us: When.
            device: The device's name.
            what: What failed.

        Returns:
            None

        Raises:
            None
        """
        old = self._rows.pop((device, what), None)
        self._rows[device, what] = Problem(at_us, device, what, 1 if old is None else old.count + 1)
        while len(self._rows) > self._limit:
            self._rows.popitem(last=False)

    def latest(self, now_us: int) -> list[Problem]:
        """Return the rows seen in the last ``PROBLEM_HOURS``, newest first.

        Args:
            now_us: Current time.

        Returns:
            list[Problem]: The rows.

        Raises:
            None
        """
        return recent(self._rows.values(), now_us)


def recent(problems: Iterable[Problem], now_us: int) -> list[Problem]:
    """Keep the problems seen in the last ``PROBLEM_HOURS``, newest first.

    A stopped collector's ``trouble.json`` keeps its last list, so readers
    apply the age bound again.

    Args:
        problems: Problems from one or more lists.
        now_us: Current time.

    Returns:
        list[Problem]: The fresh ones, newest first.

    Raises:
        None
    """
    since = now_us - PROBLEM_HOURS * 3_600_000_000
    return sorted((p for p in problems if p.at_us >= since), key=lambda p: -p.at_us)


@dataclass(frozen=True, slots=True)
class TroubleReport:
    """What ``trouble.json`` holds: the collector's state, why, and its recent problems.

    Attributes:
        collector_id: The collector, as text.
        taken_us: When it was written.
        state: The collector's state value.
        reasons: Why it is not healthy; empty when healthy.
        problems: The recent-problems list, newest first.
        building_us: Since when the collector builds the newest samples, as at each start;
            ``None`` when it builds nothing (E.73 #2).
    """

    collector_id: str
    taken_us: int
    state: str
    reasons: tuple[str, ...] = ()
    problems: tuple[Problem, ...] = ()
    building_us: int | None = None


def write_trouble(directory: Path, report: TroubleReport, ops: FileOps) -> None:
    """Replace ``trouble.json`` (advisory, so not fsynced; blocking).

    Args:
        directory: The collector's spool directory.
        report: The report.
        ops: File operations.

    Returns:
        None

    Raises:
        OSError: If the file cannot be written.
    """
    write_json_atomic(directory / TROUBLE_FILE, asdict(report), ops, durable=False)


def read_trouble(directory: Path) -> TroubleReport | None:
    """Read ``trouble.json``.

    Args:
        directory: The collector's spool directory.

    Returns:
        TroubleReport | None: The report, or ``None`` if absent or damaged.

    Raises:
        None
    """
    data: dict[str, Any] | None = read_json(directory / TROUBLE_FILE)
    try:
        return TroubleReport(
            str(UUID(data["collector_id"])), int(data["taken_us"]), str(data["state"]),
            tuple(str(r) for r in data["reasons"]),
            tuple(Problem(int(p["at_us"]), str(p["device"]), str(p["what"]), int(p["count"]))
                  for p in data["problems"]),
            None if (began := data.get("building_us")) is None else int(began),
        ) if data is not None else None  # fmt: skip
    except KeyError, TypeError, ValueError:
        return None
