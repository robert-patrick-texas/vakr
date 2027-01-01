"""One position's latency graph: smoke, median, jitter, and loss (12.6, MPOS-008, RET-006).

For each collector separately, ``position_latency`` reads the median RTT,
loss, and jitter series by the graph's plan and, when the plan is raw (a
window of at most 1,200 polls), every probe of every poll as the "smoke".
``notes_for`` states what the distribution and the loss mean at the
resolution actually used, so a reader never mistakes a band of medians for
individual probes, or an averaged loss for a counted one.

Dependencies:
    vakr.ports.telemetry: Series and raw reads.
    vakr.query.history_*, latency_views: Context, plans, reads, and views.

Safety:
    Bounded by the window, the point cap, and the probe cap. Lost probes
    stay ``None``; they are never a zero RTT (ICMP-005).

Example:
    >>> notes_for(raw=True)[0].startswith("Smoke: every probe")
    True
"""

from datetime import datetime
from functools import cache, partial
from typing import cast

from vakr.domain.catalog import Collector
from vakr.domain.downsampling import cap_for, ladder_width
from vakr.domain.enums import ObservationType
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.observations import IcmpObservation
from vakr.domain.series import Metric, TimeWindow
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.changes import ChangeBackend
from vakr.query.history_context import Subject, choose_collectors, interval_of
from vakr.query.history_fetch import SeriesAsk, read_series
from vakr.query.history_markers import flag_names
from vakr.query.history_requests import GraphRequest, Plan, plan_of
from vakr.query.latency_views import PollCounts, PositionLatency, SmokeMode, SmokePoint
from vakr.query.poll_intervals import read_intervals
from vakr.query.reads_from import counted_part, is_off
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import pages

PROBES_NOTE = (
    "Smoke: every probe's round-trip time of every poll; a lost probe has no value "
    "and is counted in the loss."
)
ENVELOPE_NOTE = (
    "Smoke: each point is one bucket: the mean of the per-poll median RTTs, with the lowest "
    "and highest per-poll median as the band. Individual probes are kept for the native "
    "retention period and shown for windows of up to 1,200 polls."
)
ROLLUP_NOTE = (
    "Beyond the native horizon, 15-minute rollups keep the minimum, mean, 95th percentile, "
    "and maximum of the per-poll median RTT and the summed probe counts; individual probes "
    "are not kept, and the band shows the lowest and highest bucket values."
)
LOSS_NOTE = (
    "Loss in a bucket: rollups compute it from summed probe counts (RET-008); native buckets "
    "average per-poll loss, which equals the counted loss when every poll sent the same "
    "number of probes (5 by default)."
)
POSITIONS_NOTE = "Each position is its own series; RTT, loss, and jitter are never merged."


def notes_for(*, raw: bool) -> tuple[str, ...]:
    """Return the notes that explain a latency view at its resolution.

    Args:
        raw: Whether the plan was raw (per-poll points and probes).

    Returns:
        tuple[str, ...]: Operator explanations.

    Raises:
        None
    """
    if raw:
        return (PROBES_NOTE, POSITIONS_NOTE)
    return (ENVELOPE_NOTE, ROLLUP_NOTE, LOSS_NOTE, POSITIONS_NOTE)


def read_probes(
    backend: TelemetryBackend,
    device: DeviceId,
    collector: CollectorId,
    window: TimeWindow,
    cap: int,
) -> tuple[tuple[SmokePoint, ...], bool]:
    """Read every probe cycle of one position in the window, oldest first.

    Args:
        backend: The telemetry view.
        device: The device.
        collector: The position's collector.
        window: The window.
        cap: Most polls to return.

    Returns:
        tuple: The smoke points, and True when more polls existed.

    Raises:
        StorageError: If the store cannot be read.
    """
    found, more = pages(
        lambda p: backend.query.read_raw(
            ObservationType.ICMP, device, window, p, collector_id=collector
        ),
        cap,
    )
    points = tuple(
        SmokePoint(o.timestamp, o.rtts_us, o.median_rtt_us, o.loss_pct, flag_names(int(o.quality)))
        for o in found
        if isinstance(o, IcmpObservation)
    )
    return points, more


def position_latency(
    backend: TelemetryBackend,
    device: DeviceId,
    collector: Collector,
    window: TimeWindow,
    how: Plan,
    cap: int,
    interval_s: float,
) -> PositionLatency:
    """Build one position's latency evidence.

    Args:
        backend: The telemetry view.
        device: The device.
        collector: The position.
        window: The window.
        how: The graph's plan.
        cap: Point cap per series, and the probe cap in ``probes`` mode.
        interval_s: The position's newest effective poll interval.

    Returns:
        PositionLatency: Smoke, median, loss, and jitter for this position.

    Raises:
        StorageError: If the store cannot be read.
    """
    every = cache(partial(read_intervals, backend, device, collector.id, window, interval_s))

    def ask(metric: Metric, label: str) -> SeriesAsk:
        """Describe one ICMP series of this position.

        Args:
            metric: The metric.
            label: Legend text.

        Returns:
            SeriesAsk: The request.

        Raises:
            None
        """
        return SeriesAsk(device, collector, metric, label, interval_s, every)

    probes, more = (
        read_probes(backend, device, collector.id, window, cap) if how.raw else ((), False)
    )
    if more:  # it was polled more often than now: buckets show all of it (E.82 #6)
        probes, how = (), how._replace(raw=False)
    median = read_series(backend, ask(Metric.RTT_MEDIAN_US, "Median RTT"), window, how, cap)
    loss = read_series(backend, ask(Metric.LOSS_PCT, "Loss"), window, how, cap)
    jitter = read_series(backend, ask(Metric.JITTER_US, "Jitter"), window, how, cap)
    mode = SmokeMode.PROBES if how.raw else SmokeMode.MEDIAN_ENVELOPE
    return PositionLatency(
        collector.id, collector.position, mode, probes, median, loss, jitter,
        count_polls(backend, device, collector.id, window),
    )  # fmt: skip


def count_polls(
    backend: TelemetryBackend, device: DeviceId, collector: CollectorId, window: TimeWindow
) -> PollCounts:
    """Count the polls of a window that lost a probe, poll by poll (RET-008, E.56 #14).

    Args:
        backend: The telemetry view.
        device: The device.
        collector: The position's collector.
        window: The window.

    Returns:
        PollCounts: The counts of the part of the window whose polls are kept one by one.

    Raises:
        StorageError: If the store cannot be read.
    """
    horizon = backend.retention.native_horizon()
    if horizon is not None and horizon >= window.end:
        return PollCounts(None, None, None, None, "single polls are no longer kept for this range")
    found = cast(ChangeBackend, backend).changes.poll_losses(device, collector, window)
    cut = horizon if horizon is not None and horizon > window.start else None
    why = None if cut is None else "older polls are kept as 15-minute summaries, not one by one"
    return PollCounts(found.measured, found.with_loss, found.unanswered, cut, why)


def latency_positions(
    backend: TelemetryBackend,
    subject: Subject,
    request: GraphRequest,
    window: TimeWindow,
    settings: QuerySettings,
    now: datetime,
) -> tuple[list[PositionLatency], bool]:
    """Read every chosen position's latency evidence, each separately (MPOS-008).

    A collector that was Off for the whole window has none: it was not to poll the device, so
    an empty graph with the word "gap" would be wrong (E.87 #7). The line of one that was retired
    in the window ends there (MPOS-012).

    Args:
        backend: The telemetry view.
        subject: The device's inventory.
        request: The request (collector, source, point cap).
        window: The resolved window.
        settings: Defaults.
        now: Reference time (UTC).

    Returns:
        tuple: One entry per position, and whether every plan was raw.

    Raises:
        StorageError: If the store cannot be read.
        ValidationError: If the store refuses the request.
    """
    chosen = choose_collectors(subject.counted_in(window), request.collector_id, "", every=True)
    if request.collector_id is None:
        chosen = tuple(c for c in chosen if not is_off(subject.device, c.id, window))
    horizon, rollups = backend.retention.native_horizon(), backend.capabilities.rollups
    found = []
    for c in chosen:
        interval = interval_of(backend, subject.device, c, settings, now)
        how = plan_of(request, window, interval, horizon=horizon, rollups=rollups)
        part, cap = counted_part(c, window), request.max_points
        if part != window and not how.raw:  # the store takes the step from the cap
            step_s = request.step_s or ladder_width(window.duration.total_seconds(), cap)
            cap = min(cap, cap_for(part.duration.total_seconds(), step_s))
        found.append(position_latency(backend, subject.device.id, c, part, how, cap, interval))
    return found, all(p.smoke_mode is SmokeMode.PROBES for p in found)
