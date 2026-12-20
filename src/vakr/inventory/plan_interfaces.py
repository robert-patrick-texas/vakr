"""Plan interface annotations: update claimed interfaces, release unclaimed ones (E.19).

Discovered interfaces start API-managed (E.19). An annotation in
``inventory.toml`` governs an interface only after ``vakr interface claim``
transferred its ownership to the file; until then the plan lists it as
waiting, with the command to run. An interface the file governs whose
annotation was removed is released: its annotation returns to the defaults
and it becomes API-managed again, so the UI can annotate it.

An annotation names an interface by ``ifName`` as the device reports it, or in
a form that compares alike, such as ``Gi0/0/1`` (META-024), or by its ``uuid``,
which keeps naming it after a rename (META-010, E.38). Two interfaces with that
name on one device mean an identity review is open, and the annotation waits.

Dependencies:
    vakr.inventory.interface_names, ownership, plan_model, snapshot.

Safety:
    Pure.

Example:
    >>> from vakr.inventory.model import AnnotationEntry
    >>> wanted_annotation(AnnotationEntry("a[0]", "edge1", "Gi0/0/0", sticky=True)).sticky
    True
"""

from dataclasses import fields
from uuid import UUID

from vakr.domain.enums import CircuitType, InterestClass, InterfaceLifecycle
from vakr.domain.interfaces import IGNORE_REFUSED, InterfaceAnnotation
from vakr.inventory.decided import CIRCUIT_EDITS, closed_circuit, keep_circuit
from vakr.inventory.errors import Issue
from vakr.inventory.interface_names import same_interface
from vakr.inventory.model import FILE_OWNER, AnnotationEntry, InventoryFile
from vakr.inventory.ownership import match_device
from vakr.inventory.plan_model import Action, Change, Waiting, diff
from vakr.inventory.snapshot import Snapshot, StoredInterface


def wanted_annotation(entry: AnnotationEntry) -> InterfaceAnnotation:
    """Build the interface annotation an entry asks for.

    Args:
        entry: The annotation entry.

    Returns:
        InterfaceAnnotation: The annotation (META-007, META-011).

    Raises:
        None
    """
    return InterfaceAnnotation(
        interest=entry.interest, sticky=entry.sticky, is_wan_circuit=entry.wan_circuit,
        not_wan_circuit=entry.not_wan_circuit,
        carrier=entry.carrier, carrier_circuit_id=entry.carrier_circuit_id,
        enterprise_circuit_id=entry.enterprise_circuit_id, circuit_type=entry.circuit_type,
        port_bps=entry.port_bps, down_bps=entry.down_bps, up_bps=entry.up_bps,
        capacity_override_bps=entry.capacity_override_bps,
        public_dashboard=entry.public_dashboard, display_rank=entry.display_rank,
    )  # fmt: skip


ENTRY_LABEL = {"wan_circuit": "is_wan_circuit"}
"""Diff label of an annotation entry field whose stored name differs (META-012)."""


def interface_pairs(
    entry: AnnotationEntry | None, stored: StoredInterface
) -> list[tuple[str, object, object]]:
    """Pair each owned interface field's stored value with the annotation's.

    Args:
        entry: The annotation, or ``None`` for the defaults a release restores.
        stored: The stored interface.

    Returns:
        list[tuple[str, object, object]]: ``(field, stored, wanted)``; labels
        are ``InterfaceAnnotation`` field names, then ``tags`` and ``comment``.

    Raises:
        None
    """
    have = stored.interface.annotation
    want = keep_circuit(wanted_annotation(entry) if entry else InterfaceAnnotation(), have)
    pairs = [(f.name, getattr(have, f.name), getattr(want, f.name)) for f in fields(have)]
    tags, comment = (entry.tags, entry.comment) if entry else ((), "")
    return [*pairs, ("tags", stored.tags, tags), ("comment", stored.interface.comment, comment)]


def circuit_conflicts(entry: AnnotationEntry, stored: StoredInterface) -> tuple[str, ...]:
    """List what an entry says of a circuit and hirdir says otherwise (META-020, E.43).

    Args:
        entry: The annotation of a file or an import.
        stored: The interface it names.

    Returns:
        tuple[str, ...]: The keys as a file writes them; empty without hirdir's circuit.

    Raises:
        None
    """
    have, want = stored.interface.annotation, wanted_annotation(entry)
    given = {ENTRY_LABEL.get(f, f) for f in entry.given}
    return tuple(key for key in closed_circuit(have) if (field := CIRCUIT_EDITS[key]) in given
                 and getattr(have, field) != getattr(want, field))  # fmt: skip


def stored_annotation(target: StoredInterface | object) -> InterfaceAnnotation | None:
    """Return the annotation of the interface that an entry resolved to.

    Args:
        target: The interface, or why the entry waits.

    Returns:
        InterfaceAnnotation | None: ``None`` for an entry that waits.

    Raises:
        None
    """
    return target.interface.annotation if isinstance(target, StoredInterface) else None


def type_problem(entry: AnnotationEntry, have: InterfaceAnnotation | None) -> str | None:
    """Refuse a circuit type that a person can't pick, unless it is stored already (E.43 #27).

    hirdir may have given the stored one. An export writes it, so the same line in a file,
    an import or an edit is no change.

    Args:
        entry: The annotation.
        have: What is stored, or ``None`` when the interface is not known.

    Returns:
        str | None: The reason, or ``None`` when the type may stand.

    Raises:
        None
    """
    types = [t.value for t in CircuitType]
    if entry.circuit_type in (None, *types, have.circuit_type if have else None):
        return None
    return f"expected one of: {', '.join(types)}"


def circuit_problems(inv: InventoryFile, snapshot: Snapshot) -> list[Issue]:
    """Refuse what a file can't say of a circuit: an unknown type, or other than hirdir does.

    Args:
        inv: The file.
        snapshot: Stored records.

    Returns:
        list[Issue]: One problem for each such line.

    Raises:
        None
    """
    declared = {d.name for d in inv.devices}  # another check names the others
    found = [(a, resolve(a, inv, snapshot)) for a in inv.annotations if a.device in declared]
    typed = [Issue(f"{a.at}.circuit_type", why) for a, target in found
             if (why := type_problem(a, stored_annotation(target)))]  # fmt: skip
    typed += [Issue(f"{a.at}.interest", f"{a.device} {a.ifname}: {IGNORE_REFUSED}")
              for a, target in found if a.interest is InterestClass.IGNORED
              and (have := stored_annotation(target)) and have.circuit_hid]  # fmt: skip
    why = "take this line out of the file, or change the circuit in hirdir (CONF-008)"
    return typed + [Issue(f"{a.at}.{key}", f"hirdir decides the circuit of {a.device} {a.ifname}: "
                                           f"{why}")
                    for a, target in found if isinstance(target, StoredInterface)
                    for key in circuit_conflicts(a, target)]  # fmt: skip


def interface_diff(entry: AnnotationEntry | None, stored: StoredInterface) -> tuple[str, ...]:
    """List the owned fields in which a claimed interface differs from its annotation.

    Args:
        entry: The annotation, or ``None`` for the defaults a release restores.
        stored: The stored interface.

    Returns:
        tuple[str, ...]: Changed fields.

    Raises:
        None
    """
    return diff(interface_pairs(entry, stored))


def named(entry: AnnotationEntry, device_id: UUID, snapshot: Snapshot) -> list[StoredInterface]:
    """Find the stored interfaces an annotation names: by ``uuid`` when given, else by name.

    Args:
        entry: The annotation.
        device_id: The stored device's UUID.
        snapshot: Stored records.

    Returns:
        list[StoredInterface]: Non-retired matches on that device; an exact
        name wins over one that compares alike. With a ``uuid``, the one
        interface with that UUID, so the annotation follows it across a
        rename and ``ifname`` is a label.

    Raises:
        None
    """
    mine = [i for i in snapshot.interfaces_of(device_id)
            if i.interface.lifecycle is not InterfaceLifecycle.RETIRED]  # fmt: skip
    if entry.uuid is not None:
        return [i for i in mine if i.interface.id == entry.uuid]
    return same_interface(mine, entry.ifname, lambda i: i.interface.if_name)


def resolve(
    entry: AnnotationEntry, inv: InventoryFile, snapshot: Snapshot
) -> StoredInterface | Waiting:
    """Resolve an annotation to one interface, or say why it waits.

    Args:
        entry: The annotation.
        inv: The file.
        snapshot: Stored records.

    Returns:
        StoredInterface | Waiting: The interface (which may still be
        API-managed only for the claim command), or why the annotation waits.

    Raises:
        None
    """
    device = next(d for d in inv.devices if d.name == entry.device)
    stored, _ = match_device(device, snapshot)
    if stored is None:
        return Waiting(entry, "the device is created by this apply; wait for its discovery")
    found = named(entry, stored.device.id, snapshot)
    if not found and entry.uuid is not None:
        return Waiting(entry, f"no interface of {entry.device} has uuid {entry.uuid}")
    if not found:
        return Waiting(entry, "not discovered yet")
    if len(found) > 1:
        why = f"{len(found)} interfaces are named {entry.ifname!r}; resolve the identity review"
        return Waiting(entry, why)
    return found[0]


def interface_changes(
    inv: InventoryFile, snapshot: Snapshot
) -> tuple[list[Change], tuple[Waiting, ...], int]:
    """Plan annotation updates and releases.

    Args:
        inv: The file.
        snapshot: Stored records.

    Returns:
        tuple[list[Change], tuple[Waiting, ...], int]: Changes in
        ``(device, ifname)`` order, waiting annotations in file order, and
        the unchanged count.

    Raises:
        None
    """
    changes, waiting, same, governed = [], [], 0, set()
    for entry in inv.annotations:
        target = resolve(entry, inv, snapshot)
        if isinstance(target, StoredInterface) and target.interface.managed_by != FILE_OWNER:
            claim = f"vakr interface claim {entry.device} {entry.ifname}"
            why = f"API-managed; run `{claim}` to let {inv.source} govern it (E.19)"
            target = Waiting(entry, why, target.interface.id)
        if isinstance(target, Waiting):
            waiting.append(target)
            continue
        governed.add(target.interface.id)
        if found := interface_diff(entry, target):
            name = f"{entry.device} {target.interface.if_name}"
            changes.append(
                Change(Action.UPDATE, "interface", name, target.interface.id, found, entry)
            )
        same += not found
    for i in snapshot.interfaces:
        if i.interface.managed_by == FILE_OWNER and i.interface.id not in governed:
            why = (
                *interface_diff(None, i),
                f"no annotation in {inv.source}; back to API management",
            )
            name = f"{i.device} {i.interface.if_name}"
            changes.append(Change(Action.RELEASE, "interface", name, i.interface.id, why))
    return sorted(changes, key=lambda c: c.name), tuple(waiting), same
