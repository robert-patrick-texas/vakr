"""In-memory telemetry storage: observations, rollup buckets, and the native horizon.

``MemoryTelemetryStore`` holds everything one telemetry backend would: native
observations keyed by observation UUID (the deduplication key, STORE-009),
rollup buckets keyed by their identity, the native horizon set by
retention, and which 15-minute buckets the ranking projection lists
(E.28: storing an interface sample unlists its bucket). The writer and
collector-health ports here operate on it.

Dependencies:
    threading: Serialises writes.
    vakr.domain, vakr.ports.telemetry: Observations and result types.

Safety:
    A batch is validated completely before any observation is stored, so a
    rejected batch writes nothing (STORE-010).

Example:
    >>> store = MemoryTelemetryStore(rollups=False)
    >>> store.capabilities.rollups, store.policy.native.days
    (False, 30)
"""

import threading
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from vakr.domain.errors import ValidationError
from vakr.domain.ids import BatchId, CollectorId, DeviceId
from vakr.domain.observations import (
    CollectorHealthObservation,
    DevicePoll,
    IcmpObservation,
    InterfaceObservation,
    Observation,
    observation_type,
)
from vakr.domain.projections import latest
from vakr.domain.rollups import ROLLUP_SETTLE, bucket_start
from vakr.domain.series import Metric
from vakr.domain.state import RollupBucket
from vakr.ports.telemetry.results import RetentionPolicy, TelemetryCapabilities, WriteResult
from vakr.ports.telemetry.usual import UsualFigure

COMPACT_RETENTION = RetentionPolicy(native=timedelta(days=30), rollup=timedelta(days=400))
"""Compact profile retention: 30 days native, rollups through day 400 (5.1, E.10)."""

_ROLLED = (DevicePoll, IcmpObservation, InterfaceObservation)
"""What a rollup rests on: a poll record gives the samples that were expected (E.60 #24)."""

type BucketKey = tuple[UUID, UUID, Metric, datetime, int]


class MemoryTelemetryStore:
    """All telemetry of one in-memory backend.

    Attributes:
        lock: Serialises writes and retention.
        capabilities: What this backend supports.
        policy: Retention policy.
        observations: Observation UUID to observation.
        buckets: Bucket identity to bucket.
        horizon: Latest native cutoff applied, or ``None``.
        projected: Starts of the buckets the ranking projection lists (E.28).
        usual: The usual latency of each device at each collector (E.60).
        late: Buckets that got results late, and how many writes brought some (E.60 #24).
        known: Every collector that ever sent an observation; retention leaves it (MPOS-013).
    """

    def __init__(
        self,
        *,
        rollups: bool = True,
        max_batch_rows: int = 50_000,
        policy: RetentionPolicy = COMPACT_RETENTION,
    ) -> None:
        """Create an empty store.

        Args:
            rollups: Whether to serve rollups (``False`` imitates a backend
                that has none yet).
            max_batch_rows: Largest accepted batch (STORE-011 upper target).
            policy: Retention policy.

        Returns:
            None

        Raises:
            ValidationError: If ``max_batch_rows`` is not positive.
        """
        self.lock = threading.Lock()
        self.capabilities = TelemetryCapabilities(rollups=rollups, max_batch_rows=max_batch_rows)
        self.policy = policy
        self.observations: dict[UUID, Observation] = {}
        self.buckets: dict[BucketKey, RollupBucket] = {}
        self.horizon: datetime | None = None
        self.projected: set[datetime] = set()
        self.usual: dict[tuple[CollectorId, DeviceId], UsualFigure] = {}
        self.late: dict[datetime, int] = {}
        self.known: set[CollectorId] = set()


class MemoryObservationWriter:
    """``ObservationWriter`` over a ``MemoryTelemetryStore``."""

    def __init__(self, store: MemoryTelemetryStore) -> None:
        """Bind the writer.

        Args:
            store: The store.

        Returns:
            None

        Raises:
            None
        """
        self._store = store

    def write_batch(self, batch_id: BatchId, observations: Sequence[Observation]) -> WriteResult:
        """Store a batch, skipping known observation IDs.

        Args:
            batch_id: The batch UUID.
            observations: The observations.

        Returns:
            WriteResult: Inserted and duplicate counts.

        Raises:
            ValidationError: If the batch is too large or holds a non-observation.
        """
        if len(observations) > self._store.capabilities.max_batch_rows:
            raise ValidationError(
                f"batch of {len(observations)} exceeds max_batch_rows "
                f"{self._store.capabilities.max_batch_rows}"
            )
        for observation in observations:
            observation_type(observation)
        inserted, late, due = 0, set[datetime](), datetime.now(UTC) - ROLLUP_SETTLE
        with self._store.lock:
            for observation in observations:
                if observation.observation_id not in self._store.observations:
                    self._store.observations[observation.observation_id] = observation
                    self._store.known.add(observation.collector_id)
                    inserted += 1
                    if isinstance(observation, InterfaceObservation):
                        self._store.projected.discard(bucket_start(observation.timestamp))
                    if isinstance(observation, _ROLLED) and observation.timestamp < due:
                        late.add(bucket_start(observation.timestamp))
            for at in late:
                self._store.late[at] = self._store.late.get(at, 0) + 1
        return WriteResult(batch_id, inserted, len(observations) - inserted)


class MemoryCollectorHealthRepository:
    """``CollectorHealthRepository`` over a ``MemoryTelemetryStore``."""

    def __init__(self, store: MemoryTelemetryStore) -> None:
        """Bind the repository.

        Args:
            store: The store.

        Returns:
            None

        Raises:
            None
        """
        self._store = store

    def known(self, collector_id: CollectorId) -> bool:
        """Tell whether the store ever held an observation of a collector.

        Args:
            collector_id: The collector.

        Returns:
            bool: Also after retention took all of them.

        Raises:
            None
        """
        return collector_id in self._store.known

    def latest(self, collector_id: CollectorId) -> CollectorHealthObservation | None:
        """Return the newest health snapshot of a collector.

        Args:
            collector_id: The collector.

        Returns:
            CollectorHealthObservation | None: The snapshot, or ``None``.

        Raises:
            None
        """
        snapshots = [
            o for o in self._store.observations.values()
            if isinstance(o, CollectorHealthObservation) and o.collector_id == collector_id
        ]  # fmt: skip
        return latest(snapshots)
