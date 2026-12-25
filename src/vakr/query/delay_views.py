"""View models of the latency plots: delay now against usual, for each collector apart (E.60).

A radar, a latency map, a scatter plot and a ranked bar all draw the same
facts: where a device is now, where it usually is, and whether that is far. Each
collector's view of a device is an entry of its own (MPOS-008): no field here
merges two of them. A missing figure is ``None`` with the reason, never 0.

Dependencies:
    vakr.logic.usual: The words for a move.
    vakr.query.views: The status as shown, and bucket counts.

Safety:
    Measurements, names and identifiers only.

Example:
    >>> DelaySort.UNUSUAL.value, PerSite.TWO.value
    ('unusual', 'two')
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from vakr.domain.dashboard_kinds import PerSite
from vakr.domain.display import Moves, Shadows
from vakr.domain.ids import CollectorId, DeviceId, SiteId
from vakr.logic.usual import Direction
from vakr.query.listing import DeviceListRequest
from vakr.query.views import StatusView


class DelaySort(StrEnum):
    """Orders of the latency answer."""

    UNUSUAL = "unusual"
    DELAY = "delay"
    NAME = "name"


@dataclass(frozen=True, slots=True)
class DelayRequest:
    """What a latency plot asks for.

    Attributes:
        listed: The device list's filters and page. ``collector`` also leaves out what
            every other collector saw.
        devices: Only these devices; ``None`` for every one that the filters take.
        sort: The order.
        stands_out: Only devices that stand out; the counts still cover all of them.
        per_site: How many devices of each site.
    """

    listed: DeviceListRequest = field(default_factory=DeviceListRequest)
    devices: frozenset[DeviceId] | None = None
    sort: DelaySort = DelaySort.UNUSUAL
    stands_out: bool = False
    per_site: PerSite = PerSite.ALL


@dataclass(frozen=True, slots=True)
class FarView:
    """How far a delay is from its usual figure (E.60 #3, #4).

    Attributes:
        direction: ``slower`` or ``faster``.
        large: True by the rule that always counts; False: a smaller move, which counts
            by the admin's setting.
        by_ms: The size of the move.
        times: The judged delay divided by the usual one, if that is more than 0.
    """

    direction: Direction
    large: bool
    by_ms: float
    times: float | None


@dataclass(frozen=True, slots=True)
class PathPoint:
    """One 15-minute step of the recent path.

    Attributes:
        t: Start of the step (UTC).
        delay_ms: The mean delay of the step; ``None`` without a reading.
    """

    t: datetime
    delay_ms: float | None


@dataclass(frozen=True, slots=True)
class SpreadView:
    """A wide spread in the last 5 hours (E.63 #28).

    It is apart from ``far``: the delay may be back at its usual now.

    Attributes:
        far_steps: Steps of 15 minutes that were far from the usual delay.
        steps: Steps that have a reading.
        shaky: The jitter is far above its usual now.
        low_ms: The lowest step; ``None`` without a reading.
        high_ms: The highest step.
    """

    far_steps: int
    steps: int
    shaky: bool
    low_ms: float | None
    high_ms: float | None


@dataclass(frozen=True, slots=True)
class DelayPosition:
    """What one collector sees of a device (MPOS-008).

    Attributes:
        collector_id: The collector.
        position: Its position label.
        status: That collector's E.2 verdict: icon, label and color together.
        reason: Short words on what stands out, such as ``packet loss`` or ``high latency``,
            or why nothing is known; ``None`` when nothing does.
        stands_out: No answer, a loss, far from usual, or shaky; never in maintenance.
        measured_at: When the newest ping result was made, old or not (UTC).
        delay_ms: The median delay of the newest poll while it is fresh (E.3), else ``None``.
        loss_percent: Its loss, likewise.
        jitter_ms: Its jitter, likewise.
        judged_delay_ms: The delay on which ``far`` rests: the median of the last three polls
            (E.60 #3). ``None`` with fewer than two polls, or without a usual delay.
        judged_jitter_ms: The jitter on which ``shaky`` rests, likewise.
        low_ms: The lowest delay of a poll in 24 hours, if any.
        high_ms: The highest one, if any.
        usual_delay_ms: The usual delay (E.60 #1); ``None`` while it is not known.
        usual_jitter_ms: The usual jitter, likewise.
        usual_reason: Why the usual figures are not known.
        usual_computed_at: When the usual figures were worked out (UTC); ``None`` if never.
        far: How far the judged delay is from its usual one; ``None`` when it is not far.
        shaky: The judged jitter is far above its usual (E.60 #5).
        path: The last 5 hours, for a device that gets a shadow (E.60 #6); else ``None``.
        spread: The spread of the last 5 hours while it is wide (E.63 #28); else ``None``. It
            does not make a device stand out, and never comes in maintenance.
    """

    collector_id: CollectorId
    position: str
    status: StatusView
    reason: str | None
    stands_out: bool
    measured_at: datetime | None
    delay_ms: float | None
    loss_percent: float | None
    jitter_ms: float | None
    judged_delay_ms: float | None
    judged_jitter_ms: float | None
    low_ms: float | None
    high_ms: float | None
    usual_delay_ms: float | None
    usual_jitter_ms: float | None
    usual_reason: str | None
    usual_computed_at: datetime | None
    far: FarView | None
    shaky: bool
    path: tuple[PathPoint, ...] | None
    spread: SpreadView | None = None


@dataclass(frozen=True, slots=True)
class DelayRow:
    """One device of a latency plot.

    Attributes:
        device_id: The device.
        name: Its display name.
        site_id: Its site, if any.
        site: The site's name, if any.
        region: The path of the site's region, if any.
        key_device: A key device of its site (E.60 #22).
        place: Its number in our order of the site's devices, if any.
        positions: Each collector's view, in natural position order.
    """

    device_id: DeviceId
    name: str
    site_id: SiteId | None
    site: str | None
    region: str | None
    key_device: bool
    place: int | None
    positions: tuple[DelayPosition, ...]


@dataclass(frozen=True, slots=True)
class DelayCounts:
    """How many devices the filters took, and what they show at any collector.

    One device may count more than once, such as far and shaky.

    Attributes:
        devices: Every device that the filters took.
        stands_out: Those that stand out at one collector or more.
        no_answer: No answer at one collector or more.
        loss: A lost probe in the newest poll, but an answer.
        far: Far from the usual delay.
        shaky: Far above the usual jitter.
        no_reading: No collector has a fresh ping result.
        usual_unknown: No collector knows the usual delay yet.
        as_usual: Within their usual: nothing stands out, and each collector that has a fresh
            ping result could compare it (E.63 #16).
        quiet: Disabled or in maintenance, with a fresh ping result all the same.
    """

    devices: int
    stands_out: int
    no_answer: int
    loss: int
    far: int
    shaky: int
    no_reading: int
    usual_unknown: int
    as_usual: int
    quiet: int


@dataclass(frozen=True, slots=True)
class CollectorCounts:
    """The counts of what one collector sees, or all of them together (E.63 #14).

    Attributes:
        collector_id: The collector; ``None`` for all of them.
        counts: The counts.
    """

    collector_id: CollectorId | None
    counts: DelayCounts


@dataclass(frozen=True, slots=True)
class DelayCollector:
    """One collector, and whether it gives data now (E.60 #7).

    Attributes:
        collector_id: The collector.
        position: Its position label.
        gives_data: It has a fresh ping result of at least one device.
        reason: Why not, in operator words.
    """

    collector_id: CollectorId
    position: str
    gives_data: bool
    reason: str | None


@dataclass(frozen=True, slots=True)
class DelayView:
    """Delay now against usual for a set of devices (E.60).

    Attributes:
        rows: The devices of this page.
        total: Devices after every filter, ``stands_out`` and ``per_site`` included.
        offset: Index of the first row.
        limit: Page size asked for.
        counts: What the devices show, before ``stands_out`` and ``per_site``.
        collectors: Every collector, in natural position order.
        moves: The admin's setting: which moves count.
        shadows: The admin's setting: the most devices of one collector with a path.
        missing: The devices asked for by ID that do not exist or are filtered out.
        available: False when telemetry could not be read.
        reason: Why not, in operator words.
        truncated: True when more devices exist than one view reads (E.29).
        generated_at: When the view was computed (UTC).
    """

    rows: tuple[DelayRow, ...]
    total: int
    offset: int
    limit: int
    counts: DelayCounts
    collectors: tuple[DelayCollector, ...]
    moves: Moves
    shadows: Shadows
    missing: tuple[UUID, ...]
    available: bool
    reason: str | None
    truncated: bool
    generated_at: datetime
