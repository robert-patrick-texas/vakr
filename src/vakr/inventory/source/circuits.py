"""Read a bundle's circuits, as hirdir has them (META-007, META-017, blueprint E.43).

A circuit in hirdir is one record for both ends. ``landings`` turns it to the
side of each interface that it lands on.

Dependencies:
    vakr.inventory.source.places, records, rows, values: Bounds, records and reads.

Safety:
    Pure. A rate stays the exact decimal that was written.

Example:
    >>> from vakr.inventory.source.rows import Seen
    >>> seen = Seen(ids={"devices": frozenset({"d1"}), "sites": frozenset(),
    ...     "locations": frozenset(), "carrier_networks": frozenset()})
    >>> side = {"device_id": "d1", "interface": "Gi0/0/1"}
    >>> read_circuits(Row({"circuits": [{"id": "c1", "a": side}]}, "", seen))[0].a
    (Port(device_id='d1', interface='Gi0/0/1'),)
"""

from vakr.inventory.source.places import COMMON, MAX_NAME
from vakr.inventory.source.records import Port, SourceCircuit
from vakr.inventory.source.rows import Row
from vakr.inventory.source.values import MAX_ID, hid, rate, reference, word

MAX_ENTERPRISE_ID = 100
MAX_TYPE = 50
MAX_INTERFACE = 100

_VALUES = frozenset({
    "name", "enterprise_circuit_id", "circuit_type", "carrier", "carrier_hid",
    "carrier_circuit_id", "port_mbps", "down_mbps", "up_mbps",
})  # fmt: skip
CIRCUIT_FIELDS = COMMON | _VALUES | {"carriers", "a", "z"}
OTHER_DEVICE_FIELDS = frozenset({"device_id", "interface", "interface_id"})
SIDE_FIELDS = OTHER_DEVICE_FIELDS | {
    "site_id", "location_id", "other_devices", "carrier_network_id", "note",
}  # fmt: skip


def read_circuits(top: Row) -> tuple[SourceCircuit, ...]:
    """Read the circuits.

    Args:
        top: The bundle.

    Returns:
        tuple[SourceCircuit, ...]: The circuits, no two with one ID of the team's own.

    Raises:
        BundleError: At the first field that breaks the format.
    """
    found, taken = [], set()
    for row in top.rows("circuits"):
        circuit = _circuit(row)
        if circuit.enterprise_circuit_id in taken:
            raise row.error("enterprise_circuit_id", "is the ID of an earlier circuit too")
        taken |= {circuit.enterprise_circuit_id} - {None}
        found.append(circuit)
    return tuple(found)


def _circuit(row: Row) -> SourceCircuit:
    """Read one circuit.

    Args:
        row: The circuit.

    Returns:
        SourceCircuit: The record.

    Raises:
        BundleError: At the first field that breaks the format.
    """
    row.note_unknown(CIRCUIT_FIELDS)
    a, z = row.child("a"), row.child("z")
    if a is None:
        raise row.error("a", "is missing or empty")
    return SourceCircuit(
        id=row.required("id", MAX_ID),
        hid=hid(row),
        name=row.text("name", MAX_NAME),
        enterprise_circuit_id=row.text("enterprise_circuit_id", MAX_ENTERPRISE_ID),
        circuit_type=row.text("circuit_type", MAX_TYPE),
        carrier=row.text("carrier", MAX_NAME),
        carrier_hid=hid(row, "carrier_hid"),
        carrier_circuit_id=row.text("carrier_circuit_id", MAX_NAME),
        port_mbps=rate(row, "port_mbps"),
        down_mbps=rate(row, "down_mbps"),
        up_mbps=rate(row, "up_mbps"),
        a=_ports(a),
        z=() if z is None else _ports(z),
        record_status=word(row, "record_status"),
        given=row.given(_VALUES),
    )


def _ports(side: Row) -> tuple[Port, ...]:
    """Read the devices that one side of a circuit lands on.

    Args:
        side: The side.

    Returns:
        tuple[Port, ...]: Each device once; empty when the side names none.

    Raises:
        BundleError: If the side breaks the format, ends in two kinds of place, or
            names a device twice.
    """
    side.note_unknown(SIDE_FIELDS)
    placed = [reference(side, "site_id", "sites"), reference(side, "location_id", "locations")]
    if reference(side, "carrier_network_id", "carrier_networks") and any(placed):
        raise side.error("carrier_network_id", "names a carrier network beside a site or location")
    ports = []
    if device := reference(side, "device_id", "devices"):
        ports.append(Port(device, side.text("interface", MAX_INTERFACE)))
    for other in side.rows("other_devices"):
        other.note_unknown(OTHER_DEVICE_FIELDS)
        device = reference(other, "device_id", "devices")
        if device is None:
            raise other.error("device_id", "is missing or empty")
        if any(device == port.device_id for port in ports):
            raise other.error("device_id", "names a device that this side names already")
        ports.append(Port(device, other.text("interface", MAX_INTERFACE)))
    return tuple(ports)
