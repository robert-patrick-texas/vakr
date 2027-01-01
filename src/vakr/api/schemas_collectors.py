"""Shapes of the collectors that admins see and retire (MPOS-012, E.89).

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

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.inventory.collector_list import CollectorRow, CollectorStanding


class CollectorVersion(BaseModel):
    """The body of a change: the version that the person saw (DB-003).

    Attributes:
        version: The collector's version.
    """

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    version: int = Field(ge=1)


class CollectorRecord(BaseModel):
    """One collector, in use or retired.

    Attributes:
        id: Its UUID; every observation carries it.
        name: Its name. A retired one has the day in it.
        position: Its position, such as ``east``.
        version: Its version; a change carries it.
        own: Whether it is the collector of the node that answers.
        standing: ``polls``, ``silent``, ``retired``, or ``unknown`` when vakr can't read the
            reports.
        since: When it last reported, or when it was retired (UTC); ``null`` when it never did.
        reports: Whether it still runs: a retired one must be stopped.
        devices_on: Devices that it polls with ping and SNMP; ``null`` for a retired one.
        devices_ping: Devices that it only pings.
        devices_off: Devices that it leaves alone.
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
            devices_on=on, devices_ping=ping, devices_off=off,
        )  # fmt: skip


class CollectorRecords(BaseModel):
    """Every collector.

    Attributes:
        rows: By name, the retired ones last.
    """

    rows: list[CollectorRecord]


class CollectorChanged(BaseModel):
    """A collector after it was retired or restored.

    Attributes:
        id: Its UUID.
        name: Its name now.
        version: Its version now.
    """

    id: UUID
    name: str
    version: int

    @classmethod
    def of(cls, c: Collector) -> CollectorChanged:
        """Describe a stored record.

        Args:
            c: The collector.

        Returns:
            CollectorChanged: The answer.

        Raises:
            None
        """
        return cls(id=c.id, name=c.name, version=c.version)
