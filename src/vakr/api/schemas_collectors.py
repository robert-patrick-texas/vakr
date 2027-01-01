"""Shapes of the collectors that admins see and change (MPOS-012, MPOS-013, E.89, E.90).

Dependencies:
    pydantic: Bodies and answers.
    vakr.inventory.collector_list: The rows.

Safety:
    Names, positions, IDs, times and counts only.

Example:
    >>> CollectorVersion(version=3).version
    3
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.domain.collector_choice import CollectorMode
from vakr.inventory.collector_list import CollectorRow, CollectorStanding
from vakr.inventory.edits.collector_rules import CollectorChange


class CollectorVersion(BaseModel):
    """The body of a change: the version that the person saw (DB-003).

    Attributes:
        version: The collector's version.
    """

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    version: int = Field(ge=1)


class CollectorStart(CollectorVersion):
    """The body of a change of the start mode.

    Attributes:
        mode: What a device gets that is added later: ``on``, ``ping`` or ``off``.
    """

    mode: CollectorMode


class CollectorRecord(BaseModel):
    """One collector, in use or retired.

    Attributes:
        id: Its UUID; every observation carries it.
        name: Its name. A retired one has the day in it.
        position: Its position, such as ``east``.
        version: Its version; a change carries it.
        own: Whether it is the collector of the node that answers.
        standing: ``polls``, ``silent``, ``waits`` for its first report, ``late`` when that did
            not come within a day, ``retired``, or ``unknown`` when vakr can't read the reports.
        since: When it last reported, when it was retired, or when one that never reported was
            added (UTC); ``null`` when that is not known, as for a report that is not kept.
        reports: Whether it still runs: a retired one must be stopped.
        devices_on: Devices that it polls with ping and SNMP; ``null`` for a retired one.
        devices_ping: Devices that it only pings.
        devices_off: Devices that it leaves alone.
        starts: What a device gets from it that is added later: ``on``, ``ping`` or ``off``.
    """

    id: UUID
    name: str
    position: str
    version: int
    own: bool
    standing: CollectorStanding
    since: datetime | None
    reports: bool
    devices_on: int | None
    devices_ping: int | None
    devices_off: int | None
    starts: CollectorMode

    @classmethod
    def of(cls, row: CollectorRow) -> CollectorRecord:
        """Describe a row.

        Args:
            row: The collector.

        Returns:
            CollectorRecord: The answer.

        Raises:
            None
        """
        c, modes = row.collector, row.modes
        on, ping, off = (None if modes is None else modes.get(m, 0) for m in CollectorMode)
        return cls(
            id=c.id, name=c.name, position=c.position, version=c.version, own=row.own,
            standing=row.standing, since=row.since, reports=row.reports,
            devices_on=on, devices_ping=ping, devices_off=off, starts=c.starts,
        )  # fmt: skip


class CollectorRecords(BaseModel):
    """Every collector.

    Attributes:
        rows: By name, the retired ones last.
    """

    rows: list[CollectorRecord]


class CollectorChanged(BaseModel):
    """A collector after a change.

    Attributes:
        id: Its UUID.
        name: Its name now.
        version: Its version now.
        notes: What the change did besides, and what is left to do, one sentence each.
    """

    id: UUID
    name: str
    version: int
    notes: list[str]

    @classmethod
    def of(cls, done: CollectorChange) -> CollectorChanged:
        """Describe a stored change.

        Args:
            done: The change.

        Returns:
            CollectorChanged: The answer.

        Raises:
            None
        """
        c = done.collector
        return cls(id=c.id, name=c.name, version=c.version, notes=list(done.notes))
