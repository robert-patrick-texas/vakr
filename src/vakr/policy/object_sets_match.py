"""Which object sets a device takes, and why (ADR-038, POLICY-004, POLICY-005, POLICY-006).

A device takes a set when one of the set's match tables matches its facts,
or when the set has none. The sets add up. A policy rule leaves a set out of
the devices it matches with ``object_sets_exclude``; such a rule is tested on
the device's facts alone. A device takes at most ``MAX_SETS_PER_DEVICE``
sets, in load order. Every choice keeps its condition checks, so
``vakr policy explain`` shows why a set is or is not read.

Dependencies:
    vakr.policy.engine: The one condition test the rules use.
    vakr.policy.object_sets_file: The compiled sets.

Safety:
    Pure: the same facts, sets and rules give the same choices.

Example:
    >>> from vakr.policy.object_sets_file import packaged_sets
    >>> from vakr.policy.rules import Policy
    >>> [c.name for c in choose_sets(InterfaceFacts("sw1"), packaged_sets(), Policy()) if c.taken]
    ['entity-physical']
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from vakr.domain.object_sets import MAX_SETS_PER_DEVICE
from vakr.policy.engine import check_condition
from vakr.policy.facts import InterfaceFacts
from vakr.policy.object_sets_file import SetRule
from vakr.policy.rules import Policy
from vakr.policy.trace import ConditionCheck


class ChoiceReason(StrEnum):
    """Why a device takes a set or not."""

    EVERY_DEVICE = "every_device"
    MATCHED = "matched"
    NO_MATCH = "no_match"
    LEFT_OUT = "left_out"
    OVER_LIMIT = "over_limit"


@dataclass(frozen=True, slots=True)
class SetChoice:
    """Whether a device takes one set, and why.

    Attributes:
        name: The set.
        taken: Whether the device takes it.
        reason: Why.
        table: The match table that matched (0-based), or ``None``.
        checks: Each match table's condition checks, in order.
        rule: The policy rule that left it out, or ``None``.
    """

    name: str
    taken: bool
    reason: ChoiceReason
    table: int | None = None
    checks: tuple[tuple[ConditionCheck, ...], ...] = ()
    rule: str | None = None


def device_facts(facts: InterfaceFacts) -> InterfaceFacts:
    """Keep only the facts of the device, which a set and its rules match on.

    Args:
        facts: Facts of an interface, or of a device.

    Returns:
        InterfaceFacts: The device's name, address, site, tags, groups and hardware.

    Raises:
        None
    """
    return InterfaceFacts(
        facts.device_name, facts.device_address, facts.site, facts.device_tags,
        facts.device_groups, hardware=facts.hardware,
    )  # fmt: skip


def left_out(facts: InterfaceFacts, policy: Policy) -> dict[str, str]:
    """Return the sets that policy rules leave out of a device.

    Args:
        facts: The device's facts.
        policy: The collection rules.

    Returns:
        dict[str, str]: Set name to the first rule, in precedence order, that
        leaves it out.

    Raises:
        None
    """
    found: dict[str, str] = {}
    for rule in sorted(policy.rules, key=lambda r: r.precedence):
        if rule.object_sets_exclude and all(
            check_condition(c, facts, ()).matched for c in rule.conditions
        ):
            for name in rule.object_sets_exclude:
                found.setdefault(name, rule.name)
    return found


def choose_sets(
    facts: InterfaceFacts, rules: Sequence[SetRule], policy: Policy
) -> tuple[SetChoice, ...]:
    """Decide which sets a device takes.

    Args:
        facts: The device's facts; interface facts are ignored.
        rules: The sets, in load order.
        policy: The collection rules, for ``object_sets_exclude``.

    Returns:
        tuple[SetChoice, ...]: One choice for each set, in the same order.

    Raises:
        None
    """
    facts = device_facts(facts)
    out, taken, excluded = [], 0, left_out(facts, policy)
    for rule in rules:
        name = rule.object_set.name
        checks = tuple(tuple(check_condition(c, facts, ()) for c in t) for t in rule.tables)
        hit = next((i for i, t in enumerate(checks) if all(c.matched for c in t)), None)
        if checks and hit is None:
            choice = SetChoice(name, False, ChoiceReason.NO_MATCH, None, checks)
        elif name in excluded:
            choice = SetChoice(name, False, ChoiceReason.LEFT_OUT, hit, checks, excluded[name])
        elif taken >= MAX_SETS_PER_DEVICE:
            choice = SetChoice(name, False, ChoiceReason.OVER_LIMIT, hit, checks)
        else:
            taken += 1
            why = ChoiceReason.MATCHED if checks else ChoiceReason.EVERY_DEVICE
            choice = SetChoice(name, True, why, hit, checks)
        out.append(choice)
    return tuple(out)
