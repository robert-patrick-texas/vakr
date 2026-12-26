"""The current states of the ports of many devices, from one read (E.59 #7, E.61 #25).

A list of interfaces in the order of what needs attention looks at the newest sample of every
port that a person watches. One look for each device went over the staged samples of all the
others, and one for each port did so again, so the time grew with the square of the network.
Here staging is read once for all of them (``many.newest_rows``), and so are the polls
that the samples came from, which give the poll interval. An order by traffic or by use needs
the two rates alone: it gets them without the rest of the sample (``port_rates``, E.66).

Dependencies:
    vakr.adapters.sqlite.telemetry.latest, many, reads: The poll of one sample, reads of many
    series, and the row decoder.
    vakr.adapters.sqlite.telemetry.port_rates: The rates of a sample, and if it is sound.
    vakr.domain.projections: The state.

Safety:
    Read-only, inside the caller's read transaction; every value is a bound parameter.

Example:
    >>> SqlitePortStates.__name__
    'SqlitePortStates'
"""

# SQL text interpolates placeholders and the fixed staging table only.
# ruff: noqa: S608

import itertools
import sqlite3
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from datetime import datetime
from typing import Any, cast

from vakr.adapters.sqlite.telemetry.keys import KeyCache, find_key, find_uuid
from vakr.adapters.sqlite.telemetry.latest import EVIDENCE, poll_interval
from vakr.adapters.sqlite.telemetry.layout import hot_table
from vakr.adapters.sqlite.telemetry.many import CHUNK, Columns, marks, newest_rows
from vakr.adapters.sqlite.telemetry.port_rates import rates_list
from vakr.adapters.sqlite.telemetry.reads import decoder, native_start
from vakr.adapters.sqlite.telemetry.store import SqliteTelemetryStore
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.observations import InterfaceObservation
from vakr.domain.projections import build_interface_state
from vakr.domain.state import CurrentInterfaceState
from vakr.domain.timestamps import require_utc
from vakr.ports.telemetry.query import PortRates

type Row = tuple[Any, ...]
_TS, _POLL, _DEVICE = 2, 4, 5
"""Places in a full ``obs_iface`` row: its time, its poll, and its device."""


class SqlitePortStates:
    """The part of ``CurrentStateQuery`` that reads the ports of many devices."""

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

    def interface_states_of(
        self, ports: Mapping[DeviceId, Collection[InterfaceId]], collector_id: CollectorId, *,
        now: datetime, most: int,
    ) -> dict[InterfaceId, CurrentInterfaceState]:  # fmt: skip
        """Return the states of some interfaces of many devices; see the port.

        Args:
            ports: The interfaces, by device.
            collector_id: The collector.
            now: Reference time (UTC).
            most: Most interfaces of one device that count.

        Returns:
            dict[InterfaceId, CurrentInterfaceState]: By interface.

        Raises:
            ValidationError: If ``now`` is not UTC.
            StorageError: If the store cannot be read, or a stored row is damaged.
        """
        require_utc(now, "now")
        keys = self._store.keys
        with self._store.reading() as conn:
            c = find_key(conn, keys, "collector", collector_id)
            if c is None or not ports:
                return {}
            rows = _rows(conn, keys, ports, c, most)
            every, decode = _intervals(conn, c, rows.values()), decoder(conn, keys, "obs_iface")
            return {i: build_interface_state(
                cast(InterfaceObservation, decode(row)), now=now,
                effective_interval_s=every.get((row[_DEVICE], row[_POLL])),
            ) for i, row in rows.items()}  # fmt: skip

    def interface_rates_of(
        self, ports: Mapping[DeviceId, Collection[InterfaceId]], collector_id: CollectorId, *,
        most: int,
    ) -> dict[InterfaceId, PortRates]:  # fmt: skip
        """Return the rates of the newest samples of some interfaces; see the port.

        Args:
            ports: The interfaces, by device.
            collector_id: The collector.
            most: Most interfaces of one device that count.

        Returns:
            dict[InterfaceId, PortRates]: By interface.

        Raises:
            StorageError: If the store cannot be read, or a stored row is damaged.
        """
        keys = self._store.keys
        with self._store.reading() as conn:
            c = find_key(conn, keys, "collector", collector_id)
            if c is None or not ports:
                return {}
            rows = _rows(conn, keys, ports, c, most, rates_list)
            doubtful = [key for key, _, _, sound in rows.values() if not sound]
            decode = decoder(conn, keys, "obs_iface")
            for row in newest_rows(conn, "obs_iface", doubtful, c, EVIDENCE).values():
                decode(row)  # says what is wrong with it
            return {i: (inbound, outbound) for i, (_, inbound, outbound, _) in rows.items()}


def _rows(
    conn: sqlite3.Connection, keys: KeyCache, ports: Mapping[DeviceId, Collection[InterfaceId]],
    collector: int, most: int, columns: Columns | None = None,
) -> dict[InterfaceId, Row]:  # fmt: skip
    """Return the newest sample of each interface that has one.

    Args:
        conn: Connection inside the read transaction.
        keys: The key cache.
        ports: The interfaces, by device.
        collector: The collector key.
        most: Most interfaces of one device that count: the first ones by ID with a sample.
        columns: What to select of a table; ``None`` for the full row.

    Returns:
        dict[InterfaceId, Row]: Full ``obs_iface`` rows, or the columns asked for.

    Raises:
        sqlite3.Error: If a query fails.
    """
    hosts = {k: d for d in ports if (k := find_key(conn, keys, "device", d)) is not None}
    stored = _ports(conn, hosts)
    asked = {k: i for host, d in hosts.items() for i in ports[d]
             if (k := find_key(conn, keys, "interface", i)) is not None
             and stored.get(k) == host}  # fmt: skip
    large = {host for host, n in Counter(stored.values()).items() if n > most}
    others = {k for k, host in stored.items() if host in large} if large else set()
    rows = newest_rows(conn, "obs_iface", asked.keys() | others, collector, EVIDENCE, columns)
    for host in large:  # which ones count is known only with all of them
        mine = [k for k in rows if stored[k] == host]
        mine.sort(key=lambda k: str(find_uuid(conn, keys, "interface", k)))
        for k in mine[max(most, 0) :]:
            del rows[k]
    return {asked[k]: row for k, row in rows.items() if k in asked}


def _ports(conn: sqlite3.Connection, hosts: Iterable[int]) -> dict[int, int]:
    """Return the ports of some devices.

    Args:
        conn: Connection inside the read transaction.
        hosts: The device keys.

    Returns:
        dict[int, int]: Interface key to device key.

    Raises:
        sqlite3.Error: If the dictionary cannot be read.
    """
    found: dict[int, int] = {}
    for chunk in itertools.batched(sorted(hosts), CHUNK, strict=False):
        found.update(conn.execute("SELECT interface_key, device_key FROM dict_interface "
                                  f"WHERE device_key IN ({marks(chunk)})", chunk))  # fmt: skip
    return found


def _intervals(
    conn: sqlite3.Connection, collector: int, rows: Iterable[Row]
) -> dict[tuple[int, bytes], int | None]:
    """Return the effective interval of the poll that each sample came from.

    A staged sample's poll is staged with it, so staging is read once for all of them. The poll
    of an older sample is looked for by itself, once for all the ports that it read.

    Args:
        conn: Connection inside the read transaction.
        collector: The collector key.
        rows: Full ``obs_iface`` rows.

    Returns:
        dict[tuple[int, bytes], int | None]: Seconds by device key and poll UUID; ``None`` for
        a poll that is not stored.

    Raises:
        sqlite3.Error: If a query fails.
    """
    asked = {(row[_DEVICE], row[_POLL]): row[_TS] for row in rows}
    if not asked:
        return {}
    staged = conn.execute("SELECT series_key, poll_uuid, effective_interval_s "
                          f"FROM {hot_table('obs_poll')} WHERE collector_key = ? AND ts_us >= ?",
                          (collector, native_start(conn, 0)))  # fmt: skip
    found: dict[tuple[int, bytes], int | None] = {
        (device, poll): seconds for device, poll, seconds in staged if (device, poll) in asked
    }
    for (device, poll), at in asked.items():
        if (device, poll) not in found:
            found[device, poll] = poll_interval(conn, device, collector, poll, at)
    return found
