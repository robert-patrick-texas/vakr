"""What a port can carry, and its line rate (RATE-008..010).

``port_capacity`` is the operator's capacity override, else the reported
speed. The collector flags a sample above it (RATE-009), and the flag is
stored for good. A view measures utilization against the same capacity,
unless the port has a circuit: ``vakr.logic.circuit_capacity``. A circuit
may burst above its rate, and its rate does not slow the port's counters,
so nothing here takes one (E.41 decision 14). Each result names its source
so the UI can label it. With no capacity, utilization is unavailable rather
than guessed (RATE-010).

``ifSpeed`` is a Gauge32: on links faster than about 4.29 Gb/s it is pinned
at 4,294,967,295 and only ``ifHighSpeed`` is meaningful (RFC 2863), so a
saturated ``ifSpeed`` is never used as a denominator. Zero means the agent
does not know the speed, so it counts as missing.

Reported speeds are a denominator only where they are a link's capacity:
physical ports and port-channels (whose speed is the sum of their member
links). A tunnel's, loopback's, VLAN interface's, or subinterface's
``ifSpeed`` is a configured or nominal number (IOS XE reports 100 kb/s for
many tunnels), so there only a stated capacity is used, and without one
traffic is shown without a percentage (owner decision 2026-10-20, Appendix
E.17 #15).

Line rate is a separate question: the fastest the hardware can count, used
to judge 32-bit counter wraps (E.4). It is the largest of the override and
the reported speeds.

Dependencies:
    dataclasses, enum: Immutable inputs and results.

Safety:
    Pure. Missing or zero speeds yield ``None``, never a default capacity.

Example:
    >>> port = CapacityInputs(if_high_speed_mbps=1000, if_speed_bps=IF_SPEED_MAX)
    >>> port_capacity(port).label, line_rate_bps(port)
    ('ifHighSpeed', 4294967295)
"""

from dataclasses import dataclass
from enum import StrEnum

IF_SPEED_MAX = 2**32 - 1  # Gauge32 ceiling; ifSpeed reads this on faster links
PORT_TYPES = frozenset({6, 7, 18, 19, 22, 30, 39, 62, 69, 71, 117})
"""IANAifType values of physical ports: Ethernet, DS1/E1/DS3, serial, SONET, Wi-Fi."""
LAG_TYPE = 161  # ieee8023adLag: a port-channel, whose speed is its members' sum
PRECISE_BELOW_MBPS = 20  # below this, ifSpeed (bit/s) is more precise than ifHighSpeed
BPS_PER_MBPS = 1_000_000


class CapacitySource(StrEnum):
    """Which configured or reported value is the utilization denominator (RATE-008)."""

    OVERRIDE = "override"
    CIRCUIT_RATE = "circuit_rate"
    CIRCUIT_PORT_SPEED = "circuit_port_speed"
    IF_HIGH_SPEED = "if_high_speed"
    IF_SPEED = "if_speed"


DENOMINATOR_LABELS = {
    CapacitySource.OVERRIDE: "capacity override",
    CapacitySource.CIRCUIT_RATE: "circuit rate",
    CapacitySource.CIRCUIT_PORT_SPEED: "circuit port speed",
    CapacitySource.IF_HIGH_SPEED: "ifHighSpeed",
    CapacitySource.IF_SPEED: "ifSpeed",
}
"""Operator-facing names for each denominator, for UI labels (RATE-008)."""


def refuse_negative(*values: int | None) -> None:
    """Reject negative rates, which no agent or person can mean.

    Args:
        *values: Rates; None means not known.

    Returns:
        None

    Raises:
        ValueError: If any rate is negative.
    """
    if any(v is not None and v < 0 for v in values):
        raise ValueError("capacity values must not be negative")


@dataclass(frozen=True, slots=True)
class CapacityInputs:
    """What is known about what a port can carry; None means not known.

    It has no field for a circuit's rate, on purpose (E.41 decision 14).

    Attributes:
        override_bps: Operator-set capacity in bits per second.
        if_high_speed_mbps: ``ifHighSpeed`` as reported, in Mb/s.
        if_speed_bps: ``ifSpeed`` as reported, in b/s.
        link_speed: True when the reported speeds are the link's capacity
            (``reports_link_capacity``); False makes them no denominator.
    """

    override_bps: int | None = None
    if_high_speed_mbps: int | None = None
    if_speed_bps: int | None = None
    link_speed: bool = True

    def __post_init__(self) -> None:
        """Reject negative rates, which no agent or config can mean.

        Args:
            None

        Returns:
            None

        Raises:
            ValueError: If any rate is negative.
        """
        refuse_negative(self.override_bps, self.if_high_speed_mbps, self.if_speed_bps)


NO_CAPACITY = CapacityInputs()


@dataclass(frozen=True, slots=True)
class Capacity:
    """The denominator chosen for utilization.

    Attributes:
        bps: Capacity in bits per second; always positive.
        source: Where it came from.
    """

    bps: int
    source: CapacitySource

    @property
    def label(self) -> str:
        """Return the operator-facing name of the denominator.

        Args:
            None

        Returns:
            str: For example ``"ifHighSpeed"``.

        Raises:
            None
        """
        return DENOMINATOR_LABELS[self.source]


def _known(value: int | None) -> int | None:
    """Treat zero as unknown, as agents report 0 when they do not know.

    Args:
        value: A reported or configured rate.

    Returns:
        int | None: The value if positive, else None.

    Raises:
        None
    """
    return value if value else None


def port_capacity(inputs: CapacityInputs) -> Capacity | None:
    """Return what the port can carry: the override, else the reported speed (RATE-009).

    Args:
        inputs: What is known about the interface.

    Returns:
        Capacity | None: The first usable source, or None when the port's
        capacity is unknown (RATE-010).

    Raises:
        None
    """
    reported = inputs.link_speed
    high_speed = _known(inputs.if_high_speed_mbps) if reported else None
    if_speed = _known(inputs.if_speed_bps) if reported else None
    # ifHighSpeed counts whole Mb/s, so a 1.544 Mb/s T1 reads 1 or 2. Below
    # PRECISE_BELOW_MBPS an unsaturated ifSpeed is the exact rate and wins:
    # this is the "normalised" ifHighSpeed of RATE-008 (Appendix E.17).
    if high_speed and high_speed < PRECISE_BELOW_MBPS and if_speed and if_speed != IF_SPEED_MAX:
        high_speed = None
    candidates = (
        (_known(inputs.override_bps), CapacitySource.OVERRIDE),
        (high_speed * BPS_PER_MBPS if high_speed else None, CapacitySource.IF_HIGH_SPEED),
        (if_speed if if_speed != IF_SPEED_MAX else None, CapacitySource.IF_SPEED),
    )
    for bps, source in candidates:
        if bps:
            return Capacity(bps, source)
    return None


def reports_link_capacity(if_type: int | None, if_name: str | None) -> bool:
    """Whether an interface's reported speed is its link capacity (E.17 #15).

    Args:
        if_type: IANAifType number, if reported.
        if_name: ``ifName``; a dot marks a subinterface of a port.

    Returns:
        bool: True for a physical port that is not a subinterface, for a
        port-channel, and when the agent reported no type (nothing says the
        speed is nominal); False for every other type.

    Raises:
        None
    """
    if if_type is None or if_type == LAG_TYPE:
        return True
    return if_type in PORT_TYPES and not (if_name and "." in if_name)


def line_rate_bps(inputs: CapacityInputs) -> int | None:
    """Return the fastest rate the counters can move at, for 32-bit wrap checks.

    A saturated ``ifSpeed`` still counts, as a lower bound: it can only make
    the wrap window shorter, which is the safe direction.

    Args:
        inputs: What is known about the interface.

    Returns:
        int | None: The largest of the override, ``ifHighSpeed`` (normalised),
        and ``ifSpeed``, or None when none is known.

    Raises:
        None
    """
    high_speed = _known(inputs.if_high_speed_mbps)
    rates = (
        _known(inputs.override_bps),
        high_speed * BPS_PER_MBPS if high_speed else None,
        _known(inputs.if_speed_bps),
    )
    return max((r for r in rates if r), default=None)
