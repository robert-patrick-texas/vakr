"""Which collector polls a device, and how: On, Ping only or Off (MPOS-009, ADR-042).

On many networks only one collector can reach a device, and that is no
fault. So a person chooses for each device and each collector. A device
that says nothing of a collector is On there, so a new collector and an
update change nothing.

A choice keeps the modes before it, because a graph shows who read the device at each time
(E.87 #4).

A choice names the collector by its own ID. It stays right when the
collector gets another name and when the two nodes swap their roles.

Dependencies:
    vakr.domain.checks, timestamps: Shared invariant checks.
    vakr.domain.enums: The device's state, and how it is polled.

Safety:
    Pure; frozen records.

Example:
    >>> from datetime import UTC, datetime
    >>> from vakr.domain.ids import CollectorId, new_id
    >>> west, noon = new_id(CollectorId), datetime(2026, 1, 5, 12, tzinfo=UTC)
    >>> chosen((), west, CollectorMode.ON, noon)
    ()
    >>> [c.mode.value for c in chosen((), west, CollectorMode.OFF, noon)]
    ['off']
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from vakr.domain.checks import require_enum, require_uuid
from vakr.domain.enums import AdminState, ReachabilityStrategy, strategy_in_force
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId
from vakr.domain.timestamps import require_utc

MODES_BEFORE = 10
"""How many earlier modes a choice keeps (E.83)."""


class CollectorMode(StrEnum):
    """What one collector asks of one device."""

    ON = "on"
    """Ping and SNMP."""
    PING = "ping"
    """Ping only: no SNMP and no discovery."""
    OFF = "off"
    """Nothing is sent."""


@dataclass(frozen=True, slots=True)
class CollectorChoice:
    """What a person chose for one collector of a device.

    Attributes:
        collector: The collector, by its own ID.
        mode: On, Ping only or Off.
        since: When this mode was chosen (UTC). The reports expect polls by it from then on.
        before: The modes before it, each with the time at which it was chosen: the newest first,
            and ``MODES_BEFORE`` at most.
    """

    collector: CollectorId
    mode: CollectorMode
    since: datetime
    before: tuple[tuple[CollectorMode, datetime], ...] = ()

    def __post_init__(self) -> None:
        """Validate the choice.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.collector, "collector")
        if not isinstance(self.before, tuple) or len(self.before) > MODES_BEFORE:
            raise ValidationError(f"before must be at most {MODES_BEFORE} modes", field="before")
        for mode, since in self.modes:
            require_enum(mode, CollectorMode, "mode")
            require_utc(since, "since")

    @property
    def modes(self) -> tuple[tuple[CollectorMode, datetime], ...]:
        """Return every mode that is known, each with the time at which it was chosen.

        Args:
            None

        Returns:
            tuple[tuple[CollectorMode, datetime], ...]: The newest first.

        Raises:
            None
        """
        return ((self.mode, self.since), *self.before)

    def mode_then(self, at: datetime) -> CollectorMode:
        """Return the mode that held at a time.

        Nothing is known from before the oldest mode that is kept. The collector is then taken to
        have been On before one of Ping only or Off, and Off before one of On.

        Args:
            at: The time (UTC).

        Returns:
            CollectorMode: The mode.

        Raises:
            None
        """
        oldest = self.modes[-1][0]
        unknown = CollectorMode.OFF if oldest is CollectorMode.ON else CollectorMode.ON
        return next((mode for mode, since in self.modes if since <= at), unknown)


def strategy_at(
    mode: CollectorMode, state: AdminState, strategy: ReachabilityStrategy
) -> ReachabilityStrategy:
    """Return the reachability strategy with which one collector polls a device.

    Args:
        mode: What a person chose for that collector.
        state: The device's state that counts.
        strategy: The device's own strategy, or the configured default.

    Returns:
        ReachabilityStrategy: ``icmp_only`` for Ping only, whatever the device's own; else the
        one in force for the device (``strategy_in_force``).

    Raises:
        None
    """
    if mode is CollectorMode.PING:
        return ReachabilityStrategy.ICMP_ONLY
    return strategy_in_force(state, strategy)


def without(
    choices: tuple[CollectorChoice, ...], collectors: Collection[CollectorId]
) -> tuple[CollectorChoice, ...]:
    """Return a device's choices without those for some collectors.

    Args:
        choices: The choices.
        collectors: The collectors, such as the retired ones, whose choices wait (MPOS-012).

    Returns:
        tuple[CollectorChoice, ...]: The others.

    Raises:
        None
    """
    return tuple(c for c in choices if c.collector not in collectors)


def chosen(
    choices: tuple[CollectorChoice, ...], collector: CollectorId, mode: CollectorMode, at: datetime
) -> tuple[CollectorChoice, ...]:
    """Return a device's choices with one collector's mode changed, and every other as it was.

    The mode that holds already keeps its time. An On that follows another mode is kept with
    its own time, because the reports count the polls of that collector from then on. The mode
    that it replaces goes to the modes before it.

    Args:
        choices: The device's choices.
        collector: The collector to change.
        mode: Its new mode.
        at: When it was chosen (UTC).

    Returns:
        tuple[CollectorChoice, ...]: The choices by collector ID; ``choices`` itself when the
        mode holds already.

    Raises:
        ValidationError: If a value breaks its rule.
    """
    held = next((c for c in choices if c.collector == collector), None)
    if mode is (CollectorMode.ON if held is None else held.mode):
        return choices
    others = (c for c in choices if c.collector != collector)
    before = () if held is None else held.modes[:MODES_BEFORE]
    return tuple(sorted((*others, CollectorChoice(collector, mode, at, before)),
                        key=lambda c: c.collector.int))  # fmt: skip
