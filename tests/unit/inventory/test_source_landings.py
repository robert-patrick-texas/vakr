"""A circuit from hirdir, on each interface that it lands on (META-007, META-024, E.43).

hirdir's download is what an interface receives and its upload what it sends,
at every end of a circuit. So each end takes the rates as given, and a blank
one becomes the port's speed (the Architect, 2026-12-16; E.41 #12, E.43 #25).

Dependencies:
    pytest; tests.unit.inventory.source_bundles; vakr.inventory.source.

Example:
    $ uv run pytest tests/unit/inventory/test_source_landings.py
"""

from dataclasses import replace
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from tests.unit.inventory.source_bundles import EXAMPLES, GONE, NEW, REPLACEMENT, STACK, changed
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.inventory.source.bundle import read_bundle
from vakr.inventory.source.circuit_notes import annotation, interface_details
from vakr.inventory.source.landings import Landing, Unplaced, landings
from vakr.inventory.source.records import Port, SourceCircuit

M = 1_000_000
RATES = frozenset({"port_bps", "down_bps", "up_bps"})


def circuit(key: str, a: Port, z: Port | None = None, **rates: str | int | None) -> SourceCircuit:
    """Build a circuit whose given rates are the ones named.

    Args:
        key: Its key.
        a: Where its A side lands.
        z: Where its Z side lands.
        **rates: ``port_mbps``, ``down_mbps``, ``up_mbps``; ``None`` for a blank one.

    Returns:
        SourceCircuit: The circuit.

    Raises:
        None
    """
    exact: dict[str, Any] = {
        name: None if rate is None else Decimal(rate) for name, rate in rates.items()
    }
    return SourceCircuit(key, key, a=(a,), z=(z,) if z else (), given=frozenset(rates), **exact)


def seen(landing: Landing) -> tuple[str, int | None, int | None, int | None]:
    """Return what one interface sees of the circuit.

    Args:
        landing: The place.

    Returns:
        tuple: The device, then the port's speed, the rate in, and the rate out.

    Raises:
        None
    """
    return landing.device_id, landing.port_bps, landing.down_bps, landing.up_bps


def test_meta007_each_end_takes_the_rates_as_given() -> None:
    """META-007, E.43 #24, #25: the A end and the Z end download at the same rate; no turn.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a rate, a name or a field differs.
    """
    landed, waiting = landings(read_bundle(REPLACEMENT.read_bytes()).circuits)
    assert waiting == ()
    assert [seen(one) for one in landed] == [
        (NEW, 1000 * M, 200 * M, 49_500_000),
        (GONE, 1000 * M, 200 * M, 49_500_000),  # the Z end, not turned
        (NEW, 1000 * M, 1000 * M, 100 * M),  # a blank rate is the port's speed
        (STACK, 1000 * M, 1000 * M, 100 * M),  # beside the first, on the same side
    ]
    assert [(one.interface, one.key) for one in landed] == [
        ("Gi0/0/1", "gigabitethernet0/0/1"),
        ("GigabitEthernet 0/0/2", "gigabitethernet0/0/2"),
        ("Gi0/0/2", "gigabitethernet0/0/2"),
        ("Te1/1/1", "tengigabitethernet1/1/1"),
    ]
    assert {one.given for one in landed} == {RATES}
    metro = landed[2].circuit
    assert (metro.circuit_type, metro.carrier_circuit_id) == ("metro ethernet", None)
    assert "carrier_circuit_id" in metro.given


def test_meta007_the_shared_example_of_a_stack_lands_on_every_device() -> None:
    """CFG-016, META-007: the shared format's circuit with a second device on its A side.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a place is lost.
    """
    path = EXAMPLES / "valid/09-hirdir-stack-and-carrier-network.json"
    landed, waiting = landings(read_bundle(path.read_bytes()).circuits)
    assert [(one.circuit.enterprise_circuit_id, one.device_id[-4:], one.key) for one in landed] == [
        ("EXC-000123", "1001", "gigabitethernet0/0/1"),
        ("EXC-000123", "1002", "gigabitethernet0/0/2"),
        ("EXC-000124", "1001", "gigabitethernet0/0/2"),
        ("EXC-000124", "1004", "gigabitethernet0/0/2"),
    ]
    assert waiting == ()


@pytest.mark.parametrize(
    ("rates", "wanted", "given"),
    [
        ({"port_mbps": 100, "down_mbps": None, "up_mbps": None}, (100, 100), RATES),
        ({"port_mbps": 1000, "down_mbps": 1000, "up_mbps": 40}, (1000, 40), RATES),
        ({"port_mbps": 1000, "down_mbps": None, "up_mbps": 40}, (1000, 40), RATES),
        ({"port_mbps": 100, "down_mbps": "1.54", "up_mbps": None}, (1.54, 100), RATES),
        ({"port_mbps": None, "down_mbps": 5, "up_mbps": None}, (5, None), RATES),
        ({"down_mbps": 5, "up_mbps": 7}, (5, 7), {"down_bps", "up_bps"}),
        ({"port_mbps": 100}, (None, None), {"port_bps"}),
        ({}, (None, None), set()),
    ],
)
def test_meta007_a_blank_rate_is_the_ports_and_one_left_out_stays_unsaid(
    rates: dict[str, str | int | None], wanted: tuple[float | None, ...], given: set[str]
) -> None:
    """E.43 #4, #25, RATE-008: ``null`` means the port's speed; a rate left out says nothing.

    Port 1000 with download 1000 and upload 40 is the same as port 1000 with upload 40
    alone. The Z end has what the A end has.

    Args:
        rates: What the bundle gives.
        wanted: The rates in and out at both ends, in Mb/s.
        given: The rates that count as given.

    Returns:
        None

    Raises:
        AssertionError: If a rate differs.
    """
    (a, z), _ = landings([circuit("c1", Port("d1", "Gi1"), Port("d2", "Gi2"), **rates)])
    want = tuple(None if mbps is None else round(mbps * M) for mbps in wanted)
    for landing in (a, z):
        assert (landing.down_bps, landing.up_bps) == want
        assert landing.given == given


def test_meta007_a_rate_left_out_is_left_out_at_both_ends() -> None:
    """E.43 #4, #25: with the download alone given, both ends are told of the download alone.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If an end is told of another rate.
    """
    (a, z), _ = landings([circuit("c1", Port("d1", "Gi1"), Port("d2", "Gi2"), down_mbps=5)])
    assert (a.given, z.given) == ({"down_bps"}, {"down_bps"})


@pytest.mark.parametrize("zero", [0, 0.0])
def test_meta007_a_rate_of_zero_is_blank(zero: float) -> None:
    """E.41, E.43: 0 is read as blank, so the circuit has its port's speed.

    Args:
        zero: The rate as the bundle writes it.

    Returns:
        None

    Raises:
        AssertionError: If a rate of 0 reaches the interface.
    """
    read = read_bundle(changed("circuits.0.down_mbps", zero))
    assert read.circuits[0].down_mbps is None
    assert seen(landings(read.circuits)[0][0]) == (NEW, 1000 * M, 1000 * M, 49_500_000)
    read = read_bundle(changed("circuits.0.port_mbps", zero))
    assert seen(landings(read.circuits)[0][0]) == (NEW, None, 200 * M, 49_500_000)


def test_meta024_what_can_not_land_is_kept_with_the_reason() -> None:
    """META-018, E.43 #29: no interface, two circuits on one, or a rate out of bounds.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a place is lost, or one that is wrong lands.
    """
    circuits = [
        circuit("c1", Port("d1", "Gi0/0/1")),
        circuit("c2", Port("d1", "GigabitEthernet0/0/1"), Port("d2", "Gi0/0/1")),
        circuit("c3", Port("d3"), Port("d4", "  ")),
        circuit("c4", Port("d5", "Te1/0/1"), Port("d5", "te1/0/1")),
        circuit("c5", Port("d6", "Gi1"), down_mbps=10_000_001),
    ]
    landed, waiting = landings(circuits)
    assert [(one.circuit.id, one.device_id) for one in landed] == [("c2", "d2")]
    assert [(one.circuit.id, one.device_id, one.why, one.others) for one in waiting] == [
        ("c1", "d1", Unplaced.TWO_CIRCUITS, ("c2",)),
        ("c2", "d1", Unplaced.TWO_CIRCUITS, ("c1",)),
        ("c3", "d3", Unplaced.NO_INTERFACE, ()),
        ("c3", "d4", Unplaced.NO_INTERFACE, ()),
        ("c4", "d5", Unplaced.BOTH_SIDES, ()),
        ("c4", "d5", Unplaced.BOTH_SIDES, ()),
        ("c5", "d6", Unplaced.RATE, ()),
    ]
    assert str(waiting[2].why) == "the circuit names the device and no interface"


def test_meta024_a_retired_circuit_leaves_the_interface_to_another() -> None:
    """E.43: a circuit whose own record is retired lands nowhere and blocks nothing.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If it still counts.
    """
    old = replace(circuit("c1", Port("d1", "Gi1")), record_status="retired")
    landed, waiting = landings([old, circuit("c2", Port("d1", "Gi1"))])
    assert [one.circuit.id for one in landed] == ["c2"]
    assert waiting == ()


def test_meta007_the_first_pull_after_the_update_finds_no_false_change() -> None:
    """META-007, E.41 #18, E.43 #25: what the older pull stored stays, but unequal rates at Z.

    The older pull filled a blank rate with the port's speed, so it stored both rates,
    which the migrations leave alone. Only a Z end whose rates differ changes: it was turned.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    hid = "0193a8e2-6c1f-7a10-8b2c-3d4e5f00c001"
    one = circuit(hid, Port("d1", "Gi1"), Port("d2", "Gi2"), port_mbps=1000, down_mbps=None,
                  up_mbps=40)  # fmt: skip
    full = replace(one, up_mbps=None)
    old = InterfaceAnnotation(is_wan_circuit=True, circuit_hid=UUID(hid), port_bps=1000 * M)
    stored_a = replace(old, down_bps=1000 * M, up_bps=40 * M)
    stored_z = replace(old, down_bps=40 * M, up_bps=1000 * M)  # turned by the older pull
    (a, z), _ = landings([one])
    assert interface_details(stored_a, annotation(stored_a, a)) == ()
    assert interface_details(stored_z, annotation(stored_z, z)) == (
        "down_mbps: 40 -> 1000", "up_mbps: 1000 -> 40")  # fmt: skip
    (a, z), _ = landings([full])
    flat = replace(old, down_bps=1000 * M, up_bps=1000 * M)
    assert [interface_details(flat, annotation(flat, end)) for end in (a, z)] == [(), ()]


def test_meta016_a_circuit_takes_back_a_not_a_wan_circuit_mark() -> None:
    """META-016, E.48: hirdir's circuit lands on an interface a person marked "not a WAN circuit".

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the mark stays, which no stored annotation allows.
    """
    landed, _ = landings(read_bundle(REPLACEMENT.read_bytes()).circuits)
    laid = annotation(InterfaceAnnotation(not_wan_circuit=True), landed[0])
    assert (laid.is_wan_circuit, laid.not_wan_circuit) == (True, False)
