"""``UsualLatency`` for the SQLite telemetry store: ``latency_usual``, schema 7 (E.60).

``refresh`` reads the 15-minute rollups of one device at a time, a contiguous
key range in each month partition, and unpacks the delay and the jitter of each
row. The medians are written in one short transaction, so the write lock is
never held while rollups are read. ``figures`` is one primary-key range.
``extremes`` and ``paths`` read the native results as ``many`` describes.

Dependencies:
    vakr.adapters.sqlite.telemetry.many, rollup_codec, partitions: Reads and payloads.
    vakr.logic.usual: The median, and how many steps it needs.

Safety:
    Table names come from the catalog via ``layout.checked``; every value is a bound
    parameter. Reads are bounded by the devices and the window.

Example:
    >>> SqliteUsualLatency.__name__
    'SqliteUsualLatency'
"""

# SQL text interpolates checked partition names only.
# ruff: noqa: S608

import sqlite3
from collections.abc import Mapping, Sequence
from datetime import datetime

from vakr.adapters.sqlite.encoding import decode_time
from vakr.adapters.sqlite.telemetry.keys import find_key
from vakr.adapters.sqlite.telemetry.many import keys_of, last_rows, rows_of
from vakr.adapters.sqlite.telemetry.partitions import ROLLUP_HORIZON, spans, state
from vakr.adapters.sqlite.telemetry.reads import native_start
from vakr.adapters.sqlite.telemetry.rollup_codec import decode_payload
from vakr.adapters.sqlite.telemetry.store import SqliteTelemetryStore
from vakr.adapters.sqlite.telemetry.vocab import ROLLUP_SLOTS
from vakr.domain.downsampling import Cell
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import Metric, TimeWindow
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.logic.usual import USUAL_WINDOW, usual_of
from vakr.ports.telemetry.usual import PathStep, Ping, UsualFigure, check_devices

_US = 1_000_000
_STEP_US = ROLLUP_BUCKET_SECONDS * _US
_DELAY = ROLLUP_SLOTS["roll_icmp"][Metric.RTT_MEDIAN_US]
_JITTER = ROLLUP_SLOTS["roll_icmp"][Metric.JITTER_US]
_DUE = (
    "SELECT c.collector_key, d.device_key FROM dict_collector c CROSS JOIN dict_device d "
    "LEFT JOIN latency_usual u ON u.collector_key = c.collector_key "
    "AND u.series_key = d.device_key WHERE u.computed_us IS NULL OR u.computed_us < ? "
    "ORDER BY u.computed_us, c.collector_key, d.device_key LIMIT ?"
)
"""NULL sorts first, so a device without a figure is worked out before an old one."""

type Figures = tuple[int, float | None, float | None]
"""Steps with a delay, the usual delay, and the usual jitter."""


def _medians(conn: sqlite3.Connection, series: tuple[int, int], bounds: tuple[int, int]) -> Figures:
    """Work out the usual figures of one device at one collector.

    Args:
        conn: Connection inside a read transaction.
        series: ``(collector key, device key)``.
        bounds: ``(start_us, end_us)`` of the 14 days.

    Returns:
        Figures: The count of steps and the medians.

    Raises:
        StorageError: If a stored payload is damaged.
        sqlite3.Error: If a query fails.
    """
    delays: dict[int, float] = {}
    jitters: dict[int, float] = {}
    for name, month_us in spans(conn, "roll_icmp", *bounds):
        rows = conn.execute(
            f"SELECT bucket_offset_s, payload FROM {name} "
            "WHERE series_key = ? AND collector_key = ? AND bucket_offset_s >= ? "
            "AND bucket_offset_s < ? AND width_adj_s = 0",
            (series[1], series[0], *(-(-(us - month_us) // _US) for us in bounds)),
        )
        for offset, payload in rows:
            found, at = decode_payload(payload), month_us // _US + offset
            for slot, values in ((_DELAY, delays), (_JITTER, jitters)):
                if slot in found and (mean := found[slot].mean) is not None:
                    values[at] = mean
    return len(delays), usual_of(delays), usual_of(jitters)


def _step(number: int, cell: Cell | None) -> PathStep:
    """Return one step of a path.

    Args:
        number: The step, counted from the epoch.
        cell: Its readings, if any.

    Returns:
        PathStep: Their mean, and when the first and the last were taken.

    Raises:
        None
    """
    at = from_epoch_us(number * _STEP_US)
    if cell is None or cell.first_us is None or cell.last_us is None:
        return PathStep(at, None)
    return PathStep(at, cell.total / cell.valid, from_epoch_us(cell.first_us),
                    from_epoch_us(cell.last_us))  # fmt: skip


class SqliteUsualLatency:
    """``UsualLatency`` over one ``SqliteTelemetryStore``."""

    def __init__(self, store: SqliteTelemetryStore) -> None:
        """Bind the port.

        Args:
            store: The open store.

        Returns:
            None

        Raises:
            None
        """
        self._store = store

    def refresh(self, now: datetime, *, older_than: datetime, limit: int) -> int:
        """Work out the figures that are due, the oldest first; see the port.

        Args:
            now: The end of the 14 days (UTC).
            older_than: Figures worked out before this time are due.
            limit: Most series in this call.

        Returns:
            int: Series handled.

        Raises:
            StorageError: If the store cannot be read or written.
        """
        end = to_epoch_us(now)
        with self._store.reading() as conn:
            due = conn.execute(_DUE, (to_epoch_us(older_than), limit)).fetchall()
            expired = state(conn, ROLLUP_HORIZON) or 0
            bounds = (max(to_epoch_us(now - USUAL_WINDOW), expired), end)
            found = [((c, d), _medians(conn, (c, d), bounds)) for c, d in due]
        if found:
            with self._store.writing() as conn:
                conn.executemany(
                    "INSERT OR REPLACE INTO latency_usual (collector_key, series_key, computed_us, "
                    "steps, delay_us, jitter_us) VALUES (?, ?, ?, ?, ?, ?)",
                    [(*series, end, *figures) for series, figures in found],
                )
        return len(found)

    def figures(
        self, collector_id: CollectorId, devices: Sequence[DeviceId]
    ) -> dict[DeviceId, UsualFigure]:
        """Return the stored figures; see the port.

        Args:
            collector_id: The collector.
            devices: The devices.

        Returns:
            dict[DeviceId, UsualFigure]: By device.

        Raises:
            ValidationError: For too many devices.
        """
        check_devices(devices)
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            if col is None:
                return {}
            hosts = keys_of(conn, self._store.keys, "obs_icmp", devices)
            rows = conn.execute("SELECT series_key, delay_us, jitter_us, steps, computed_us "
                                "FROM latency_usual WHERE collector_key = ?", (col,))  # fmt: skip
            return {hosts[key]: UsualFigure(delay, jitter, steps, decode_time(at))
                    for key, delay, jitter, steps, at in rows if key in hosts}  # fmt: skip

    def recent(
        self, collector_id: CollectorId, since: Mapping[DeviceId, datetime], *, most: int
    ) -> dict[DeviceId, tuple[Ping, ...]]:
        """Return the last readings of each device, the newest first; see the port.

        Args:
            collector_id: The collector.
            since: The devices, each with the time from which a reading counts.
            most: Most readings of a device.

        Returns:
            dict[DeviceId, tuple[Ping, ...]]: By device.

        Raises:
            ValidationError: For too many devices.
        """
        check_devices(since)
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            if col is None:
                return {}
            hosts = keys_of(conn, self._store.keys, "obs_icmp", list(since))
            rows = last_rows(conn, "obs_icmp", {k: to_epoch_us(since[d]) for k, d in hosts.items()},
                             col, ("median_rtt_us, jitter_us", "median_rtt_us IS NOT NULL"),
                             most)  # fmt: skip
        return {hosts[key]: tuple(Ping(from_epoch_us(at), delay, jitter)
                                  for _, at, delay, jitter in found)
                for key, found in rows.items()}  # fmt: skip

    def extremes(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, tuple[float, float]]:
        """Return the lowest and the highest delay of each device; see the port.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, tuple[float, float]]: In microseconds.

        Raises:
            ValidationError: For too many devices.
        """
        query = ("series_key, min(median_rtt_us), max(median_rtt_us)",
                 "median_rtt_us IS NOT NULL", "GROUP BY series_key")  # fmt: skip
        out: dict[DeviceId, tuple[float, float]] = {}
        for device, low, high in self._pings(collector_id, devices, window, query):
            was = out.get(device, (low, high))
            out[device] = (min(was[0], float(low)), max(was[1], float(high)))
        return out

    def paths(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, tuple[PathStep, ...]]:
        """Return the recent path of each device in 15-minute steps; see the port.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, tuple[PathStep, ...]]: One step for each quarter of an hour.

        Raises:
            ValidationError: For too many devices.
        """
        query = (f"series_key, ts_us / {_STEP_US}, sum(median_rtt_us), count(*), min(ts_us), "
                 "max(ts_us)", "median_rtt_us IS NOT NULL", "GROUP BY 1, 2")  # fmt: skip
        sums: dict[DeviceId, dict[int, Cell]] = {}
        for device, step, total, count, *taken in self._pings(collector_id, devices, window, query):
            cell = sums.setdefault(device, {}).setdefault(step, Cell())
            cell.add(count, count, 0.0, 0.0, total, 0, (taken[0], taken[1]))
        first, last = to_epoch_us(window.start) // _STEP_US, -(-to_epoch_us(window.end) // _STEP_US)
        return {device: tuple(_step(n, steps.get(n)) for n in range(first, last))
                for device, steps in sums.items()}  # fmt: skip

    def _pings(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow,
        query: tuple[str, str, str],
    ) -> list[tuple]:  # fmt: skip
        """Aggregate the ping results of many devices, table by table.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window.
            query: The select list (the series key first), a condition, and the grouping.

        Returns:
            list[tuple]: Each row with the device in place of its key.

        Raises:
            ValidationError: For too many devices.
        """
        check_devices(devices)
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            if col is None:
                return []
            hosts = keys_of(conn, self._store.keys, "obs_icmp", devices)
            bounds = (native_start(conn, to_epoch_us(window.start)), to_epoch_us(window.end))
            rows = rows_of(conn, "obs_icmp", hosts, col, bounds, query)
            return [(hosts[key], *rest) for key, *rest in rows]
