"""Turn each circuit to the interfaces that it lands on (META-007, META-024, blueprint E.43).

hirdir has one record for both ends of a circuit, and its download runs toward
the A side. vakr keeps a circuit's fields on the interface, as that interface
sees them: traffic downloads into it and uploads out of it (E.41 #12). So the
two rates change places for an interface on the Z side, and a blank rate
becomes the port's speed (E.43 #25).

A circuit can't land where no interface is given, or where an interface would
get two (E.43 #29). Such a place is kept with the reason, for the plan to show.
Whether a device has an interface of that name, only storage knows.

Dependencies:
    vakr.domain.circuits: Mb/s to whole bits per second, and vakr's bounds.
    vakr.inventory.interface_names: The form in which names are compared.
    vakr.inventory.source.records: The circuits.

Safety:
    Pure. No place is dropped in silence: each is in one of the two answers.

Example:
    >>> from decimal import Decimal
    >>> from vakr.inventory.source.records import Port
    >>> circuit = SourceCircuit("c1", None, port_mbps=Decimal(1000), down_mbps=Decimal(200),
    ...     a=(Port("d1", "Gi0/0/1"),), z=(Port("d2", "Gi0/0/2"),))
    >>> [(one.device_id, one.down_bps, one.up_bps) for one in landings([circuit])[0]]
    [('d1', 200000000, 1000000000), ('d2', 1000000000, 200000000)]
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from vakr.domain.circuits import RATE_FIELDS, mbps_to_bps
from vakr.domain.errors import ValidationError
from vakr.inventory.interface_names import interface_key
from vakr.inventory.source.records import Port, SourceCircuit

_TURNED = {"port_mbps": "port_bps", "down_mbps": "up_bps", "up_mbps": "down_bps"}
"""``RATE_FIELDS`` as the Z side has them."""


class Unplaced(StrEnum):
    """Why a circuit can't land at a place."""

    NO_INTERFACE = "the circuit names the device and no interface"
    TWO_CIRCUITS = "another circuit is on the same interface"
    BOTH_SIDES = "both sides of the circuit are on the same interface"
    RATE = "a rate of the circuit is more than vakr can store"


@dataclass(frozen=True, slots=True)
class Landing:
    """A place where a circuit lands.

    Attributes:
        device_id: The device, by the bundle's key.
        interface: The interface as typed in hirdir; empty when none was given.
        key: The form of that name that is compared (META-024).
        circuit: The circuit, its own rates not turned.
        port_bps: The speed of the circuit's port, in whole bits per second.
        down_bps: The rate into this interface.
        up_bps: The rate out of this interface.
        given: ``port_bps``, ``down_bps``, ``up_bps``: those that the bundle gives. The
            circuit's own ``given`` has the other fields.
    """

    device_id: str
    interface: str
    key: str
    circuit: SourceCircuit
    port_bps: int | None
    down_bps: int | None
    up_bps: int | None
    given: frozenset[str]


@dataclass(frozen=True, slots=True)
class NotLanded:
    """A place where a circuit can't land.

    Attributes:
        device_id: The device, by the bundle's key.
        interface: The interface as typed; empty when none was given.
        circuit: The circuit.
        why: The reason.
        others: The keys of the other circuits on that interface.
    """

    device_id: str
    interface: str
    circuit: SourceCircuit
    why: Unplaced
    others: tuple[str, ...] = ()


def landings(
    circuits: Iterable[SourceCircuit],
) -> tuple[tuple[Landing, ...], tuple[NotLanded, ...]]:
    """Find every place where the circuits land, and where they can't.

    A retired circuit lands nowhere, as if it were not in the bundle.

    Args:
        circuits: The circuits of a bundle.

    Returns:
        tuple[tuple[Landing, ...], tuple[NotLanded, ...]]: The places, and those
        that can't be used; each in the order of the circuits, the A side first.

    Raises:
        None
    """
    places = [(circuit, port, side_z) for circuit in circuits if circuit.record_status != "retired"
              for side_z, ports in enumerate((circuit.a, circuit.z)) for port in ports]  # fmt: skip
    on_port: defaultdict[tuple[str, str], list[str]] = defaultdict(list)
    for circuit, port, _ in places:
        on_port[_where(port)].append(circuit.id)
    landed, waiting = [], []
    for circuit, port, side_z in places:
        here = on_port[_where(port)]
        others = tuple(dict.fromkeys(one for one in here if one != circuit.id))
        if not _where(port)[1]:
            why, others = Unplaced.NO_INTERFACE, ()
        elif others:
            why = Unplaced.TWO_CIRCUITS
        elif len(here) > 1:
            why = Unplaced.BOTH_SIDES
        elif (landing := _turned(circuit, port, bool(side_z))) is None:
            why = Unplaced.RATE
        else:
            landed.append(landing)
            continue
        waiting.append(NotLanded(port.device_id, port.interface or "", circuit, why, others))
    return tuple(landed), tuple(waiting)


def _where(port: Port) -> tuple[str, str]:
    """Name an interface in the form that is compared.

    Args:
        port: The device and the interface as typed.

    Returns:
        tuple[str, str]: The device's key, and the name's form; empty for no name.

    Raises:
        None
    """
    return port.device_id, interface_key(port.interface or "")


def _turned(circuit: SourceCircuit, port: Port, side_z: bool) -> Landing | None:
    """Turn a circuit to one interface.

    Args:
        circuit: The circuit.
        port: Where it lands.
        side_z: Whether that is on its Z side.

    Returns:
        Landing | None: The place, or ``None`` when vakr can't store a rate.

    Raises:
        None
    """
    names = _TURNED if side_z else RATE_FIELDS
    rates: dict[str, int | None] = {}
    try:
        for name, stored in names.items():
            # A rate that the bundle leaves out stays unsaid; one that is blank is the port's.
            blank = circuit.port_mbps if name in circuit.given else None
            rates[stored] = _bps(getattr(circuit, name) or blank, name)
    except ValidationError:
        return None
    given = frozenset(stored for name, stored in names.items() if name in circuit.given)
    device_id, key = _where(port)
    return Landing(device_id, port.interface or "", key, circuit, rates["port_bps"],
                   rates["down_bps"], rates["up_bps"], given)  # fmt: skip


def _bps(mbps: Decimal | None, name: str) -> int | None:
    """Convert a rate that may be blank.

    Args:
        mbps: The rate in Mb/s.
        name: Its field, for the error.

    Returns:
        int | None: Whole bits per second.

    Raises:
        ValidationError: If it is outside vakr's bounds.
    """
    return None if mbps is None else mbps_to_bps(mbps, name)
