"""What the list of collectors says of each one: what it does now, and how many devices it polls.

Admins see it on the command line and on the Admin page (MPOS-012, E.89). A collector polls while
its health reports come. The peer's come with the observations that the primary pulls.

Dependencies:
    vakr.domain: The collectors, and the devices with what people chose.

Safety:
    Pure. Reports that can't be read give "unknown", never "silent".

Example:
    >>> REPORTS_WITHIN.total_seconds()
    600.0
"""

from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device
from vakr.domain.source import POLLED

REPORTS_WITHIN = timedelta(minutes=10)
"""A collector whose last report is younger than this still runs (E.89)."""

STARTS_WITHIN = timedelta(days=1)
"""A collector that was added longer ago than this, and never reported, needs a person (E.90)."""

type Reported = Callable[[Collection[CollectorId]], Mapping[CollectorId, datetime | None]]
"""When each collector last reported: ``None`` where retention took the report; one that never did
is not there. Raises ``StorageError``."""


class CollectorStanding(StrEnum):
    """What a collector does now, as its last report says."""

    POLLS = "polls"
    SILENT = "silent"
    """No report for ``REPORTS_WITHIN``."""
    WAITS = "waits"
    """No report yet: its node has not started (MPOS-013)."""
    LATE = "late"
    """No report yet, and it was added longer ago than ``STARTS_WITHIN``."""
    RETIRED = "retired"
    UNKNOWN = "unknown"
    """vakr can't read the reports."""


@dataclass(frozen=True, slots=True)
class CollectorRow:
    """One collector in the list that admins see.

    Attributes:
        collector: The record.
        own: Whether it is this node's own.
        standing: What it does now.
        since: When it last reported, when it was retired, or when one that never reported was
            added; ``None`` where vakr does not know it.
        reports: Whether it still runs; for a retired one a person must stop it.
        modes: How many devices it polls, by what was chosen for it; ``None`` for a retired one.
    """

    collector: Collector
    own: bool
    standing: CollectorStanding
    since: datetime | None
    reports: bool
    modes: Mapping[CollectorMode, int] | None


def still_reports(last: datetime | None, now: datetime) -> bool:
    """Tell whether a collector still runs, by its last report.

    Args:
        last: When it last reported, if ever.
        now: Current time (UTC).

    Returns:
        bool: True within ``REPORTS_WITHIN``.

    Raises:
        None
    """
    return last is not None and now - last < REPORTS_WITHIN


def is_late(collector: Collector, now: datetime) -> bool:
    """Tell whether a collector that never reported should have done so by now.

    Args:
        collector: The collector.
        now: Current time (UTC).

    Returns:
        bool: True when it was added more than ``STARTS_WITHIN`` ago.

    Raises:
        None
    """
    return (made := collector.made_at) is not None and now - made > STARTS_WITHIN


def list_collectors(
    collectors: Sequence[Collector], devices: Sequence[Device],
    last: Mapping[CollectorId, datetime | None] | None, own: Collection[CollectorId], now: datetime,
) -> tuple[CollectorRow, ...]:  # fmt: skip
    """Describe every collector.

    Args:
        collectors: The collectors, retired ones too.
        devices: The devices that are not retired; only those that may be polled are counted.
        last: When each collector last reported; ``None`` when that can't be read.
        own: This node's own collector, if it is known.
        now: Current time (UTC).

    Returns:
        tuple[CollectorRow, ...]: By name, the retired ones last.

    Raises:
        None
    """
    polled, rows = [d for d in devices if d.admin_state in POLLED], []
    for c in sorted(collectors, key=lambda c: (not c.enabled, c.name)):
        at = None if last is None else last.get(c.id)
        reports = still_reports(at, now)
        standing = CollectorStanding.POLLS if reports else CollectorStanding.SILENT
        if c.retired_at is not None:
            standing, at = CollectorStanding.RETIRED, c.retired_at
        elif last is None:
            standing = CollectorStanding.UNKNOWN
        elif c.id not in last:
            at = c.made_at
            standing = CollectorStanding.LATE if is_late(c, now) else CollectorStanding.WAITS
        modes = None if c.retired_at is not None else Counter(d.mode_at(c.id) for d in polled)
        rows.append(CollectorRow(c, c.id in own, standing, at, reports, modes))
    return tuple(rows)
