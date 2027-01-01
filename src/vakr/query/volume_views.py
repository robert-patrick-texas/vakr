"""View models of traffic volume: octets counted, and the minutes that were not (E.60 #13, #14).

A total over a month is worth nothing without the time it covers. Each
direction therefore says how many minutes its octets were counted over, and how
many minutes of the window were not measured. No total is stretched over a gap.

Dependencies:
    vakr.query.history_views: The window.

Safety:
    Measurements and identifiers only.

Example:
    >>> VolumeSide(None, 0.0, 60.0).octets is None
    True
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from vakr.domain.ids import CollectorId
from vakr.query.history_views import WindowView


@dataclass(frozen=True, slots=True)
class VolumeSide:
    """The octets of one direction.

    Attributes:
        octets: What the counter grew by; ``None`` when no minute was measured.
        measured_minutes: The time that the octets were counted over.
        unmeasured_minutes: The rest of the window.
    """

    octets: int | None
    measured_minutes: float
    unmeasured_minutes: float


@dataclass(frozen=True, slots=True)
class VolumePosition:
    """What one collector counted of an interface (MPOS-008).

    Attributes:
        collector_id: The collector.
        position: Its position label.
        inbound: Octets in.
        outbound: Octets out.
        exact_from: From here on the octets are the counters' own; an older part of the
            window comes from 15-minute summaries. ``None``: no part is exact.
        start: Start of the time in which this collector counted: the window's, or that of a
            change to this collector (E.87 #5).
        end: End of that time.
    """

    collector_id: CollectorId
    position: str
    inbound: VolumeSide
    outbound: VolumeSide
    exact_from: datetime | None
    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class VolumeView:
    """The volume of one interface over the window.

    Attributes:
        interface_id: The interface.
        subject: Display text, such as ``core1 Gi0/0/1``.
        positions: One entry for each collector shown, the newest first. Two whose times do not
            overlap add up; any others counted the same octets, and never do.
    """

    interface_id: UUID
    subject: str
    positions: tuple[VolumePosition, ...]


@dataclass(frozen=True, slots=True)
class VolumeBatchView:
    """The volume of several interfaces over one window.

    Attributes:
        window: The window and its zone.
        interfaces: One entry for each interface that exists, in the order asked.
        missing: The interfaces asked for that do not exist.
        available: False when telemetry could not be read.
        reason: Why not, in operator words.
        generated_at: When the view was computed (UTC).
        notes: Standing explanations.
    """

    window: WindowView
    interfaces: tuple[VolumeView, ...]
    missing: tuple[UUID, ...]
    available: bool
    reason: str | None
    generated_at: datetime
    notes: tuple[str, ...] = ()
