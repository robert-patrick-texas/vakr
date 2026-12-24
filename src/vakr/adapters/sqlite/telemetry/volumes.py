"""``VolumeQuery`` for the SQLite telemetry store: octets from what is stored (E.60 #13, #14).

The samples of an interface lie side by side in each day partition, in time
order, so one pass over them gives each counter with the one before it, and
``logic.volume.Tally`` takes the difference. A short stretch before the window is
read too, for the counter that the first sample is compared with.

Dependencies:
    vakr.adapters.sqlite.telemetry.many, rollup_reads: Native and rolled-up rows.
    vakr.logic.volume: How octets are counted.

Safety:
    Read-only, inside one read transaction, so that no sample is counted twice while the
    writer moves rows. Every value is a bound parameter.

Example:
    >>> SqliteVolumeQuery.__name__
    'SqliteVolumeQuery'
"""

import sqlite3
from collections.abc import Sequence
from datetime import datetime

from vakr.adapters.sqlite.encoding import decode_time
from vakr.adapters.sqlite.telemetry.keys import find_key
from vakr.adapters.sqlite.telemetry.many import keys_of, rows_of
from vakr.adapters.sqlite.telemetry.reads import horizon
from vakr.adapters.sqlite.telemetry.rollup_reads import stored_slots
from vakr.adapters.sqlite.telemetry.store import SqliteTelemetryStore
from vakr.adapters.sqlite.telemetry.vocab import code_of, from_signed64
from vakr.domain.enums import CounterFamily
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import Metric, TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.logic.volume import NARROW, WIDE, Tally
from vakr.ports.telemetry.volumes import LOOK_BACK, SideCount, VolumeCount

_COLUMNS = ("series_key, ts_us, sample_elapsed_us, counter_family, in_octets, in_bps, out_octets, "
            "out_bps")  # fmt: skip
_ORDER = "ORDER BY series_key, ts_us, observation_uuid"
_LEGACY = code_of(CounterFamily.LEGACY32)
_LOOK_BACK_US = int(LOOK_BACK.total_seconds()) * 1_000_000
_BUCKET_US = ROLLUP_BUCKET_SECONDS * 1_000_000

type Sides = tuple[Tally, Tally]
"""The octets in, and the octets out."""


class SqliteVolumeQuery:
    """``VolumeQuery`` over one ``SqliteTelemetryStore``."""

    def __init__(self, store: SqliteTelemetryStore) -> None:
        """Bind the query.

        Args:
            store: The open store.

        Returns:
            None

        Raises:
            None
        """
        self._store = store

    def exact_from(self) -> datetime | None:
        """Return the native horizon; see the port.

        Args:
            None

        Returns:
            datetime | None: Where single samples begin.

        Raises:
            StorageError: If the store cannot be read.
        """
        with self._store.reading() as conn:
            cut = horizon(conn)
        return None if cut is None else decode_time(cut)

    def volumes(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId], window: TimeWindow
    ) -> dict[InterfaceId, VolumeCount]:
        """Count the octets of each interface; see the port.

        Args:
            collector_id: The collector.
            interfaces: The interfaces.
            window: The window.

        Returns:
            dict[InterfaceId, VolumeCount]: Every interface asked for.

        Raises:
            StorageError: If the store cannot be read.
        """
        totals: dict[InterfaceId, Sides] = {i: (Tally(), Tally()) for i in interfaces}
        start, end = to_epoch_us(window.start), to_epoch_us(window.end)
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            expired = horizon(conn)
            cut = start if expired is None else min(max(expired, start), end)
            if col is not None:
                ports = keys_of(conn, self._store.keys, "obs_iface", interfaces)
                first = (
                    cut - _LOOK_BACK_US if expired is None else max(cut - _LOOK_BACK_US, expired)
                )
                rows = rows_of(conn, "obs_iface", ports, col, (first, end),
                               (_COLUMNS, "1 = 1", _ORDER))  # fmt: skip
                for key, at, elapsed, family, *read in rows:
                    modulus = NARROW if family == _LEGACY else WIDE
                    for side, tally in enumerate(totals[ports[key]]):
                        tally.sample(from_signed64(read[2 * side]), read[2 * side + 1], elapsed,
                                     modulus, counts=at >= cut)  # fmt: skip
                if cut > start:
                    for interface, sides in totals.items():
                        self._add_rolled(conn, (interface, collector_id), (start, cut), sides)
        return {i: VolumeCount(*(SideCount(t.octets, t.measured_us) for t in sides))
                for i, sides in totals.items()}  # fmt: skip

    def _add_rolled(
        self, conn: sqlite3.Connection, series: tuple[InterfaceId, CollectorId],
        bounds: tuple[int, int], sides: Sides,
    ) -> None:  # fmt: skip
        """Add one interface's octets from its 15-minute buckets.

        Args:
            conn: Connection inside the read transaction.
            series: The interface and the collector.
            bounds: ``(start_us, end_us)`` before the native horizon.
            sides: What was counted so far.

        Returns:
            None

        Raises:
            StorageError: If a stored payload is damaged.
        """
        for metric, tally in zip((Metric.IN_BPS, Metric.OUT_BPS), sides, strict=True):
            # The first bucket may begin before the window: only what lies inside it counts.
            whole = (bounds[0] // _BUCKET_US * _BUCKET_US, bounds[1])
            for at, _, a in stored_slots(self._store, conn, *series, metric, whole,
                                         ROLLUP_BUCKET_SECONDS):  # fmt: skip
                inside = min(at + _BUCKET_US, bounds[1]) - max(at, bounds[0])
                tally.bucket(a.mean, a.valid_count, a.expected_count, inside)
