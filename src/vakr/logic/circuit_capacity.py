"""What a view measures utilization against, in each direction (RATE-008, E.41 decision 13).

A carrier limits a circuit below the port's speed, often to a different rate
each way. So a view measures each direction against the first of: the
operator's capacity override, the circuit's rate in that direction, the
circuit's port speed, and the reported speed where E.17 #15 allows it.

The rates are named as the interface sees them: traffic downloads into an
interface (inbound) and uploads from it (outbound). When only one rate is
stated, it applies in both directions.

Only views use this module. The collector judges a sample by what the port
can carry (``vakr.logic.capacity``): a circuit may burst above its rate, and
the flag it would set is stored with the sample for good (E.41 decision 14).

Dependencies:
    vakr.logic.capacity: The port's capacity, and the sources.

Safety:
    Pure. An unknown capacity is ``None``, never a guess (RATE-010).

Example:
    >>> port = CapacityInputs(if_high_speed_mbps=1000)
    >>> found = utilization_capacity(port, CircuitRates(100_000_000, 20_000_000))
    >>> found.inbound.bps, found.outbound.bps, found.inbound.label
    (100000000, 20000000, 'circuit rate')
"""

from dataclasses import dataclass

from vakr.logic.capacity import (
    Capacity,
    CapacityInputs,
    CapacitySource,
    port_capacity,
    refuse_negative,
)


@dataclass(frozen=True, slots=True)
class CircuitRates:
    """What a circuit is limited to; None means not stated (E.41).

    Attributes:
        down_bps: Download rate, for inbound traffic, in bits per second.
        up_bps: Upload rate, for outbound traffic, in bits per second.
        port_bps: The circuit's port speed in bits per second.
    """

    down_bps: int | None = None
    up_bps: int | None = None
    port_bps: int | None = None

    def __post_init__(self) -> None:
        """Reject negative rates, which no person can mean.

        Args:
            None

        Returns:
            None

        Raises:
            ValueError: If a rate is negative.
        """
        refuse_negative(self.down_bps, self.up_bps, self.port_bps)


NO_CIRCUIT = CircuitRates()


@dataclass(frozen=True, slots=True)
class DirectionalCapacity:
    """What a view measures each direction against (RATE-008).

    Both directions are known, or neither is: one rate covers both, and so
    does every other source.

    Attributes:
        inbound: Capacity for inbound traffic.
        outbound: Capacity for outbound traffic.
    """

    inbound: Capacity
    outbound: Capacity


def utilization_capacity(port: CapacityInputs, circuit: CircuitRates) -> DirectionalCapacity | None:
    """Choose what a view measures each direction against (RATE-008, E.41 decision 13).

    Args:
        port: What is known about the port.
        circuit: What its circuit is limited to; ``NO_CIRCUIT`` for none.

    Returns:
        DirectionalCapacity | None: For each direction the first of the
        override, the circuit's rate, the circuit's port speed, and the
        reported speed; None when there is none of them.

    Raises:
        None
    """
    own = port_capacity(port)
    if own is None or own.source is not CapacitySource.OVERRIDE:
        down, up = circuit.down_bps or circuit.up_bps, circuit.up_bps or circuit.down_bps
        if down and up:
            return DirectionalCapacity(
                Capacity(down, CapacitySource.CIRCUIT_RATE),
                Capacity(up, CapacitySource.CIRCUIT_RATE),
            )
        if circuit.port_bps:
            own = Capacity(circuit.port_bps, CapacitySource.CIRCUIT_PORT_SPEED)
    return None if own is None else DirectionalCapacity(own, own)
