"""Table spec for interfaces, with the interface list filter (DB-001, META-002, META-007..013).

One row per logical interface; its UUID, not ``ifIndex``, is the identity
(invariant 6). ``inactive_since`` (schema 7) holds the start of the stale
clock, so no other column's change can restart it (LIFE-003).
``interest_mark``, the ``keyword_`` columns (schema 12; ``keyword_interest`` takes
``ignored`` since schema 20, E.48) and ``rule_interest`` (schema 23, E.52) decide
the tier, and ``interest`` is the tier that counts, worked out at each
write, so the filter reads one column (E.42). Both tag
sets live in ``interface_tag``, told apart by ``kind``, because a
description change may replace description-derived tags but must never
remove an operator's (META-013). The filter hides retired interfaces
unless asked (LIFE-002), and a tag filter matches either kind, as the
reference adapter does.

Dependencies:
    vakr.adapters.sqlite.encoding, metadata.paging, metadata.specs.
    vakr.domain: Interface records and enums.
    vakr.ports.metadata.filters: The filter.

Safety:
    The filter becomes fixed SQL fragments with bound values only.

Example:
    >>> interface_where(None).params
    ('retired',)
"""

import json
import sqlite3
from collections.abc import Iterable
from datetime import datetime
from uuid import UUID

from vakr.adapters.sqlite.encoding import (
    blob_to_uuid,
    decode_time,
    encode_time,
    optional_blob,
    optional_uuid,
)
from vakr.adapters.sqlite.metadata.paging import Clause, KeyOrder, Part, every
from vakr.adapters.sqlite.metadata.specs import (
    OWNER_COLUMNS,
    Link,
    Links,
    Ref,
    Spec,
    owner_of,
    owner_values,
    site_id_of,
    tag_ids,
)
from vakr.domain.enums import InterestClass, InterfaceLifecycle
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.interest import FromDescription, interest_found
from vakr.domain.interfaces import INTERFACE_FIXED_FIELDS, Interface, InterfaceAnnotation
from vakr.domain.json_values import canonical_json
from vakr.ports.metadata.filters import InterfaceFilter

_INTERFACE_COLUMNS = (
    "id", "device_id", "if_index", "if_name", "if_descr", "if_alias", "if_type", "mac",
    "if_speed", "if_high_speed", "addresses", "lifecycle", "inactive_since", "comment",
    "interest", "interest_mark", "keyword_interest", "keyword_sticky", "keyword_wan_circuit",
    "sticky", "is_wan_circuit", "not_wan_circuit", "carrier", "carrier_circuit_id",
    "enterprise_circuit_id", "circuit_type", "port_bps", "down_bps", "up_bps",
    "capacity_override_bps", "site_override", "public_dashboard", "display_rank", *OWNER_COLUMNS,
    "created_at", "updated_at", "version", "circuit_hid", "carrier_hid", "rule_interest",
)  # fmt: skip


def _encode_interface(i: Interface) -> tuple[object, ...]:
    """Encode an interface and its annotation as a row.

    Args:
        i: The interface.

    Returns:
        tuple[object, ...]: Values in ``_INTERFACE_COLUMNS`` order.

    Raises:
        None
    """
    a, said = i.annotation, i.from_description
    return (
        i.id.bytes, i.device_id.bytes, i.if_index, i.if_name, i.if_descr, i.if_alias, i.if_type,
        i.mac, i.if_speed, i.if_high_speed, canonical_json(list(i.addresses)).decode(),
        i.lifecycle.value, _optional_time(i.inactive_since), i.comment, i.interest.value,
        a.interest, said.interest, said.sticky, said.is_wan_circuit,
        a.sticky, a.is_wan_circuit, a.not_wan_circuit, a.carrier, a.carrier_circuit_id,
        a.enterprise_circuit_id, a.circuit_type, a.port_bps, a.down_bps, a.up_bps,
        a.capacity_override_bps, optional_blob(a.site_override), a.public_dashboard,
        a.display_rank, *owner_values(i.managed_by),
        encode_time(i.created_at), encode_time(i.updated_at), i.version,
        optional_blob(a.circuit_hid), optional_blob(a.carrier_hid), i.rule_interest,
    )  # fmt: skip


def _decode_interface(r: sqlite3.Row, links: Links) -> Interface:
    """Decode an interface row.

    Args:
        r: The row.
        links: Its ``tags`` and ``description_tags``.

    Returns:
        Interface: The interface.

    Raises:
        ValueError: If a stored value breaks a domain rule.
        StorageError: If an ID or timestamp column is not valid.
    """
    annotation = InterfaceAnnotation(
        interest=_optional_interest(r["interest_mark"]), sticky=bool(r["sticky"]),
        is_wan_circuit=bool(r["is_wan_circuit"]), not_wan_circuit=bool(r["not_wan_circuit"]),
        carrier=r["carrier"],
        carrier_circuit_id=r["carrier_circuit_id"],
        enterprise_circuit_id=r["enterprise_circuit_id"],
        circuit_type=r["circuit_type"],
        port_bps=r["port_bps"], down_bps=r["down_bps"], up_bps=r["up_bps"],
        capacity_override_bps=r["capacity_override_bps"],
        site_override=site_id_of(r["site_override"]),
        public_dashboard=bool(r["public_dashboard"]), display_rank=r["display_rank"],
        circuit_hid=optional_uuid(r["circuit_hid"]), carrier_hid=optional_uuid(r["carrier_hid"]),
    )  # fmt: skip
    return Interface(
        id=InterfaceId(blob_to_uuid(r["id"])), device_id=DeviceId(blob_to_uuid(r["device_id"])),
        if_index=r["if_index"], if_name=r["if_name"], if_descr=r["if_descr"],
        if_alias=r["if_alias"], lifecycle=InterfaceLifecycle(r["lifecycle"]),
        managed_by=owner_of(r), created_at=decode_time(r["created_at"]),
        updated_at=decode_time(r["updated_at"]), if_type=r["if_type"], mac=r["mac"],
        if_speed=r["if_speed"], if_high_speed=r["if_high_speed"],
        addresses=tuple(_strings(r["addresses"])), comment=r["comment"],
        tags=tag_ids(links["tags"]), description_tags=tag_ids(links["description_tags"]),
        annotation=annotation, version=r["version"],
        from_description=FromDescription(
            _optional_interest(r["keyword_interest"]), bool(r["keyword_sticky"]),
            bool(r["keyword_wan_circuit"])),
        rule_interest=_optional_interest(r["rule_interest"]),
        inactive_since=None if r["inactive_since"] is None else decode_time(r["inactive_since"]),
    )  # fmt: skip


def _optional_interest(value: str | None) -> InterestClass | None:
    """Decode an optional tier; SQL ``NULL`` stays ``None``.

    Args:
        value: The stored text, or ``None``.

    Returns:
        InterestClass | None: The tier, or ``None``.

    Raises:
        ValueError: If the text is no tier.
    """
    return None if value is None else InterestClass(value)


def _optional_time(value: datetime | None) -> int | None:
    """Encode an optional timestamp; ``None`` stays SQL ``NULL``.

    Args:
        value: The time, or ``None``.

    Returns:
        int | None: Microseconds since the epoch, or ``None``.

    Raises:
        None
    """
    return None if value is None else encode_time(value)


def _strings(text: str) -> list[str]:
    """Decode a JSON array of strings.

    Args:
        text: Stored JSON.

    Returns:
        list[str]: The strings.

    Raises:
        ValueError: If it is not a JSON array of strings.
    """
    value = json.loads(text)
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("expected a JSON array of strings")
    return value


def _interface_refs(i: Interface) -> Iterable[Ref]:
    """Return an interface's device, site-override, and tag references.

    Args:
        i: The interface.

    Returns:
        Iterable[Ref]: The references.

    Raises:
        None
    """
    override = i.annotation.site_override
    site: list[Ref] = [] if override is None else [("site", override)]
    tags: frozenset[UUID] = i.tags | i.description_tags
    return [("device", i.device_id), *site, *(("tag", t) for t in tags)]


def interface_where(where: InterfaceFilter | None) -> Clause:
    """Translate an ``InterfaceFilter``; retired interfaces are hidden by default.

    Args:
        where: The filter, or ``None``.

    Returns:
        Clause: The ``WHERE`` fragment.

    Raises:
        None
    """
    w = where or InterfaceFilter()
    parts: list[Clause] = []
    if w.lifecycle is not None:
        parts.append(Clause("lifecycle = ?", (w.lifecycle.value,)))
    elif not w.include_retired:
        parts.append(Clause("lifecycle <> ?", (InterfaceLifecycle.RETIRED.value,)))
    if w.device_id is not None:
        parts.append(Clause("device_id = ?", (w.device_id.bytes,)))
    if w.interest is not None:
        # `interest` holds the tier that counts; Primary finds High priority too (E.42 #5).
        found = [c.value for c in InterestClass if interest_found(w.interest, c)]
        parts.append(Clause(f"interest IN ({', '.join('?' * len(found))})", tuple(found)))
    if w.tag_id is not None:
        member = "id IN (SELECT interface_id FROM interface_tag WHERE tag_id = ?)"
        parts.append(Clause(member, (w.tag_id.bytes,)))
    if w.is_wan_circuit is not None:
        parts.append(Clause("is_wan_circuit = ?", (int(w.is_wan_circuit),)))
    if w.if_indexes is not None:
        marks = ", ".join("?" * len(w.if_indexes))
        parts.append(Clause(f"if_index IN ({marks})", tuple(sorted(w.if_indexes))))
    return every(parts)


INTERFACE = Spec(
    "interface", "interface", _INTERFACE_COLUMNS, _encode_interface, _decode_interface,
    order=KeyOrder(("device_id", "if_name", "id"), (Part.UUID, Part.TEXT, Part.UUID)),
    links=(Link("tags", "interface_tag", "interface_id", "tag_id", kind="operator"),
           Link("description_tags", "interface_tag", "interface_id", "tag_id",
                kind="description")),
    references=_interface_refs, where=interface_where, fixed=INTERFACE_FIXED_FIELDS,
    unique=(),
)  # fmt: skip
