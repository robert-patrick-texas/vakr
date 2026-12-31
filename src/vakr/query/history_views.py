"""Immutable, JSON-ready view models for history graphs (10.6, 12.6, API-006, UI-010).

A graph answer says everything a reader needs to trust it: the window and
the zone to draw it in, which source and bucket width produced each part
(native or rollup), whether the point cap cut it short, where data is
missing (``value=None``, never zero), and why values are absent or suspect
(markers). Values are in the base unit named by ``UnitView.base``; the
``display`` unit and ``divisor`` are a suggestion for the axis (SI network
units: ``kbit/s``, ``Mbit/s``, ``Gbit/s``). Each series is one collector's
evidence; series are never merged across collectors (MPOS-008).

``vakr.query.jsonable.to_jsonable`` turns any of these into plain JSON
types (UUIDs as text, times as ISO 8601 UTC with ``Z``), so the API can
return them as they are.

Dependencies:
    dataclasses, datetime, enum, uuid: Records and vocabularies.
    vakr.domain.ids: Collector IDs.

Safety:
    Views hold names, identifiers, and measurements; never credentials.

Example:
    >>> UnitView("bit/s", "Mbit/s", 1e6).divisor
    1000000.0
    >>> MarkerKind.RESTART.value
    'restart'
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from vakr.domain.ids import CollectorId
from vakr.query.history_parts import PartialStepView


class MarkerKind(StrEnum):
    """Why part of a series is missing or needs context (12.6, RATE-004)."""

    GAP = "gap"
    BASELINE = "baseline"
    RESTART = "restart"
    DISCONTINUITY = "discontinuity"
    PARTIAL = "partial"
    COLLECTOR = "collector"
    OVER_CAPACITY = "over_capacity"


@dataclass(frozen=True, slots=True)
class UnitView:
    """The unit of a graph's values and the suggested display unit.

    Attributes:
        base: Unit of every value in the view, such as ``bit/s`` or ``us``.
        display: Suggested axis unit, such as ``Mbit/s`` or ``ms``.
        divisor: ``display value = base value / divisor``.
    """

    base: str
    display: str
    divisor: float


@dataclass(frozen=True, slots=True)
class PointView:
    """One point: a value or a gap, with its envelope and quality flags.

    Attributes:
        t: Sample time, or bucket start for bucketed points (UTC).
        value: The value (bucket mean), or ``None`` for a gap.
        low: Bucket minimum when bucketed, else ``None``.
        high: Bucket maximum when bucketed, else ``None``.
        flags: Quality flag names, such as ``baseline_uptime_reset``.
    """

    t: datetime
    value: float | None
    low: float | None = None
    high: float | None = None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ResolutionView:
    """Which source produced ``[start, end)`` of a series, and how finely (STATE-005).

    Attributes:
        source: ``native`` or ``rollup``.
        start: Span start (UTC).
        end: Span end (UTC).
        bucket_seconds: Bucket width; ``None`` means one point per observation.
    """

    source: str
    start: datetime
    end: datetime
    bucket_seconds: int | None


@dataclass(frozen=True, slots=True)
class MarkerView:
    """A stretch of a series that is missing or carries context (12.6).

    Attributes:
        kind: What happened.
        start: Start (UTC).
        end: End (UTC), after ``start``.
        text: Operator words.
    """

    kind: MarkerKind
    start: datetime
    end: datetime
    text: str


@dataclass(frozen=True, slots=True)
class PercentileView:
    """The 95th percentile of one series over the whole window, from 15-minute averages (E.72).

    Attributes:
        value: The nearest-rank 95th percentile of the averages of the quarter-hours, in the
            unit of the series; ``None`` when there is none. A carrier often takes it from
            5-minute averages, which usually gives a slightly higher figure.
        text: The value in words, with a unit of its own, such as ``2.34 Mbit/s``: the graph's
            unit follows its highest peak, and may be far too large for this figure.
        measured: Quarter-hours that count: whole ones of the window with a valid result.
        quarter_hours: Whole quarter-hours of the window that have ended, and in which a poll
            was due. They start at :00, :15, :30 and :45 UTC. ``measured / quarter_hours`` is
            the share that was measured.
        reason: Why there is no value, in operator words.
    """

    value: float | None
    text: str | None
    measured: int
    quarter_hours: int
    reason: str | None


@dataclass(frozen=True, slots=True)
class SeriesView:
    """One metric from one collector over the window.

    Attributes:
        metric: Metric key, such as ``in_bps``.
        label: Legend text, such as ``Inbound (east)``.
        collector_id: The one collector whose evidence this is (STATE-004).
        position: That collector's position label.
        points: Points in time order, gaps included.
        resolutions: Spans covering the window, oldest first.
        truncated: True when the point cap cut off later points.
        gaps: Points with no value, including inserted gap points (E.19).
        markers: Gaps and quality context, oldest first.
        unit: The base unit of this series where it is not the graph's: ``drop/s`` for
            dropped packets in the errors graph (E.57); else ``None``. The graph's divisor
            is not for such a series: show its values as they are.
        newest_at: When the last value among the points was measured (UTC): the time of its
            sample, where ``t`` of a point is the start of its bucket. ``None`` without a value.
        interval_seconds: Effective poll interval. A value older than this is not the current
            one, so show it with its time (UI-010, invariant 2).
        p95: The 95th percentile of the window, for traffic and utilization; ``None`` in an
            answer that does not work it out, such as one for several interfaces (E.72).
        longest_interval_seconds: The longest poll interval in force in the window. A step of a
            sum is at least this long (E.82 #6).
        partial_steps: Steps with a value in which polls are missing, for a sum (E.78 #6);
            ``None`` without any.
    """

    metric: str
    label: str
    collector_id: CollectorId
    position: str
    points: tuple[PointView, ...]
    resolutions: tuple[ResolutionView, ...]
    truncated: bool
    gaps: int
    markers: tuple[MarkerView, ...]
    unit: str | None = None
    newest_at: datetime | None = None
    interval_seconds: int | None = None
    longest_interval_seconds: int | None = None
    p95: PercentileView | None = None
    partial_steps: tuple[PartialStepView, ...] | None = None


@dataclass(frozen=True, slots=True)
class ReferenceView:
    """A horizontal reference line: a capacity, or a 95th percentile (12.6).

    Attributes:
        kind: ``capacity`` for both directions, or ``capacity_in`` and
            ``capacity_out`` when they differ (E.41 decision 16). ``p95_in`` and
            ``p95_out`` for the 95th percentile of the window, one for each direction of
            each collector (E.72). Read only the kinds that you know.
        value: Value in the graph's base unit.
        label: Operator words, such as ``Capacity 1 Gbit/s (ifHighSpeed)`` or
            ``95th percentile out: 412 Mbit/s``.
    """

    kind: str
    value: float
    label: str


@dataclass(frozen=True, slots=True)
class WindowView:
    """The time window a view covers and the zone to show it in (12.6, API-006).

    Attributes:
        start: Window start (UTC, inclusive).
        end: Window end (UTC, exclusive).
        preset: The preset used, such as ``24h``; ``None`` for a custom range.
        timezone: The master time zone (IANA name; TIME-002, TIME-003, ADR-039).
        site_time_zone: The subject's site zone, when it has one.
    """

    start: datetime
    end: datetime
    preset: str | None
    timezone: str
    site_time_zone: str | None = None


@dataclass(frozen=True, slots=True)
class GraphView:
    """An interface graph: traffic, packets, errors, or utilization (12.5, 12.6).

    Attributes:
        kind: ``traffic``, ``packets``, ``errors``, or ``utilization``.
        subject_id: The interface.
        subject: Display text, such as ``core1 Gi0/0/1``.
        window: Window and zone.
        source: Requested source: ``auto``, ``native``, or ``rollup``.
        unit: Unit of every value.
        series: One per metric and collector; never merged (MPOS-008).
        references: The capacity line of a traffic graph, or one for each direction, when known;
            then the 95th percentiles of the series that have one.
        truncated: True when any series hit the point cap.
        available: False when the graph cannot be drawn at all.
        reason: Why not, in operator words.
        generated_at: When the view was computed (UTC).
        notes: Standing explanations.
    """

    kind: str
    subject_id: UUID
    subject: str
    window: WindowView
    source: str
    unit: UnitView
    series: tuple[SeriesView, ...]
    references: tuple[ReferenceView, ...]
    truncated: bool
    available: bool
    reason: str | None
    generated_at: datetime
    notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class GridView:
    """The time grid that every series of an answer is on (E.60 #11).

    Each point stands at the start of its step, a multiple of ``step_seconds`` since the
    epoch. Requests with the same range and point cap have the same grid.

    Attributes:
        start: Start of the first step (UTC).
        end: End of the window (UTC); the last step may be cut short by it.
        step_seconds: The step.
        preset: The preset asked for, such as ``24h``; ``None`` for a custom range.
    """

    start: datetime
    end: datetime
    step_seconds: int
    preset: str | None


@dataclass(frozen=True, slots=True)
class GraphBatchView:
    """The graphs of several interfaces in one answer (DASH-001, E.52).

    Attributes:
        graphs: One graph for each interface asked for that exists, in the order asked.
        missing: The interfaces asked for that do not exist.
        grid: The shared time grid, when the request asked for one (E.60).
    """

    graphs: tuple[GraphView, ...]
    missing: tuple[UUID, ...]
    grid: GridView | None = None
