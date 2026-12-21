"""SQLite rows of the interface lifecycle record (LIFE-006, TUI-002, Appendix E.51).

``store`` appends an interface's transitions, each with a UUIDv7 whose bytes
sort by time, and deletes all but its newest ``MAX_TRANSITIONS``, so the
table stays bounded however often a link flaps.
``read`` lists one interface's transitions, oldest first. ``last_changes``
gives each device's newest transition time in one query, for the device
list's order: one index seek per device, so its cost does not grow with the
record.

Dependencies:
    vakr.adapters.sqlite.encoding: UUID and time encoding.
    vakr.domain.lifecycle: The transition record and its bound.

Safety:
    Fixed statements with bound values. Deletes only a trimmed interface's
    oldest transitions.

Example:
    >>> store(tx, interface, update.transitions)  # doctest: +SKIP
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from vakr.adapters.sqlite.encoding import blob_to_uuid, decode_time, encode_time
from vakr.adapters.sqlite.errors import ErrorContext
from vakr.adapters.sqlite.metadata.transaction import SqliteTransaction
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.errors import StorageError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.lifecycle import (
    MAX_TRANSITIONS,
    LifecycleReason,
    LifecycleSource,
    LifecycleTransition,
)

_INSERT = (
    "INSERT INTO interface_transition (id, interface_id, device_id, prior, new, reason,"
    " effective_at, source, actor) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_TRIM = (
    "DELETE FROM interface_transition WHERE interface_id = ? AND id <= (SELECT id FROM"
    " interface_transition WHERE interface_id = ? ORDER BY id DESC LIMIT 1 OFFSET ?)"
)
_READ = (
    "SELECT prior, new, reason, effective_at, source, actor FROM interface_transition"
    " WHERE interface_id = ? ORDER BY id LIMIT ?"
)
_LAST = (
    "SELECT device_id, at FROM (SELECT d.id AS device_id, (SELECT MAX(t.effective_at)"
    " FROM interface_transition AS t WHERE t.device_id = d.id) AS at FROM device AS d)"
    " WHERE at IS NOT NULL LIMIT ?"
)
"""A seek per device on ``interface_transition_by_device``, not a scan of every row."""


def store(
    tx: SqliteTransaction, interface: Interface, transitions: Sequence[LifecycleTransition]
) -> None:
    """Append transitions, oldest first, and keep the newest ``MAX_TRANSITIONS``.

    Args:
        tx: The write transaction (``begin_write`` already called).
        interface: The interface they belong to.
        transitions: What to append; nothing is written when empty.

    Returns:
        None

    Raises:
        StorageError: If SQLite fails.
    """
    if not transitions:
        return
    context = ErrorContext("interface_transition", interface.id)
    for t in transitions:
        values = (uuid.uuid7().bytes, interface.id.bytes, interface.device_id.bytes, t.prior.value,
                  t.new.value, t.reason.value, encode_time(t.effective_at), t.source.value,
                  t.actor)  # fmt: skip
        tx.execute(_INSERT, values, context)
    tx.execute(_TRIM, (interface.id.bytes, interface.id.bytes, MAX_TRANSITIONS), context)


def read(tx: SqliteTransaction, interface_id: InterfaceId) -> tuple[LifecycleTransition, ...]:
    """List one interface's transitions, oldest first.

    Args:
        tx: An open transaction.
        interface_id: The interface.

    Returns:
        tuple[LifecycleTransition, ...]: At most ``MAX_TRANSITIONS``.

    Raises:
        StorageError: If SQLite fails or a stored row is no longer valid.
    """
    rows = tx.query(_READ, (interface_id.bytes, MAX_TRANSITIONS))
    try:
        return tuple(
            LifecycleTransition(
                InterfaceLifecycle(r["prior"]),
                InterfaceLifecycle(r["new"]),
                LifecycleReason(r["reason"]),
                decode_time(r["effective_at"]),
                LifecycleSource(r["source"]),
                r["actor"],
            )
            for r in rows
        )
    except ValueError:
        raise StorageError("a stored lifecycle transition is not valid", retryable=False) from None


def last_changes(tx: SqliteTransaction, limit: int) -> dict[DeviceId, datetime]:
    """Return each device's newest transition time, in one query.

    Args:
        tx: An open transaction.
        limit: Most devices to return.

    Returns:
        dict[DeviceId, datetime]: Devices with at least one transition.

    Raises:
        StorageError: If SQLite fails.
    """
    rows = tx.query(_LAST, (limit,))
    return {DeviceId(blob_to_uuid(r["device_id"])): decode_time(r["at"]) for r in rows}
