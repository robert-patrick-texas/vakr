"""The target guardrails: one rule for the inventory and each poll (SEC-015, NETSEC-001, E.51).

Loopback is refused unless ``security.allow_loopback_targets`` is true; the
allow and deny lists still apply when it is. An IPv4-mapped loopback is
loopback. The configuration builds the same policy for every reader.

Dependencies:
    pytest; vakr.domain.targets; vakr.config.targets.

Example:
    $ uv run pytest tests/unit/domain/test_domain_targets.py
"""

import pytest

from vakr.config.loader import EffectiveConfig
from vakr.config.targets import target_policy
from vakr.domain.targets import DEFAULT_DENIED, LOOPBACK_KEY, TargetPolicy, target_problem

DEFAULT = TargetPolicy.parse([], list(DEFAULT_DENIED))
LAB = TargetPolicy.parse([], list(DEFAULT_DENIED), allow_loopback=True)


@pytest.mark.parametrize("address", ["127.0.0.1", "127.8.9.10", "::1", "::ffff:127.0.0.1"])
def test_sec015_loopback_is_refused_by_default_and_named(address: str) -> None:
    """SEC-015, NETSEC-001: a loopback target is refused, and the message names the setting.

    Args:
        address: A loopback address, an IPv4-mapped one too.

    Returns:
        None

    Raises:
        None
    """
    assert target_problem(address, DEFAULT) == (
        f"is a loopback address; {LOOPBACK_KEY} = true allows it"
    )
    assert target_problem(address, LAB) is None


def test_sec015_allowing_loopback_keeps_the_lists_and_the_fixed_rules() -> None:
    """SEC-015: the setting lifts only the loopback refusal; the lists and fixed rules stay.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    narrow = TargetPolicy.parse(["192.0.2.0/24"], ["127.0.0.2/32"], allow_loopback=True)
    assert target_problem("127.0.0.2", narrow) == (
        "is denied by security.denied_target_addresses (127.0.0.2/32)"
    )
    assert target_problem("127.0.0.1", narrow) == (
        "is outside every network in security.allowed_target_cidrs"
    )
    assert target_problem("192.0.2.7", narrow) is None
    assert target_problem("::", LAB) == "is an unspecified address, never a poll target"
    assert target_problem("core-1.example.net", DEFAULT) is None  # checked once resolved


def test_sec015_the_configuration_builds_one_policy_for_every_reader() -> None:
    """SEC-015, E.51: the default refuses loopback; the setting allows it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert target_policy(EffectiveConfig({})) == DEFAULT
    allowed = EffectiveConfig({"security": {"allow_loopback_targets": True}})
    assert target_policy(allowed) == LAB
