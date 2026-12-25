"""Whether devices answer, read from the ping and SNMP results in SQLite (E.56, MPOS-007).

Which devices lost a poll at all is one filtered scan of the window, so the
views read the full results of those few alone. A device that is down is asked
for its newest answer and for the first loss after it, so only the time it has
been down is read.

Dependencies:
    vakr.adapters.sqlite.telemetry.many: Reads of many series.
    vakr.ports.telemetry.change_marks: The rules and the results.

Safety:
    Read-only, inside one read transaction per call; every value is a bound parameter.

Example:
    >>> SqliteReachQuery.__name__
    'SqliteReachQuery'
"""

# SQL text interpolates checked partition names and fixed conditions only.
# ruff: noqa: S608

import sqlite3
from collections.abc import Sequence

from vakr.adapters.sqlite.telemetry.keys import find_key
from vakr.adapters.sqlite.telemetry.many import keys_of, newest_values, rows_of
from vakr.adapters.sqlite.telemetry.reads import native_start, sources
from vakr.adapters.sqlite.telemetry.store import SqliteTelemetryStore
from vakr.adapters.sqlite.telemetry.vocab import code_of
from vakr.domain.enums import IcmpState, ObservationType, SnmpState
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.quality import Quality
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.change_marks import (
    SAYS_NOTHING,
    LossMark,
    ReachRun,
    check_subjects,
    collapse,
)

_CLEAN = f"(quality_flags & {int(SAYS_NOTHING)}) = 0"
PLANNED = f"(quality_flags & {int(Quality.MAINTENANCE)}) <> 0"
"""The device was in maintenance, so a loss was planned (E.56 #9)."""
_SAID = (SnmpState.RESPONDING, SnmpState.PARTIAL, SnmpState.ERROR, SnmpState.TIMEOUT)
_REACH = {
    ObservationType.ICMP: ("obs_icmp", f"state <> {code_of(IcmpState.UNKNOWN)} AND {_CLEAN}",
                           f"state = {code_of(IcmpState.UNREACHABLE)}"),
    ObservationType.SNMP_DEVICE: (
        "obs_snmp",
        f"availability_state IN ({', '.join(str(code_of(s)) for s in _SAID)}) AND {_CLEAN}",
        f"availability_state = {code_of(SnmpState.TIMEOUT)}"),
}  # fmt: skip
"""The family of each kind of result, what says something of the device, and what is a loss."""


class SqliteReachQuery:
    """The reads of ``ChangeQuery`` that say whether a device answers."""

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

    def _bounds(self, conn: sqlite3.Connection, window: TimeWindow) -> tuple[int, int]:
        """Return a window in microseconds, from the native horizon at the earliest.

        Args:
            conn: Connection inside the read transaction.
            window: The window.

        Returns:
            tuple[int, int]: Start and end.

        Raises:
            sqlite3.Error: If the horizon cannot be read.
        """
        return native_start(conn, to_epoch_us(window.start)), to_epoch_us(window.end)

    def lossy(
        self, kind: ObservationType, collector_id: CollectorId, devices: Sequence[DeviceId],
        window: TimeWindow,
    ) -> frozenset[DeviceId]:  # fmt: skip
        """Return the devices that lost a poll; see the port.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            frozenset[DeviceId]: The devices.

        Raises:
            ValidationError: For another kind or too many subjects.
        """
        check_subjects(devices, kind)
        family, said, lost = _REACH[kind]
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            if col is None:
                return frozenset()
            hosts = keys_of(conn, self._store.keys, family, devices)
            query = ("DISTINCT series_key", f"{said} AND {lost} AND NOT {PLANNED}", "")
            rows = rows_of(conn, family, hosts, col, self._bounds(conn, window), query)
            return frozenset(hosts[key] for (key,) in rows)

    def reach_runs(
        self, kind: ObservationType, collector_id: CollectorId, devices: Sequence[DeviceId],
        window: TimeWindow, gap_us: int,
    ) -> dict[DeviceId, tuple[ReachRun, ...]]:  # fmt: skip
        """Return each device's runs; see the port.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector_id: The collector.
            devices: The devices.
            window: The window.
            gap_us: The longest pause inside one run.

        Returns:
            dict[DeviceId, tuple[ReachRun, ...]]: The runs.

        Raises:
            ValidationError: For another kind or too many subjects.
        """
        check_subjects(devices, kind)
        family, said, lost = _REACH[kind]
        results: dict[int, list[tuple[int, bool, bool]]] = {}
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            if col is None:
                return {}
            hosts = keys_of(conn, self._store.keys, family, devices)
            query = (f"series_key, ts_us, {lost}, {PLANNED}", said, "ORDER BY series_key, ts_us")
            bounds = self._bounds(conn, window)
            for key, at, gone, planned in rows_of(conn, family, hosts, col, bounds, query):
                results.setdefault(key, []).append((at, not gone, bool(planned)))
        return {hosts[key]: collapse(found, gap_us) for key, found in results.items()}

    def intervals(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, int]:
        """Return each device's longest effective interval; see the port.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, int]: Seconds.

        Raises:
            ValidationError: For too many subjects.
        """
        check_subjects(devices)
        out: dict[DeviceId, int] = {}
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            if col is None:
                return {}
            hosts = keys_of(conn, self._store.keys, "obs_poll", devices)
            query = ("series_key, MAX(effective_interval_s)", "1 = 1", "GROUP BY series_key")
            for key, longest in rows_of(conn, "obs_poll", hosts, col, self._bounds(conn, window),
                                        query):  # fmt: skip
                out[hosts[key]] = max(out.get(hosts[key], 0), longest)
        return out

    def losses(
        self, kind: ObservationType, collector_id: CollectorId, devices: Sequence[DeviceId],
        window: TimeWindow,
    ) -> dict[DeviceId, LossMark]:  # fmt: skip
        """Return when each device stopped answering; see the port.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector_id: The collector.
            devices: The devices.
            window: How far back to look.

        Returns:
            dict[DeviceId, LossMark]: One mark for each device with a result.

        Raises:
            ValidationError: For another kind or too many subjects.
        """
        check_subjects(devices, kind)
        family, said, lost = _REACH[kind]
        out: dict[DeviceId, LossMark] = {}
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            if col is None:
                return {}
            start, end = self._bounds(conn, window)
            hosts = keys_of(conn, self._store.keys, family, devices)
            newest = newest_values(conn, family, hosts, [col], (start, end),
                                   f"{said} AND NOT {lost}")  # fmt: skip
            for key, device in hosts.items():
                last = newest.get(key)
                after = (start if last is None else last + 1, end)
                first = _first(conn, family, (key, col), after, f"{said} AND {lost}")
                if last is not None or first is not None:
                    out[device] = LossMark(last, first)
        return out


def _first(
    conn: sqlite3.Connection, family: str, series: tuple[int, int], bounds: tuple[int, int],
    condition: str,
) -> int | None:  # fmt: skip
    """Return the time of one series' oldest row that meets a condition.

    Args:
        conn: Connection inside the read transaction.
        family: A native family.
        series: The series key and the collector key.
        bounds: ``(start_us, end_us)``.
        condition: Fixed SQL over the family's columns.

    Returns:
        int | None: Epoch microseconds, or ``None`` without such a row.

    Raises:
        sqlite3.Error: If a query fails.
    """
    for table in sources(conn, family, *bounds):  # day partitions oldest first, then staging
        row = conn.execute(
            f"SELECT ts_us FROM {table} WHERE series_key = ? AND collector_key = ? "
            f"AND ts_us >= ? AND ts_us < ? AND {condition} ORDER BY ts_us LIMIT 1",
            (*series, *bounds),
        ).fetchone()
        if row is not None:
            return int(row[0])
    return None
