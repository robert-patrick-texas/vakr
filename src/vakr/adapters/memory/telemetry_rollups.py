"""In-memory ``RollupRepository``: rollup buckets by identity, and the late ones (E.10, E.60 #24).

Dependencies:
    vakr.adapters.memory.telemetry_store: The storage, whose writer marks late buckets.

Safety:
    A backend without rollups refuses every method (5.2 rule 5).

Example:
    >>> from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
    >>> MemoryRollupRepository(MemoryTelemetryStore()).coverage_end() is None
    True
"""

import itertools
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
from vakr.domain.checks import require_int
from vakr.domain.ids import CollectorId
from vakr.domain.series import MAX_SERIES_POINTS, Metric, TimeWindow
from vakr.domain.state import RollupBucket
from vakr.ports.telemetry.results import LateBucket


class MemoryRollupRepository:
    """``RollupRepository`` over a ``MemoryTelemetryStore``."""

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

    def _require_enabled(self) -> None:
        """Refuse use on a backend without rollups.

        Args:
            None

        Returns:
            None

        Raises:
            NotImplementedError: If rollups are disabled.
        """
        if not self._store.capabilities.rollups:
            raise NotImplementedError("this telemetry backend has no rollups")

    def write(self, buckets: Sequence[RollupBucket]) -> int:
        """Insert or replace buckets by identity.

        Args:
            buckets: Buckets.

        Returns:
            int: Buckets written.

        Raises:
            NotImplementedError: If rollups are disabled.
        """
        self._require_enabled()
        with self._store.lock:
            for b in buckets:
                key = (b.subject_id, b.collector_id, b.metric, b.bucket_start, b.bucket_seconds)
                self._store.buckets[key] = b
        return len(buckets)

    def read(
        self, subject_id: UUID, collector_id: CollectorId, metric: Metric, window: TimeWindow,
        *, limit: int,
    ) -> tuple[RollupBucket, ...]:  # fmt: skip
        """Return buckets starting in the window, oldest first.

        Args:
            subject_id: Interface or device.
            collector_id: The collector.
            metric: The metric.
            window: Window on ``bucket_start``.
            limit: Maximum buckets.

        Returns:
            tuple[RollupBucket, ...]: The buckets.

        Raises:
            NotImplementedError: If rollups are disabled.
            ValidationError: If ``limit`` is out of range.
        """
        self._require_enabled()
        require_int(limit, "limit", minimum=1, maximum=MAX_SERIES_POINTS)
        found = [
            b for b in self._store.buckets.values()
            if b.subject_id == subject_id and b.collector_id == collector_id
            and b.metric is metric and window.contains(b.bucket_start)
        ]  # fmt: skip
        found.sort(key=lambda b: (b.bucket_start, b.bucket_seconds))
        return tuple(found[:limit])

    def coverage_end(self) -> datetime | None:
        """Return the latest stored bucket end.

        Args:
            None

        Returns:
            datetime | None: The rollup frontier.

        Raises:
            NotImplementedError: If rollups are disabled.
        """
        self._require_enabled()
        return max((b.bucket_end for b in self._store.buckets.values()), default=None)

    def late(self, window: TimeWindow, *, limit: int) -> tuple[LateBucket, ...]:
        """Return the marked buckets that start in a window, oldest first; see the port.

        Args:
            window: The window.
            limit: Most buckets.

        Returns:
            tuple[LateBucket, ...]: The buckets.

        Raises:
            NotImplementedError: If rollups are disabled.
        """
        self._require_enabled()
        horizon = self._store.horizon or window.start
        marks = (LateBucket(at, n) for at, n in sorted(self._store.late.items())
                 if window.contains(at) and at >= horizon)  # fmt: skip
        return tuple(itertools.islice(marks, max(limit, 0)))

    def rolled(self, bucket: LateBucket) -> None:
        """Forget a mark, unless a later write marked the bucket again.

        Args:
            bucket: The mark, as read before the bucket was rolled up.

        Returns:
            None

        Raises:
            NotImplementedError: If rollups are disabled.
        """
        self._require_enabled()
        with self._store.lock:
            if self._store.late.get(bucket.start) == bucket.writes:
                del self._store.late[bucket.start]
