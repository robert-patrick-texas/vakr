"""Current states of one device, or of every device at once (STATE-001, STATE-004, E.60 #18).

A device's state rests on its newest ping, its newest SNMP answer and its newest
poll record. For one device each is looked for alone (``latest``). For a list of
thousands that look is too slow: staging is ordered by time, so each one goes back
over the results of all the other devices. ``all_states`` reads each kind once.

Dependencies:
    sqlite3: Statements on the caller's read transaction.
    vakr.adapters.sqlite.telemetry.many: The newest rows of many series.
    vakr.domain.projections: The state, built as in every other backend.

Safety:
    Read-only, one collector at a time. A poll that was not made is no evidence of the
    target, but its record counts: it says that the collector is late (invariant 2).

Example:
    >>> [family for family, evidence in STATE_FAMILIES if not evidence]
    ['obs_poll']
"""

import sqlite3
from collections.abc import Mapping
from datetime import datetime
from typing import cast

from vakr.adapters.sqlite.telemetry.keys import KeyCache, find_key, find_uuid
from vakr.adapters.sqlite.telemetry.latest import EVIDENCE
from vakr.adapters.sqlite.telemetry.many import newest_rows
from vakr.adapters.sqlite.telemetry.reads import decoder
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.observations import DevicePoll, IcmpObservation, SnmpDeviceObservation
from vakr.domain.projections import build_device_state
from vakr.domain.state import CurrentDeviceState

STATE_FAMILIES = (("obs_icmp", True), ("obs_snmp", True), ("obs_poll", False))
"""What a device's state rests on, and whether the record of a poll not made is left out."""


def state_of(
    conn: sqlite3.Connection, keys: KeyCache, whose: tuple[DeviceId, CollectorId], now: datetime,
    rows: Mapping[str, tuple[object, ...] | None],
) -> CurrentDeviceState | None:  # fmt: skip
    """Decode a device's newest rows and build its state.

    Args:
        conn: The connection the rows come from.
        keys: The key cache.
        whose: The device and the collector.
        now: Reference time (UTC).
        rows: The newest row of each family, if any.

    Returns:
        CurrentDeviceState | None: The state, or ``None`` without evidence.

    Raises:
        StorageError: If a stored row is damaged.
    """
    found = {family: None if row is None else decoder(conn, keys, family)(row)
             for family, row in rows.items()}  # fmt: skip
    return build_device_state(
        *whose, now=now,
        icmp=cast(IcmpObservation | None, found["obs_icmp"]),
        snmp=cast(SnmpDeviceObservation | None, found["obs_snmp"]),
        poll=cast(DevicePoll | None, found["obs_poll"]),
    )  # fmt: skip


def all_states(
    conn: sqlite3.Connection, keys: KeyCache, collector_id: CollectorId, now: datetime, limit: int
) -> tuple[CurrentDeviceState, ...]:
    """Build the state of every device that has one from one collector, by device ID.

    Args:
        conn: Connection inside the read transaction.
        keys: The key cache.
        collector_id: The collector.
        now: Reference time (UTC).
        limit: Most devices.

    Returns:
        tuple[CurrentDeviceState, ...]: The states.

    Raises:
        StorageError: If a stored row is damaged.
        sqlite3.Error: If a query fails.
    """
    c = find_key(conn, keys, "collector", collector_id)
    if c is None:
        return ()
    series = {int(r[0]) for r in conn.execute("SELECT device_key FROM dict_device")}
    rows = {family: newest_rows(conn, family, series, c, EVIDENCE if evidence else "1 = 1")
            for family, evidence in STATE_FAMILIES}  # fmt: skip
    seen = rows["obs_icmp"].keys() | rows["obs_snmp"].keys()  # a poll record alone is no state
    devices = sorted(((find_uuid(conn, keys, "device", k), k) for k in seen),
                     key=lambda pair: str(pair[0]))  # fmt: skip
    states = (
        state_of(conn, keys, (DeviceId(uuid), collector_id), now,
                 {family: found.get(k) for family, found in rows.items()})
        for uuid, k in devices[: max(limit, 0)]
    )  # fmt: skip
    return tuple(s for s in states if s is not None)
