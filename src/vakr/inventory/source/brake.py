"""The brake: a plan that would stop many devices at once waits for a person (E.43 #14).

One wrong tick in hirdir stops one device. A mistake with many of them, such as
a list that was cleared, would stop polling a large part of the network. So a
plan that stops more than one device, and more than a share of hirdir's devices
that vakr polls, is not written before a person said so. The share is
``inventory.source.auto_stop_percent``.

Dependencies:
    vakr.inventory.source.plan_model: The plan.

Safety:
    Pure. It is asked inside the transaction that writes the plan, so what is
    judged is what is written.

Example:
    >>> brake(SourcePlan("hirdir", None), 10)
"""

from collections.abc import Collection
from uuid import UUID

from vakr.domain.inventory import Device
from vakr.inventory.source.plan_model import STOPS, SourceChange, SourcePlan
from vakr.inventory.source.settle import POLLED

NAMED = 5
"""Devices that the question names; the plan lists them all."""


class HeldError(Exception):
    """A plan would stop more devices than it may without a person; nothing is written.

    Attributes:
        stops: The devices that it would stop.
    """

    def __init__(self, stops: Collection[SourceChange], polled: int) -> None:
        """Say how many, and name the first.

        Args:
            stops: The changes that stop a device.
            polled: How many of hirdir's devices vakr polls now.

        Returns:
            None

        Raises:
            None
        """
        names = sorted(c.name for c in stops)
        more = f" and {len(names) - NAMED} more" if len(names) > NAMED else ""
        super().__init__(f"it would stop {len(names)} of the {polled} devices from hirdir that "
                         f"vakr polls: {', '.join(names[:NAMED])}{more}")  # fmt: skip
        self.stops = frozenset(c.record.id for c in stops)


def stopping(plan: SourcePlan) -> list[SourceChange]:
    """List the changes that end the polling of a device.

    Args:
        plan: The plan.

    Returns:
        list[SourceChange]: Those of a device that vakr polls now. One that was stopped
        before and is retired now is none of them.

    Raises:
        None
    """
    return [c for c in plan.changes if c.step in STOPS
            and isinstance(c.stored, Device) and c.stored.admin_state in POLLED]  # fmt: skip


def brake(plan: SourcePlan, percent: int, agreed: Collection[UUID] = ()) -> None:
    """Refuse a plan that stops too many devices.

    Args:
        plan: The plan.
        percent: The share of hirdir's polled devices that may stop without a person.
        agreed: The devices of which a person said that they may stop.

    Returns:
        None

    Raises:
        HeldError: If more than one device stops, and more than the share, and a person
            did not agree to each of them.
    """
    stops = stopping(plan)
    few = len(stops) <= 1 or 100 * len(stops) <= percent * plan.polled
    if not few and not {c.record.id for c in stops} <= set(agreed):
        raise HeldError(stops, plan.polled)
