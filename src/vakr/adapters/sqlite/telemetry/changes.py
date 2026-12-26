"""``ChangeQuery`` for the SQLite telemetry store: what changed, for many subjects (E.56).

Status records live in one table clustered on the interface, so a port's
newest record is one seek, and so is its last traffic (``port_newest_reads``, E.69). SNMP answers
and ping results are read as ``many`` describes. ``reach`` holds the reads of whether a device
answers.

Dependencies:
    vakr.adapters.sqlite.telemetry.many, port_newest_reads, reach: Reads of many series, of the
    last traffic, and of answers.
    vakr.ports.telemetry.change_marks: The rules and the results.

Safety:
    Read-only, inside one read transaction per call; every value is a bound parameter.

Example:
    >>> SqliteChangeQuery.__name__
    'SqliteChangeQuery'
"""

# SQL text interpolates placeholders, the fixed status table and fixed conditions only.
# ruff: noqa: S608

import itertools
import sqlite3
from collections.abc import Collection, Sequence
from typing import Any

from vakr.adapters.sqlite.telemetry.keys import find_key
from vakr.adapters.sqlite.telemetry.many import (
    CHUNK,
    keys_of,
    marks,
    newest_values,
    rows_of,
)
from vakr.adapters.sqlite.telemetry.port_newest_reads import last_traffic
from vakr.adapters.sqlite.telemetry.reach import PLANNED, SqliteReachQuery
from vakr.adapters.sqlite.telemetry.reads import NOT_ATTEMPTED_BIT, native_start
from vakr.adapters.sqlite.telemetry.vocab import code_of
from vakr.domain.enums import IcmpState, SnmpState
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.ports.telemetry.change_marks import LinkMarks, PollLosses, StatusLog, check_subjects

_STATUS = "obs_ifstat_hot"
_ATTEMPTED = f"(quality_flags & {NOT_ATTEMPTED_BIT}) = 0"
_MEASURED = f"state <> {code_of(IcmpState.UNKNOWN)}"
_CARRIED = (f"availability_state IN ({code_of(SnmpState.RESPONDING)}, "
            f"{code_of(SnmpState.PARTIAL)}) AND {_ATTEMPTED}")  # fmt: skip


class SqliteChangeQuery(SqliteReachQuery):
    """``ChangeQuery`` over one ``SqliteTelemetryStore``."""

    def link_marks(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId],
        devices: Sequence[DeviceId], window: TimeWindow,
    ) -> LinkMarks:  # fmt: skip
        """Return the newest marks of a page of ports; see the port.

        Args:
            collector_id: The collector.
            interfaces: The ports.
            devices: Their devices.
            window: Where to look.

        Returns:
            LinkMarks: The marks.

        Raises:
            ValidationError: For too many subjects.
        """
        check_subjects(interfaces)
        check_subjects(devices)
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            if col is None:
                return LinkMarks({}, {}, {})
            bounds = self._bounds(conn, window)
            ports = keys_of(conn, self._store.keys, "obs_iface", interfaces)
            hosts = keys_of(conn, self._store.keys, "obs_snmp", devices)
            status = _newest_status(conn, ports, col, bounds)
            answered = newest_values(conn, "obs_snmp", hosts, [col], bounds, _CARRIED)
            every = newest_values(conn, "obs_poll", hosts, [col], bounds, "1 = 1",
                                  "effective_interval_s")  # fmt: skip
        return LinkMarks({ports[k]: mark for k, mark in status.items()},
                         {hosts[k]: at for k, at in answered.items()},
                         {hosts[k]: seconds for k, seconds in every.items()})  # fmt: skip

    def last_traffic(
        self, collectors: Sequence[CollectorId], interfaces: Sequence[InterfaceId],
        window: TimeWindow,
    ) -> dict[InterfaceId, int]:  # fmt: skip
        """Return when each port last carried traffic; see the port.

        Args:
            collectors: The collectors.
            interfaces: The ports.
            window: How far back to look.

        Returns:
            dict[InterfaceId, int]: Epoch microseconds.

        Raises:
            ValidationError: For too many subjects.
        """
        check_subjects(interfaces)
        with self._store.reading() as conn:
            bounds = self._bounds(conn, window)
            ports = keys_of(conn, self._store.keys, "obs_iface", interfaces)
            every = (find_key(conn, self._store.keys, "collector", c) for c in collectors)
            cols = [key for key in dict.fromkeys(every) if key is not None]
            if not ports or not cols:
                return {}
            found = last_traffic(conn, ports.keys(), cols, bounds)
        return {ports[key]: at for key, at in found.items()}

    def status_log(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId], window: TimeWindow
    ) -> dict[InterfaceId, StatusLog]:
        """Return the status records of many ports; see the port.

        Args:
            collector_id: The collector.
            interfaces: The ports.
            window: The window.

        Returns:
            dict[InterfaceId, StatusLog]: Ports with a record in the window or before it.

        Raises:
            ValidationError: For too many subjects.
        """
        check_subjects(interfaces)
        found: dict[int, list[StatusMark]] = {}
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            if col is None:
                return {}
            start, end = self._bounds(conn, window)
            ports = keys_of(conn, self._store.keys, "obs_ifstat", interfaces)
            query = (f"series_key, ts_us, admin_status, oper_status, baseline, {PLANNED}", "1 = 1",
                     "ORDER BY series_key, ts_us, observation_uuid")  # fmt: skip
            for key, *mark in rows_of(conn, "obs_ifstat", ports, col, (start, end), query):
                found.setdefault(key, []).append(_status(mark))
            kept = native_start(conn, 0)
            before = _newest_status(conn, ports, col, (kept, max(kept, start)))
        return {ports[k]: StatusLog(before.get(k), tuple(found.get(k, ())))
                for k in before.keys() | found.keys()}  # fmt: skip

    def poll_losses(
        self, device_id: DeviceId, collector_id: CollectorId, window: TimeWindow
    ) -> PollLosses:
        """Count the ping polls of a window; see the port.

        Args:
            device_id: The device.
            collector_id: The collector.
            window: The window.

        Returns:
            PollLosses: The counts.

        Raises:
            StorageError: If the store is unavailable.
        """
        total = [0, 0, 0]
        with self._store.reading() as conn:
            col = find_key(conn, self._store.keys, "collector", collector_id)
            hosts = keys_of(conn, self._store.keys, "obs_icmp", [device_id])
            if col is None or not hosts:
                return PollLosses(0, 0, 0)
            query = ("COUNT(*), TOTAL(lost_count > 0), TOTAL(received_count = 0)",
                     f"{_MEASURED} AND {_ATTEMPTED}", "")  # fmt: skip
            for row in rows_of(conn, "obs_icmp", hosts, col, self._bounds(conn, window), query):
                total = [have + int(more) for have, more in zip(total, row, strict=True)]
        return PollLosses(*total)


def _status(values: Sequence[Any]) -> StatusMark:
    """Return a status record's mark.

    Args:
        values: Time, admin status, oper status, and whether it is a baseline and planned.

    Returns:
        StatusMark: The mark.

    Raises:
        None
    """
    at, admin, oper, baseline, planned = values
    return StatusMark(at, admin, oper, bool(baseline), bool(planned))


def _newest_status(
    conn: sqlite3.Connection, keys: Collection[int], collector: int, bounds: tuple[int, int]
) -> dict[int, StatusMark]:
    """Return the newest status record of each interface, one seek each.

    Args:
        conn: Connection inside the read transaction.
        keys: The interfaces' series keys.
        collector: The collector key.
        bounds: ``(start_us, end_us)``.

    Returns:
        dict[int, StatusMark]: Series key to mark; of two at one time, the larger UUID's.

    Raises:
        sqlite3.Error: If a query fails.
    """
    found: dict[int, StatusMark] = {}
    for chunk in itertools.batched(sorted(keys), CHUNK, strict=False):
        sql = (
            f"SELECT s.series_key, s.ts_us, s.admin_status, s.oper_status, s.baseline, {PLANNED}"
            f" FROM {_STATUS} AS s WHERE s.series_key IN ({marks(chunk)})"
            " AND s.collector_key = ? AND s.ts_us ="
            f" (SELECT MAX(n.ts_us) FROM {_STATUS} AS n WHERE n.series_key = s.series_key"
            " AND n.collector_key = s.collector_key AND n.ts_us >= ? AND n.ts_us < ?)"
            " ORDER BY s.observation_uuid"
        )
        for key, *mark in conn.execute(sql, (*chunk, collector, *bounds)):
            found[key] = _status(mark)
    return found
