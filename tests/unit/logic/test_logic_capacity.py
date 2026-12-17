"""Tests for the utilization denominator and line rate (RATE-T08, RATE-008, RATE-010).

The order for each direction is override, the circuit's rate, the circuit's
port speed, ``ifHighSpeed`` normalised from Mb/s, then ``ifSpeed``. Each row
also checks the label the UI shows. What the port can carry, which flags a
sample, and the line rate, which judges 32-bit wraps, are tested apart,
because neither may ever see a circuit's rate (E.41 decision 14).

Dependencies:
    pytest: Tables.
    vakr.logic.capacity, circuit_capacity, rates: Under test.

Example:
    $ uv run pytest tests/unit/logic/test_logic_capacity.py
"""

from dataclasses import fields, replace
from pathlib import Path
from typing import get_type_hints

import pytest

from vakr.domain.enums import CounterFamily, UptimeContinuity
from vakr.logic import circuit_capacity
from vakr.logic.baseline import RateContext
from vakr.logic.capacity import (
    IF_SPEED_MAX,
    Capacity,
    CapacityInputs,
    CapacitySource,
    line_rate_bps,
    port_capacity,
)
from vakr.logic.circuit_capacity import (
    NO_CIRCUIT,
    CircuitRates,
    DirectionalCapacity,
    utilization_capacity,
)
from vakr.logic.counters import CounterSample
from vakr.logic.rates import compute_rates

ALL = CapacityInputs(
    override_bps=50_000_000,
    if_high_speed_mbps=1000,
    if_speed_bps=1_000_000_000,
)


def inputs(**changes: object) -> CapacityInputs:
    """Build capacity inputs from ``ALL`` with some fields replaced.

    Args:
        **changes: Field values to replace; None removes a source.

    Returns:
        CapacityInputs: The inputs.

    Raises:
        None
    """
    return replace(ALL, **changes)


@pytest.mark.parametrize(
    ("given", "bps", "source", "label"),
    [
        pytest.param(
            inputs(),
            50_000_000,
            CapacitySource.OVERRIDE,
            "capacity override",
            id="RATE-T08 override wins over everything",
        ),
        pytest.param(
            inputs(override_bps=None),
            10**9,
            CapacitySource.IF_HIGH_SPEED,
            "ifHighSpeed",
            id="RATE-T08 ifHighSpeed normalised from Mb/s",
        ),
        pytest.param(
            CapacityInputs(if_high_speed_mbps=0, if_speed_bps=10_000_000),
            10_000_000,
            CapacitySource.IF_SPEED,
            "ifSpeed",
            id="RATE-T08 ifHighSpeed of 0 means unknown; ifSpeed used",
        ),
        pytest.param(
            CapacityInputs(if_high_speed_mbps=100_000, if_speed_bps=IF_SPEED_MAX),
            10**11,
            CapacitySource.IF_HIGH_SPEED,
            "ifHighSpeed",
            id="RATE-T08 100G: saturated ifSpeed, ifHighSpeed used",
        ),
        pytest.param(
            CapacityInputs(if_speed_bps=1_544_000),
            1_544_000,
            CapacitySource.IF_SPEED,
            "ifSpeed",
            id="RATE-T08 ifSpeed alone",
        ),
    ],
)
def test_rate_t08_port_capacity_precedence_and_label(
    given: CapacityInputs, bps: int, source: CapacitySource, label: str
) -> None:
    """RATE-T08, RATE-009: what the port can carry is the override, else the reported speed.

    Args:
        given: What is known about the interface.
        bps: Expected denominator.
        source: Expected source.
        label: Expected UI label.

    Returns:
        None

    Raises:
        None
    """
    capacity = port_capacity(given)
    assert capacity == Capacity(bps, source)
    assert capacity.label == label
    # With no circuit, a view measures both directions against the same capacity.
    assert utilization_capacity(given, NO_CIRCUIT) == DirectionalCapacity(capacity, capacity)


GIG = CapacityInputs(if_high_speed_mbps=1000)
TUNNEL = CapacityInputs(if_speed_bps=100_000, link_speed=False)


@pytest.mark.parametrize(
    ("port", "circuit", "inbound", "outbound"),
    [
        pytest.param(ALL, CircuitRates(2 * 10**7, 10**7, 3 * 10**7),
                     (50_000_000, "capacity override"), (50_000_000, "capacity override"),
                     id="RATE-T08 the override wins in both directions"),
        pytest.param(GIG, CircuitRates(10**8, 2 * 10**7, 5 * 10**8),
                     (10**8, "circuit rate"), (2 * 10**7, "circuit rate"),
                     id="RATE-T08 inbound is the download, outbound the upload"),
        pytest.param(GIG, CircuitRates(10**9, 4 * 10**7, 10**9),
                     (10**9, "circuit rate"), (4 * 10**7, "circuit rate"),
                     id="RATE-T08 port 1000, download 1000, upload 40"),
        pytest.param(GIG, CircuitRates(up_bps=4 * 10**7, port_bps=10**9),
                     (10**9, "circuit port speed"), (4 * 10**7, "circuit rate"),
                     id="RATE-T08 a blank download takes the port speed: port 1000, upload 40"),
        pytest.param(GIG, CircuitRates(down_bps=10**8, port_bps=5 * 10**8),
                     (10**8, "circuit rate"), (5 * 10**8, "circuit port speed"),
                     id="RATE-T08 a blank upload takes the port speed, not the download"),
        pytest.param(GIG, CircuitRates(down_bps=10**8),
                     (10**8, "circuit rate"), (10**9, "ifHighSpeed"),
                     id="RATE-T08 one rate and no port speed: the other goes down the order"),
        pytest.param(GIG, CircuitRates(port_bps=5 * 10**8),
                     (5 * 10**8, "circuit port speed"), (5 * 10**8, "circuit port speed"),
                     id="RATE-T08 the circuit's port speed before ifHighSpeed"),
        pytest.param(GIG, NO_CIRCUIT,
                     (10**9, "ifHighSpeed"), (10**9, "ifHighSpeed"),
                     id="RATE-T08 no circuit: the reported speed"),
        pytest.param(TUNNEL, CircuitRates(10**8, 2 * 10**7),
                     (10**8, "circuit rate"), (2 * 10**7, "circuit rate"),
                     id="E.41 #13 a tunnel with a circuit rate has a capacity"),
        pytest.param(TUNNEL, CircuitRates(port_bps=10**8),
                     (10**8, "circuit port speed"), (10**8, "circuit port speed"),
                     id="E.41 #13 a tunnel with a circuit port speed has one too"),
    ],
)  # fmt: skip
def test_rate_t08_each_direction(
    port: CapacityInputs,
    circuit: CircuitRates,
    inbound: tuple[int, str],
    outbound: tuple[int, str],
) -> None:
    """RATE-T08, E.41 #13: the order, the direction, and the label.

    Args:
        port: What the port can carry.
        circuit: What the circuit is limited to.
        inbound: Expected inbound capacity and label.
        outbound: Expected outbound capacity and label.

    Returns:
        None

    Raises:
        None
    """
    found = utilization_capacity(port, circuit)
    assert found is not None
    assert (found.inbound.bps, found.inbound.label) == inbound
    assert (found.outbound.bps, found.outbound.label) == outbound


def test_rate_t08_one_rate_with_nothing_for_the_other_direction_is_no_capacity() -> None:
    """RATE-008, E.41 #12: both directions are known, or neither; input refuses this case.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert utilization_capacity(TUNNEL, CircuitRates(down_bps=10**8)) is None
    assert utilization_capacity(TUNNEL, CircuitRates(up_bps=10**8)) is None


def test_rate_t10_the_collector_never_sees_a_circuit_rate() -> None:
    """RATE-T10, E.41 #14: the flag and the wrap check take the port's inputs only.

    The code that judges and stores samples does not import the views' rule either.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    names = {f.name for f in fields(CapacityInputs)}
    assert names == {"override_bps", "if_high_speed_mbps", "if_speed_bps", "link_speed"}
    assert get_type_hints(RateContext)["capacity"] is CapacityInputs
    source = Path(circuit_capacity.__file__).parents[1]
    judges = [*(source / "app").rglob("*.py"), *(source / "collectors").rglob("*.py"),
              source / "logic/rates.py", source / "logic/baseline.py"]  # fmt: skip
    assert len(judges) > 20
    assert [p.name for p in judges if "circuit_capacity" in p.read_text(encoding="utf-8")] == []


@pytest.mark.parametrize(
    "given",
    [
        pytest.param(CapacityInputs(), id="RATE-T08 nothing known"),
        pytest.param(
            CapacityInputs(if_speed_bps=IF_SPEED_MAX), id="RATE-T08 saturated ifSpeed only"
        ),
        pytest.param(CapacityInputs(if_speed_bps=0, if_high_speed_mbps=0), id="RATE-T08 zeros"),
    ],
)
def test_rate_t08_unknown_capacity(given: CapacityInputs) -> None:
    """RATE-010: with no usable source, utilization is unavailable, not guessed.

    Args:
        given: What is known about the interface.

    Returns:
        None

    Raises:
        None
    """
    assert port_capacity(given) is None
    assert utilization_capacity(given, NO_CIRCUIT) is None
    prev, curr = (
        CounterSample(CounterFamily.HC64, in_octets=0),
        CounterSample(CounterFamily.HC64, in_octets=7500),
    )
    r = compute_rates(prev, curr, RateContext(60.0, 60.0, UptimeContinuity.CONTINUOUS, given))
    assert (r.in_octets.rate, r.in_utilization_pct, r.capacity) == (1000.0, None, None)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        pytest.param(CapacityInputs(), None, id="E.4 unknown"),
        pytest.param(
            CapacityInputs(override_bps=5 * 10**7, if_high_speed_mbps=1000),
            10**9,
            id="E.4 sub-rate override on a gigabit port: the port speed",
        ),
        pytest.param(
            CapacityInputs(override_bps=10**10, if_speed_bps=10**9),
            10**10,
            id="E.4 override above a wrong ifSpeed",
        ),
        pytest.param(
            CapacityInputs(if_speed_bps=IF_SPEED_MAX),
            IF_SPEED_MAX,
            id="E.4 saturated ifSpeed is a lower bound",
        ),
    ],
)
def test_line_rate(given: CapacityInputs, expected: int | None) -> None:
    """Line rate is the largest physical or explicit rate, for wrap safety (E.4).

    Args:
        given: What is known about the interface.
        expected: Expected line rate.

    Returns:
        None

    Raises:
        None
    """
    assert line_rate_bps(given) == expected


def test_negative_capacity_is_rejected() -> None:
    """No agent or configuration can mean a negative speed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValueError, match="negative"):
        CapacityInputs(if_speed_bps=-1)
    with pytest.raises(ValueError, match="negative"):
        CircuitRates(port_bps=-1)


def test_slow_links_prefer_exact_if_speed_over_rounded_if_high_speed() -> None:
    """A T1 reports ifHighSpeed 2 (rounded) but ifSpeed 1544000 (exact); use the exact one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    from vakr.logic.capacity import CapacityInputs, CapacitySource, port_capacity

    t1 = port_capacity(CapacityInputs(if_high_speed_mbps=2, if_speed_bps=1_544_000))
    assert t1 is not None
    assert (t1.bps, t1.source) == (1_544_000, CapacitySource.IF_SPEED)
    fast = port_capacity(CapacityInputs(if_high_speed_mbps=1000, if_speed_bps=1_000_000_000))
    assert fast is not None
    assert fast.source is CapacitySource.IF_HIGH_SPEED
    no_if_speed = port_capacity(CapacityInputs(if_high_speed_mbps=2, if_speed_bps=None))
    assert no_if_speed is not None
    assert (no_if_speed.bps, no_if_speed.source) == (2_000_000, CapacitySource.IF_HIGH_SPEED)


@pytest.mark.parametrize(
    ("if_type", "if_name", "link"),
    [
        (6, "GigabitEthernet0/0/0", True),  # a port
        (117, "Gi1/0/1", True),  # gigabitEthernet
        (161, "Port-channel1", True),  # a LAG: the sum of its member links
        (6, "GigabitEthernet0/0/0.100", False),  # a subinterface of a port
        (131, "Tunnel10", False),  # IOS XE reports 100 kb/s on many tunnels
        (24, "Loopback0", False),
        (136, "Vlan100", False),
        (1, "Null0", False),
        (None, "Gi9/9", True),  # no type reported: nothing says the speed is nominal
    ],
)
def test_e17_15_only_link_speeds_are_denominators(
    if_type: int | None, if_name: str, link: bool
) -> None:
    """E.17 #15 (owner decision): a percentage needs a port's or port-channel's speed.

    Args:
        if_type: IANAifType.
        if_name: ``ifName``.
        link: Whether the reported speed is a link capacity.

    Returns:
        None

    Raises:
        None
    """
    from vakr.logic.capacity import (
        CapacityInputs,
        CapacitySource,
        port_capacity,
        reports_link_capacity,
    )

    assert reports_link_capacity(if_type, if_name) is link
    reported = CapacityInputs(if_speed_bps=100_000, link_speed=link)
    assert (port_capacity(reported) is not None) is link
    override = replace(reported, override_bps=50_000_000)
    capacity = port_capacity(override)
    assert capacity is not None  # an override always gives a percentage
    assert capacity.source is CapacitySource.OVERRIDE
