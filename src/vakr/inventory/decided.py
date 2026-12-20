"""Which changes of a record its owner leaves to others, in the words of an edit (META-020, E.43).

``inventory.toml`` decides every field of a record that it manages, apart
from vakr's own state of a device, a running status that a person sets on
any device (ADR-040). A source, such as hirdir, decides a list of fields and
leaves the others to an admin.
On an interface it decides the circuit, whoever manages the interface, while
the circuit has a key there. The stores hold the same rule
(``vakr.domain.decides``); this module names the fields as a person writes
them, so that a refusal says which ones.

Dependencies:
    vakr.domain: Owners, and the fields that a source decides.

Safety:
    Pure.

Example:
    >>> from vakr.domain.source import HIRDIR
    >>> from vakr.inventory.model import FILE_OWNER
    >>> closed("device", HIRDIR, ["name", "credential"])
    ('name',)
    >>> closed("device", FILE_OWNER, ["name", "credential", "admin_state"])
    ('name', 'credential')
"""

from collections.abc import Iterable
from dataclasses import replace

from vakr.domain.circuits import RATE_FIELDS
from vakr.domain.decides import CIRCUIT_FIELDS
from vakr.domain.enums import AdminState, ManagedByKind
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.ownership import ManagedBy

SOURCE_DECIDES = {
    "region": frozenset({"name", "code", "parent", "retired"}),
    "site": frozenset({"name", "code", "region", "time_zone", "retired"}),
    "device": frozenset({"name", "address", "site", "retired"}),
}
"""The fields of an edit that a source decides, by kind of record (E.43)."""

RUNNING = frozenset({"admin_state"})
"""The fields of a device's edit that stay open whoever manages it: vakr's own state (ADR-040)."""

CIRCUIT_EDITS = {
    "wan_circuit": "is_wan_circuit", "not_wan_circuit": "not_wan_circuit", "carrier": "carrier",
    "carrier_circuit_id": "carrier_circuit_id", "enterprise_circuit_id": "enterprise_circuit_id",
    "circuit_type": "circuit_type", **RATE_FIELDS,
}  # fmt: skip
"""Each field of a circuit as a person types it, and the stored field that holds it."""


def closed(entity: str, owner: ManagedBy, changed: Iterable[str]) -> tuple[str, ...]:
    """Return the changed fields that only the owner may change.

    Args:
        entity: ``region``, ``site``, ``device`` or ``interface``.
        owner: The record's owner.
        changed: The fields an edit or an import would change.

    Returns:
        tuple[str, ...]: Those it may not change; empty when every change is allowed.

    Raises:
        None
    """
    if owner.kind is ManagedByKind.API:
        return ()
    if owner.is_source:
        return tuple(f for f in changed if f in SOURCE_DECIDES[entity])
    return tuple(f for f in changed if entity != "device" or f not in RUNNING)


def changed_labels(
    owner: ManagedBy, pairs: Iterable[tuple[str, object, object]]
) -> tuple[str, ...]:
    """Name the fields of a device that a change touches, as ``closed`` judges them.

    The owner decides when its device ends, and not vakr's other states (E.43, ADR-040). So
    a change of ``admin_state`` to or from ``retired`` is a change of ``retired`` there.

    Args:
        owner: The device's owner.
        pairs: ``(field, stored, wanted)``, such as ``vakr.inventory.plan.device_pairs``.

    Returns:
        tuple[str, ...]: The fields that differ.

    Raises:
        None
    """
    return tuple("retired" if owner.kind is not ManagedByKind.API and name == "admin_state"
                 and AdminState.RETIRED in (old, new) else name
                 for name, old, new in pairs if old != new)  # fmt: skip


def open_to_an_admin(entity: str, owner: ManagedBy) -> tuple[bool, list[str]]:
    """Tell a form whether an admin can change a record, and which fields stay closed.

    Args:
        entity: ``region``, ``site`` or ``device``.
        owner: The record's owner.

    Returns:
        tuple[bool, list[str]]: ``False`` when a file decides every field; and the fields
        that a source decides.

    Raises:
        None
    """
    closes = SOURCE_DECIDES[entity] if owner.is_source else ()
    return owner.kind is ManagedByKind.API or owner.is_source, sorted(closes)


def closed_circuit(have: InterfaceAnnotation, changed: Iterable[str] = CIRCUIT_EDITS
                   ) -> tuple[str, ...]:  # fmt: skip
    """Return the changed fields of an interface that hirdir decides through its circuit.

    Args:
        have: The stored annotation.
        changed: The fields an edit would change; every field of a circuit when left out.

    Returns:
        tuple[str, ...]: Those of the circuit; empty while hirdir has no circuit there.

    Raises:
        None
    """
    return tuple(f for f in changed if f in CIRCUIT_EDITS) if have.circuit_hid else ()


def keep_circuit(want: InterfaceAnnotation, have: InterfaceAnnotation) -> InterfaceAnnotation:
    """Lay the circuit that hirdir decides over an annotation that a file or an edit asks for.

    Args:
        want: The annotation asked for.
        have: The stored annotation.

    Returns:
        InterfaceAnnotation: ``want`` with hirdir's circuit, or ``want`` itself.

    Raises:
        None
    """
    if have.circuit_hid is None:
        return want
    return replace(want, **{f: getattr(have, f) for f in CIRCUIT_FIELDS})
