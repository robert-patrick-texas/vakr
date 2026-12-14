"""Small bundles for the tests of the inventory source, each record made from a number (E.43).

Where the example bundle of ``source_bundles`` shows one of everything, these
hold only what one rule needs. Record 7 of a bundle has the key ``H(7)``.

Dependencies:
    None.

Example:
    >>> one = device(1, "r1", "192.0.2.1")
    >>> doc(devices=[one])["devices"][0]["name"], one["id"][-4:]
    ('r1', '0001')
"""

from collections.abc import Iterable
from typing import Any

type Row = dict[str, Any]
type Side = tuple[int, str | None]


def H(number: int) -> str:  # noqa: N802  # reads as a constant in a bundle
    """Return a record's key in hirdir.

    Args:
        number: The record.

    Returns:
        str: A UUIDv7.

    Raises:
        None
    """
    return f"0193a8e2-6c1f-7a10-8b2c-{number:012x}"


def doc(**kinds: Iterable[Row]) -> Row:
    """Make a full bundle for vakr.

    Args:
        **kinds: ``regions``, ``sites``, ``devices``, ``circuits`` and ``tombstones``.

    Returns:
        Row: The bundle.

    Raises:
        None
    """
    empty: Row = {k: [] for k in ("regions", "sites", "operators", "devices", "circuits",
                                  "tombstones")}  # fmt: skip
    return {
        "contract": "netops/exchange/1", "contract_version": "1.0.0",
        "producer": {"system": "hirdir", "version": "0.9.23"},
        "generated_at": "2026-12-13T12:00:00Z", "mode": "full", "audience": "vakr",
        **empty, **{kind: list(rows) for kind, rows in kinds.items()},
    }  # fmt: skip


def record(number: int, **fields: object) -> Row:
    """Make what every record has.

    Args:
        number: The record.
        **fields: Its other fields.

    Returns:
        Row: The record.

    Raises:
        None
    """
    return {"id": H(number), "hid": H(number), "record_status": "active",
            "updated_at": "2026-12-13T09:00:00Z", **fields}  # fmt: skip


def region(number: int, name: str, parent: int | None = None, **fields: object) -> Row:
    """Make a region.

    Args:
        number: The record.
        name: Its name.
        parent: The region that it is in.
        **fields: Values to add or replace.

    Returns:
        Row: The region.

    Raises:
        None
    """
    inside = H(parent) if parent else None
    return record(number, **{"name": name, "code": None, "parent_id": inside, **fields})


def site(number: int, name: str, code: str, inside: int | None = None, **fields: object) -> Row:
    """Make a site.

    Args:
        number: The record.
        name: Its name.
        code: Its code.
        inside: The region that it is in.
        **fields: Values to add or replace.

    Returns:
        Row: The site.

    Raises:
        None
    """
    place = H(inside) if inside else None
    return record(number, **{"name": name, "code": code, "region_id": place, **fields})


def device(number: int, name: str, address: str | None = None, at: int | None = None,
           status: str | None = "registered", replaces: Iterable[int] = (),
           **fields: object) -> Row:  # fmt: skip
    """Make a device.

    Args:
        number: The record.
        name: Its name.
        address: Its primary address.
        at: The site that it is at.
        status: The status of its registration with vakr; ``None`` for no registration.
        replaces: The devices before it, the newest first.
        **fields: Values to add or replace.

    Returns:
        Row: The device.

    Raises:
        None
    """
    return record(number, **{
        "name": name, "site_id": H(at) if at else None, "form": "single",
        "management_addresses": [{"address": address, "primary": True}] if address else [],
        "registrations": [{"system": "vakr", "status": status, "id": None}] if status else [],
        "replaces": [H(old) for old in replaces], **fields,
    })  # fmt: skip


def circuit(number: int, a: Side, z: Side | None = None, **fields: object) -> Row:
    """Make a circuit of 1000 Mb/s, with 200 down and 100 up.

    Args:
        number: The record.
        a: The device and the interface of its A side.
        z: Those of its Z side.
        **fields: Values to add or replace.

    Returns:
        Row: The circuit.

    Raises:
        None
    """
    sides = {name: {"device_id": H(side[0]), "interface": side[1]}
             for name, side in (("a", a), ("z", z)) if side}  # fmt: skip
    return record(number, **{
        "name": f"c{number}", "enterprise_circuit_id": f"E{number}", "circuit_type": "dia",
        "carrier": "Example Carrier", "carrier_hid": None, "carrier_circuit_id": None,
        "port_mbps": 1000, "down_mbps": 200, "up_mbps": 100, **sides, **fields,
    })  # fmt: skip


def tomb(entity: str, number: int, reason: str = "retired", by: int | None = None) -> Row:
    """Make a tombstone.

    Args:
        entity: The kind of record.
        number: The record that ended.
        reason: Why.
        by: What took its place.

    Returns:
        Row: The tombstone.

    Raises:
        None
    """
    return {"entity": entity, "id": H(number), "hid": H(number), "reason": reason,
            "retired_at": "2026-12-12T08:00:00Z",
            **({"replaced_by": H(by)} if by else {})}  # fmt: skip
