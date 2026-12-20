"""An interface's annotation with hirdir's circuit, and without it (META-007, E.43 #25 to #28).

Dependencies:
    vakr.domain.interfaces, decides: The annotation, and the fields that are a circuit's.
    vakr.inventory.source.landings: A circuit, landed on the interface.

Safety:
    Pure. A text that vakr can't store raises, so that its circuit waits alone.

Example:
    >>> cleared(InterfaceAnnotation(sticky=True, carrier="X", is_wan_circuit=True)).carrier is None
    True
"""

from dataclasses import fields as fields_of
from dataclasses import replace
from uuid import UUID

from vakr.domain.decides import CIRCUIT_FIELDS
from vakr.domain.enums import InterestClass
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.inventory.plan_model import diff
from vakr.inventory.source.landings import Landing

_TEXTS = ("carrier", "carrier_circuit_id", "enterprise_circuit_id", "circuit_type")
_RATES = ("port_bps", "down_bps", "up_bps")
_EMPTY = InterfaceAnnotation()


def cleared(note: InterfaceAnnotation) -> InterfaceAnnotation:
    """Take a circuit off an annotation.

    Args:
        note: The annotation.

    Returns:
        InterfaceAnnotation: The same, with no circuit and no WAN mark.

    Raises:
        None
    """
    return replace(note, **{f: getattr(_EMPTY, f) for f in CIRCUIT_FIELDS})


def typed(note: InterfaceAnnotation) -> bool:
    """Tell whether an annotation names a circuit.

    Args:
        note: The annotation.

    Returns:
        bool: Whether it has a carrier, an ID or a type. Rates alone are not a circuit.

    Raises:
        None
    """
    return any(getattr(note, f) is not None for f in _TEXTS)


def annotation(had: InterfaceAnnotation, landing: Landing) -> InterfaceAnnotation:
    """Lay a circuit over an interface's annotation.

    Args:
        had: The stored annotation.
        landing: The circuit, landed on this interface.

    Returns:
        InterfaceAnnotation: vakr's own fields with hirdir's circuit. A field that the
        bundle leaves out keeps its value, unless it was another circuit's (E.43 #4).
        An Ignore goes, since the circuit's rates need the interface polled (E.45 #19),
        and so does a "not a WAN circuit" mark, since a circuit is one (E.48).

    Raises:
        None
    """
    circuit = landing.circuit
    key = UUID(circuit.id)
    base = cleared(had) if had.circuit_hid not in (None, key) else had
    if base.interest is InterestClass.IGNORED:
        base = replace(base, interest=None)  # the WAN rates need it polled (E.45 #19)
    said: dict[str, object] = {f: getattr(circuit, f) for f in _TEXTS if f in circuit.given}
    said |= {f: getattr(landing, f) for f in _RATES if f in landing.given}
    if "carrier_hid" in circuit.given:
        said["carrier_hid"] = UUID(circuit.carrier_hid) if circuit.carrier_hid else None
    landed = {"circuit_hid": key, "is_wan_circuit": True, "not_wan_circuit": False}
    return replace(base, **{**said, **landed})


def contradicted(had: InterfaceAnnotation, want: InterfaceAnnotation) -> tuple[str, ...]:
    """List what a person typed of a circuit and hirdir says otherwise (E.43 #28).

    Args:
        had: The stored annotation, with no circuit of hirdir's.
        want: The same with hirdir's circuit.

    Returns:
        tuple[str, ...]: Such as ``carrier: ACME -> Globex``. A blank field is filled
        without a question, and capitals don't count.

    Raises:
        None
    """
    pairs = [(f, getattr(had, f), getattr(want, f)) for f in (*_TEXTS, *_RATES)]
    return diff([(f, old, new) for f, old, new in pairs
                 if old is not None and str(old).casefold() != str(new).casefold()])  # fmt: skip


def interface_details(had: InterfaceAnnotation, want: InterfaceAnnotation) -> tuple[str, ...]:
    """List what changes on an interface.

    Args:
        had: The stored annotation.
        want: The wanted one.

    Returns:
        tuple[str, ...]: One item for each field, the rates in Mb/s.

    Raises:
        None
    """
    return diff([(f.name, getattr(had, f.name), getattr(want, f.name)) for f in fields_of(had)])
