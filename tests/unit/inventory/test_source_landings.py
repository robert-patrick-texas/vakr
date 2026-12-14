"""A circuit from hirdir, as each interface sees it that it lands on (META-007, META-024, E.43).

hirdir's download runs toward the A side. Traffic downloads into an interface
in vakr, so the two rates change places on the Z side (E.41 #12, E.43 #25).

Dependencies:
    pytest; tests.unit.inventory.source_bundles; vakr.inventory.source.

Example:
    $ uv run pytest tests/unit/inventory/test_source_landings.py
"""

from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from tests.unit.inventory.source_bundles import EXAMPLES, GONE, NEW, REPLACEMENT, STACK, changed
from vakr.inventory.source.bundle import read_bundle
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


def test_meta007_unequal_rates_are_turned_to_each_side() -> None:
    """META-007, E.43 #24, #25: what the A side downloads, the Z side uploads.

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
        (GONE, 1000 * M, 49_500_000, 200 * M),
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
    ("rates", "on_a", "on_z", "given"),
    [
        ({"port_mbps": 100, "down_mbps": None, "up_mbps": None}, (100, 100), (100, 100), RATES),
        ({"port_mbps": 100, "down_mbps": "1.54", "up_mbps": None}, (1.54, 100), (100, 1.54), RATES),
        ({"port_mbps": None, "down_mbps": 5, "up_mbps": None}, (5, None), (None, 5), RATES),
        ({"down_mbps": 5, "up_mbps": 7}, (5, 7), (7, 5), {"down_bps", "up_bps"}),
        ({"port_mbps": 100}, (None, None), (None, None), {"port_bps"}),
        ({}, (None, None), (None, None), set()),
    ],
)
def test_meta007_a_blank_rate_is_the_ports_and_one_left_out_stays_unsaid(
    rates: dict[str, str | int | None],
    on_a: tuple[float | None, ...],
    on_z: tuple[float | None, ...],
    given: set[str],
) -> None:
    """E.43 #4, #25: ``null`` means the port's speed; a rate left out says nothing.

    Args:
        rates: What the bundle gives.
        on_a: The rates in and out on the A side, in Mb/s.
        on_z: The same on the Z side.
        given: The rates that count as given.

    Returns:
        None

    Raises:
        AssertionError: If a rate differs.
    """
    (a, z), _ = landings([circuit("c1", Port("d1", "Gi1"), Port("d2", "Gi2"), **rates)])
    for landing, wanted in ((a, on_a), (z, on_z)):
        want = tuple(None if mbps is None else round(mbps * M) for mbps in wanted)
        assert (landing.down_bps, landing.up_bps) == want
        assert landing.given == given


def test_meta007_a_rate_left_out_is_given_on_the_side_that_it_belongs_to() -> None:
    """E.43 #4, #25: with the download alone given, the Z side is told of its upload alone.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the names are not turned with the rates.
    """
    (a, z), _ = landings([circuit("c1", Port("d1", "Gi1"), Port("d2", "Gi2"), down_mbps=5)])
    assert (a.given, z.given) == ({"down_bps"}, {"up_bps"})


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
