"""Utilization denominators and readings for interface rows (RATE-008..010, E.17 #15, E.41).

A percentage is shown only against a known capacity, which is chosen for
each direction: the operator's override, the circuit's rate or port speed,
or the reported speed of a physical port or port-channel. A tunnel,
loopback, VLAN interface, or subinterface reports a configured or nominal
speed (IOS XE: 100 kb/s on many tunnels), so its traffic is shown without a
percentage unless a person stated a capacity (owner decision 2026-10-20).
Missing never reads as zero: the reason is shown instead.

Dependencies:
    vakr.logic.capacity, circuit_capacity: The denominator rule.
    vakr.query.text, views: Formats and readings.

Safety:
    Pure.

Example:
    >>> from vakr.logic.capacity import CapacitySource
    >>> utilization(500_000_000.0, Capacity(1_000_000_000, CapacitySource.IF_HIGH_SPEED)).text
    '50.0%'
"""

from functools import lru_cache

from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.logic.capacity import Capacity, CapacityInputs, reports_link_capacity
from vakr.logic.circuit_capacity import (
    NO_CIRCUIT,
    CircuitRates,
    DirectionalCapacity,
    utilization_capacity,
)
from vakr.query.text import bits_per_second, percent
from vakr.query.views import Reading, missing

_KEPT = 4_096
"""Sets of speeds whose capacity is kept; thousands of ports share a few (E.61 #24)."""
UNKNOWN_SPEED = "speed unknown"
NOT_A_LINK = (
    "no percentage on a logical interface; set a circuit rate or a capacity override to show one"
)


def no_capacity_reason(interface: Interface) -> str:
    """Say why an interface has no utilization denominator (RATE-010, E.17 #15).

    Args:
        interface: The interface.

    Returns:
        str: Its speed is not a link capacity (a tunnel, say), or it is unknown.

    Raises:
        None
    """
    reported = interface.if_speed or interface.if_high_speed
    if reported and not reports_link_capacity(interface.if_type, interface.if_name):
        return NOT_A_LINK
    return UNKNOWN_SPEED


def circuit_rates(annotation: InterfaceAnnotation) -> CircuitRates:
    """Read what an interface's circuit is limited to: the one place that knows its fields.

    Args:
        annotation: The interface's annotation.

    Returns:
        CircuitRates: The rates; ``NO_CIRCUIT`` when none is stated.

    Raises:
        None
    """
    a = annotation
    if a.down_bps is None and a.up_bps is None and a.port_bps is None:
        return NO_CIRCUIT
    return CircuitRates(a.down_bps, a.up_bps, a.port_bps)


def capacity_of(interface: Interface) -> DirectionalCapacity | None:
    """Choose what each direction is measured against, in RATE-008 order.

    Work it out once for each interface, never for each sample.

    Args:
        interface: The interface with its annotation and reported speeds.

    Returns:
        DirectionalCapacity | None: The denominators, or ``None`` when unknown.

    Raises:
        None
    """
    link = reports_link_capacity(interface.if_type, interface.if_name)
    return _chosen(interface.annotation.capacity_override_bps, interface.if_high_speed,
                   interface.if_speed, link, circuit_rates(interface.annotation))  # fmt: skip


@lru_cache(maxsize=_KEPT)
def _chosen(
    override_bps: int | None, high_speed_mbps: int | None, speed_bps: int | None, link: bool,
    circuit: CircuitRates,
) -> DirectionalCapacity | None:  # fmt: skip
    """Choose the denominators for a set of speeds; the answers of late are kept.

    Args:
        override_bps: The operator's capacity.
        high_speed_mbps: ``ifHighSpeed``.
        speed_bps: ``ifSpeed``.
        link: Whether the reported speeds are the link's capacity.
        circuit: What the circuit is limited to.

    Returns:
        DirectionalCapacity | None: The denominators, or ``None`` when unknown.

    Raises:
        ValueError: If a speed is negative.
    """
    port = CapacityInputs(override_bps, high_speed_mbps, speed_bps, link)
    return utilization_capacity(port, circuit)


def capacity_reading(capacity: Capacity | None, no_capacity: str) -> Reading:
    """Return a capacity with its source, as rows show it (RATE-008).

    Args:
        capacity: One direction's capacity, if known.
        no_capacity: Why there is none, when there is none.

    Returns:
        Reading: Such as ``"1.00 Gb/s (ifHighSpeed)"``, or "—" with the reason.

    Raises:
        None
    """
    if capacity is None:
        return missing(no_capacity)
    return Reading(f"{bits_per_second(capacity.bps)} ({capacity.label})", capacity.bps)


def use_percent(bps: float | None, capacity: Capacity | None) -> float | None:
    """Return a rate as percent of a capacity (RATE-010).

    Args:
        bps: The rate, if derivable.
        capacity: The capacity in the same direction, if known.

    Returns:
        float | None: The percentage; ``None`` without both, never 0.

    Raises:
        None
    """
    return None if bps is None or capacity is None else 100.0 * bps / capacity.bps


def utilization(
    bps: float | None, capacity: Capacity | None, reason: str = "", no_capacity: str = UNKNOWN_SPEED
) -> Reading:
    """Return a utilization reading; unavailable without both a rate and a capacity.

    Args:
        bps: The rate, if derivable.
        capacity: The capacity in the same direction, if known.
        reason: Why the rate is missing, when it is.
        no_capacity: Why there is no denominator, when there is none.

    Returns:
        Reading: Percent of capacity, or "—" with the reason.

    Raises:
        None
    """
    if capacity is None:
        return missing(no_capacity)
    value = use_percent(bps, capacity)
    if value is None:
        return missing(reason or "rate not available")
    return Reading(percent(value), value)
