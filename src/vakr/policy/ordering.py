r"""Display order of interfaces on device pages and in the TUI (LIFE-007).

Operators open a device to look at its uplinks and WAN circuits, so those
come first, by rank: High priority, then Primary that is sticky or a WAN
circuit, then other Primary, then the rest (META-011, E.42 #4). Within a
rank sticky comes first, then WAN circuits, then a lower display rank, and
unranked interfaces follow; ties use natural interface order, in which
``GigabitEthernet0/0/2`` sorts before ``GigabitEthernet0/0/10`` because the
numbers compare as numbers, not text.

Dependencies:
    re: Splits interface names into text and number runs.
    vakr.domain.interest: The rank of a tier.
    vakr.policy.trace: The effective sticky, WAN, and interest values.

Safety:
    Pure; ordering never changes what is collected.

Example:
    >>> natural_key("Gi0/0/2") < natural_key("Gi0/0/10")
    True
"""

import re
from collections.abc import Iterable

from vakr.domain.interest import interest_rank
from vakr.policy.facts import InterfaceFacts
from vakr.policy.trace import Decision

_RUNS = re.compile(r"(\d+)")

type NaturalKey = tuple[tuple[int, int, str], ...]
type DisplayKey = tuple[int, bool, bool, int, int, NaturalKey, int, str]


def natural_key(name: str) -> NaturalKey:
    """Sort key that compares the digit runs in a name as numbers.

    Args:
        name: Interface name such as ``TenGigabitEthernet1/1/1``.

    Returns:
        NaturalKey: One ``(kind, number, text)`` entry per run; text compares
        case-insensitively.

    Raises:
        None
    """
    return tuple(
        (1, int(run), "") if run.isdigit() else (0, 0, run.casefold())
        for run in _RUNS.split(name)
        if run
    )


def display_key(facts: InterfaceFacts, decision: Decision) -> DisplayKey:
    """Sort key for one interface on its device page.

    Args:
        facts: The interface.
        decision: Its effective policy decision.

    Returns:
        DisplayKey: The rank of its tier, sticky, WAN circuit, then display rank
        (unranked last), natural ``ifName`` order, ``ifIndex``, and device.

    Raises:
        None
    """
    rank = facts.annotations.display_rank
    return (
        interest_rank(decision.interest, pinned=decision.sticky or decision.wan_circuit),
        not decision.sticky,
        not decision.wan_circuit,
        0 if rank is not None else 1,
        rank or 0,
        natural_key(facts.if_name or ""),
        facts.if_index or 0,
        facts.device_name,
    )


def display_order(
    items: Iterable[tuple[InterfaceFacts, Decision]],
) -> list[tuple[InterfaceFacts, Decision]]:
    """Order interfaces for a device page or TUI detail view.

    Args:
        items: Interfaces with their decisions.

    Returns:
        list[tuple[InterfaceFacts, Decision]]: The same pairs in display order.

    Raises:
        None
    """
    return sorted(items, key=lambda item: display_key(*item))
