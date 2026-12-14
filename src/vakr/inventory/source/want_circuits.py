"""The circuits on vakr's interfaces, as hirdir has them (META-007, META-020, blueprint E.43).

A circuit lands on an interface of a device that vakr holds. There hirdir
decides the circuit's fields, and the interface is a WAN circuit. When the
circuit goes elsewhere or ends, the fields and the mark go with it. A circuit
that waits at the interface that it is on stays there.

Dependencies:
    vakr.inventory.interface_names: How names compare (META-024).
    vakr.inventory.source.landings: Each place, with its rates turned.
    vakr.inventory.source.circuit_notes: An annotation with and without a circuit.

Safety:
    Pure. What a person typed is never overwritten where hirdir says otherwise: the
    circuit waits for a person (E.43 #28).

Example:
    >>> want_circuits(draft)  # doctest: +SKIP
"""

from dataclasses import replace
from uuid import UUID

from vakr.domain.enums import AdminState
from vakr.domain.errors import ValidationError
from vakr.domain.interfaces import Interface
from vakr.domain.source import HIRDIR
from vakr.inventory.interface_names import interface_key, same_interface
from vakr.inventory.source.circuit_notes import annotation, cleared, contradicted, typed
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.landings import Landing, landings
from vakr.inventory.source.plan_model import SourceProposal
from vakr.inventory.source.records import SourceCircuit
from vakr.inventory.source.status import ENDS, RETIRED, UNKNOWN_END, odd

type Place = tuple[UUID | None, str, str]
"""vakr's device, the circuit's key, and the interface's name as it is compared; empty for
any interface of the device."""


def circuit_label(circuit: SourceCircuit) -> str:
    """Name a circuit as a person knows it.

    Args:
        circuit: The circuit.

    Returns:
        str: The team's own ID, else hirdir's name for it, else its key.

    Raises:
        None
    """
    return circuit.enterprise_circuit_id or circuit.name or circuit.id


def want_circuits(draft: Draft) -> None:
    """Work out where the circuits land, and take them off where they don't any more.

    Args:
        draft: The plan in the making, its devices settled.

    Returns:
        None

    Raises:
        None
    """
    names = {one.id: one.name for one in draft.bundle.devices}
    unread = {c.id for c in draft.bundle.circuits if odd("circuit", c.record_status)}
    waits: set[Place] = set()
    for one in draft.bundle.circuits:
        if why := odd("circuit", one.record_status):
            draft.wait("circuit", one.id, circuit_label(one), f"{why}, so nothing changes")
            for port in (*one.a, *one.z):
                device = draft.place("device", port.device_id)
                waits.add((device, one.id, interface_key(port.interface or "")))
    landed, stuck = landings(c for c in draft.bundle.circuits if c.id not in unread)
    for no in stuck:
        device, key = draft.place("device", no.device_id), interface_key(no.interface)
        waits.add((device, no.circuit.id, key))
        if device in draft.frozen or (
                device is None and ("device", no.device_id) not in draft.waiting):  # fmt: skip
            continue  # vakr doesn't watch the device, so there is nothing to correct for it
        others = f" ({', '.join(sorted(no.others))})" if no.others else ""
        where = f"{names[no.device_id]} {no.interface}".strip()
        why = f"{where}: {no.why.value}{others}; correct it in hirdir"
        draft.wait("circuit", no.circuit.id, circuit_label(no.circuit), why,
                   at=f"{no.device_id} {key}")  # fmt: skip
    for landing in landed:
        if why := _land(draft, landing, names[landing.device_id]):
            waits.add((draft.place("device", landing.device_id), landing.circuit.id, landing.key))
            draft.wait("circuit", landing.circuit.id, circuit_label(landing.circuit), why,
                       at=f"{landing.device_id} {landing.key}")  # fmt: skip
    _leave(draft, waits, unread)
    _say_the_rest(draft, unread, waits)


def _land(draft: Draft, landing: Landing, name: str) -> str | None:
    """Put one circuit on its interface, or say why it waits.

    Args:
        draft: The plan in the making.
        landing: The place.
        name: The device's name in hirdir.

    Returns:
        str | None: Why it waits; ``None`` when it landed, or when vakr doesn't watch the
        device.

    Raises:
        None
    """
    device = draft.place("device", landing.device_id)
    if device in draft.frozen:
        return None
    if device is None:
        waits = ("device", landing.device_id) in draft.waiting
        return f"the device {name} waits" if waits else None
    holder = draft.wanted["device"].get(device) or draft.stored.devices[device]
    if holder.managed_by != HIRDIR:
        return f"the device {name} waits"  # vakr adopted it, and it can't pass back yet
    found = same_interface(draft.stored.interfaces.get(device, ()), landing.interface,
                           lambda i: i.if_name)  # fmt: skip
    if len(found) == 1:
        return _put(draft, landing, found[0], name)
    if not found:
        return f"{name} has no interface {landing.interface} yet"
    return (f"{name} has {len(found)} interfaces named {landing.interface}; resolve the "
            "identity review")  # fmt: skip


def _put(draft: Draft, landing: Landing, port: Interface, name: str) -> str | None:
    """Lay a circuit over its interface, where vakr can store it and nobody typed another.

    Args:
        draft: The plan in the making.
        landing: The circuit, turned to the interface.
        port: The interface.
        name: The device's name in hirdir.

    Returns:
        str | None: Why it waits, or ``None``.

    Raises:
        None
    """
    try:
        want = annotation(port.annotation, landing)
    except ValidationError as exc:
        return f"vakr can't store it on {name} {port.if_name}: {exc}; correct it in hirdir"
    if port.annotation.circuit_hid is None and (differs := contradicted(port.annotation, want)):
        where, hid = f"{name} {port.if_name}", landing.circuit.id
        draft.matches.proposals["circuit", hid, str(port.id)] = SourceProposal(
            "circuit", circuit_label(landing.circuit), hid, port, where, "interface", differs,
            sure=False)  # fmt: skip
        return (f"{where} has a circuit that was typed in vakr, and hirdir says otherwise: "
                f"{'; '.join(differs)}. Confirm it with `vakr inventory match {hid}`")  # fmt: skip
    draft.wanted["interface"][port.id] = replace(port, annotation=want)
    return None


def _leave(draft: Draft, waits: set[Place], unread: set[str]) -> None:
    """Take the circuits off the interfaces that they left, also on a device that ended.

    Args:
        draft: The plan in the making, the landings done.
        waits: Where a circuit waits: it stays on such an interface.
        unread: The circuits that vakr can't read; they stay where they are.

    Returns:
        None

    Raises:
        None
    """
    live = {c.id for c in draft.bundle.circuits if c.record_status != RETIRED}
    gone = {c.id for c in draft.bundle.circuits} - live
    gone |= {t.id for t in draft.bundle.tombstones if t.entity == "circuit" and t.reason in ENDS}
    for circuit in draft.bundle.circuits:
        for port in (*circuit.a, *circuit.z):
            if (device := draft.place("device", port.device_id)) in draft.frozen:
                waits.add((device, circuit.id, interface_key(port.interface or "")))
    placed = {draft.place("device", one.id) for one in draft.bundle.devices}
    for device, ports in draft.stored.interfaces.items():
        if draft.stored.devices[device].managed_by != HIRDIR:
            continue
        # Two devices of the bundle may stand for it: then nobody can say what is on it.
        unsure = device in draft.spoken and device not in placed
        for port in ports:
            key = str(port.annotation.circuit_hid)
            if port.annotation.circuit_hid is None or port.id in draft.wanted["interface"]:
                continue
            stays = {(device, key, interface_key(port.if_name)), (device, key, "")} & waits
            if key in gone or not (unsure or stays or key not in live or key in unread):
                new = replace(port, annotation=cleared(port.annotation))
                draft.wanted["interface"][port.id] = new


def _say_the_rest(draft: Draft, unread: set[str], waits: set[Place]) -> None:
    """Note the circuits on vakr's interfaces that hirdir doesn't speak of (E.43 #28).

    Args:
        draft: The plan in the making, the landings done.
        unread: The circuits that vakr can't read, which are listed already.
        waits: Where a circuit waits or stays, which is listed already.

    Returns:
        None

    Raises:
        None
    """
    ended = {t.id for t in draft.bundle.tombstones if t.entity == "circuit"}
    live = {c.id for c in draft.bundle.circuits}
    busy = {(device, name) for device, _, name in waits}
    for device, ports in draft.stored.interfaces.items():
        holder = draft.final("device")[device]
        if holder.managed_by != HIRDIR or holder.admin_state is AdminState.RETIRED:
            continue
        for port in ports:
            key = port.annotation.circuit_hid
            if port.id in draft.wanted["interface"] or str(key) in unread:
                continue
            text = None
            if key is None and (device, interface_key(port.if_name)) in busy:
                continue
            if key is None and typed(port.annotation):
                text = "its circuit is vakr's own, and hirdir has none there; it stays"
            elif key is not None and str(key) in ended:
                text = f"its circuit: {UNKNOWN_END}"
            elif key is not None and str(key) not in live:
                text = "hirdir says nothing of its circuit any more; it stays"
            if text is not None:
                draft.note("interface", f"{holder.name} {port.if_name}", text)
