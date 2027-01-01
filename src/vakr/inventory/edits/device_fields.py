"""A device edit as a ``[[devices]]`` table: its keys, its parser, and a stored device as a table.

Dependencies:
    vakr.inventory.edits.fields: The parser of one edit table.

Safety:
    Pure.

Example:
    >>> parse_device({"name": "edge9", "address": "192.0.2.9", "interval": "2m"}).interval_s
    120
"""

from collections.abc import Mapping
from typing import Any

from vakr.inventory.edits.fields import parse_one
from vakr.inventory.model import DeviceEntry
from vakr.inventory.snapshot import StoredDevice

DEVICE_KEYS = ("name", "address", "site", "credential", "tags", "groups", "comment",
               "admin_state", "interval", "discovery_interval", "reachability",
               "address_family")  # fmt: skip
"""Device fields an edit may set: the ``[[devices]]`` keys but ``uuid``, and but the two lists of
collectors, which have a change of their own (``DeviceBulkEditor.set_collector``)."""


def parse_device(table: Mapping[str, Any], source: str = "device") -> DeviceEntry:
    """Parse a device table with the ``[[devices]]`` rules.

    Args:
        table: The fields; ``None`` values are left out.
        source: Names the edit in messages.

    Returns:
        DeviceEntry: The checked entry.

    Raises:
        InventoryError: Listing every problem by field.
    """
    return parse_one("devices", table, source).devices[0]


def _duration(seconds: int | None) -> str | None:
    """Write stored seconds the way the file writes a duration.

    Args:
        seconds: Whole seconds, or ``None``.

    Returns:
        str | None: Such as ``120s``.

    Raises:
        None
    """
    return None if seconds is None else f"{seconds}s"


def device_table(stored: StoredDevice) -> dict[str, Any]:
    """Write a stored device as the table that would declare it.

    Args:
        stored: The device with its site, tag, and group names.

    Returns:
        dict[str, Any]: ``[[devices]]`` keys; unset fields are ``None``.

    Raises:
        None
    """
    d = stored.device
    return {
        "name": d.name, "address": d.poll_address, "site": stored.site,
        "credential": d.credential_ref, "tags": list(stored.tags), "groups": list(stored.groups),
        "comment": d.comment, "admin_state": d.own_admin_state.value,
        "interval": _duration(d.poll_interval_s),
        "discovery_interval": _duration(d.discovery_interval_s),
        "reachability": d.reachability.value if d.reachability else None,
        "address_family": d.address_family.value if d.address_family else None,
        "collectors_off": list(stored.collectors_off),
        "collectors_ping_only": list(stored.collectors_ping_only),
    }  # fmt: skip
