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
        CircuitRates: The rates; ``NO_CIRCUIT`` when none is stated. The
        contracted rate is the rate both ways (E.41 decision 17).

    Raises:
        None
    """
    rate = annotation.contracted_bps
    return CircuitRates(down_bps=rate, up_bps=rate) if rate else NO_CIRCUIT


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
    port = CapacityInputs(
        override_bps=interface.annotation.capacity_override_bps,
        if_high_speed_mbps=interface.if_high_speed,
        if_speed_bps=interface.if_speed,
        link_speed=reports_link_capacity(interface.if_type, interface.if_name),
    )
    return utilization_capacity(port, circuit_rates(interface.annotation))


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
    if bps is None:
        return missing(reason or "rate not available")
    value = 100.0 * bps / capacity.bps
    return Reading(percent(value), value)
