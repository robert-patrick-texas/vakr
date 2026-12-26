"""Folds one span of the in-memory telemetry into buckets, from samples or from rollups (10.6).

These scans are the reference that the SQL of the SQLite store must match: the same
samples in the same buckets, by the rules of ``vakr.domain.downsampling``.

Dependencies:
    vakr.adapters.memory.telemetry_store: Storage.
    vakr.domain: Bucketing rules, observations, and rollups.

Safety:
    Read-only; every scan is bounded by a span.

Example:
    >>> from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
    >>> from vakr.domain.ids import CollectorId, InterfaceId, new_id
    >>> which = (new_id(InterfaceId), new_id(CollectorId), Metric.IN_BPS)
    >>> dict(native_cells(MemoryTelemetryStore(), which, (0, 60), 60))
    {}
"""

from collections import defaultdict
from uuid import UUID

from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
from vakr.domain.downsampling import Cell, slot_times
from vakr.domain.enums import ObservationType
from vakr.domain.observations import IcmpObservation, InterfaceObservation, observation_subject
from vakr.domain.quarters import QUARTER_US
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import Metric, metric_value
from vakr.domain.timestamps import to_epoch_us

_US = 1_000_000

type Which = tuple[UUID, UUID, Metric]
"""Subject, collector, and metric of one series."""


def native_cells(
    store: MemoryTelemetryStore, which: Which, bounds: tuple[int, int], width: int
) -> dict[int, Cell]:
    """Fold native samples of one span into buckets.

    Args:
        store: The store.
        which: Interface or device, collector, and metric.
        bounds: ``(start_us, end_us)`` of the span.
        width: Bucket width in seconds.

    Returns:
        dict[int, Cell]: Bucket index to its folded aggregates.

    Raises:
        None
    """
    subject, collector, metric = which
    icmp = metric.observation_type is ObservationType.ICMP
    expected = IcmpObservation if icmp else InterfaceObservation
    cells: dict[int, Cell] = defaultdict(Cell)
    for o in list(store.observations.values()):
        if not isinstance(o, expected) or o.collector_id != collector:
            continue
        ts, v = to_epoch_us(o.timestamp), metric_value(o, metric)
        if observation_subject(o) != subject or not bounds[0] <= ts < bounds[1]:
            continue
        cells[ts // (width * _US)].add(1, v is not None, v, v, v or 0.0, int(o.quality),
                                      (ts, ts, None if v is None else ts))  # fmt: skip
    return cells


def rollup_cells(
    store: MemoryTelemetryStore, which: Which, bounds: tuple[int, int], width: int,
    rolled: dict[int, float | None],
) -> dict[int, Cell]:  # fmt: skip
    """Re-bucket stored 15-minute rollups of one span to ``width``.

    Args:
        store: The store.
        which: Interface or device, collector, and metric.
        bounds: ``(start_us, end_us)`` on ``bucket_start``.
        width: Bucket width in seconds, at least 15 minutes.
        rolled: Receives the mean of each rollup by its quarter-hour (E.72).

    Returns:
        dict[int, Cell]: Bucket index to its folded aggregates.

    Raises:
        None
    """
    cells: dict[int, Cell] = defaultdict(Cell)
    for b in list(store.buckets.values()):
        start = to_epoch_us(b.bucket_start)
        if (b.subject_id, b.collector_id, b.metric) != which:
            continue
        if b.bucket_seconds != ROLLUP_BUCKET_SECONDS or not bounds[0] <= start < bounds[1]:
            continue
        rolled[start // QUARTER_US] = b.mean if b.valid_count else None
        total, times = (b.mean or 0.0) * b.valid_count, slot_times(start, b.valid_count)
        cells[start // (width * _US)].add(b.sample_count, b.valid_count, b.minimum,
                                          b.maximum, total, int(b.quality), times)  # fmt: skip
    return cells
