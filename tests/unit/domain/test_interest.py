"""The four tiers of interfaces: which one counts, its rank, and what a filter finds (E.42, E.45).

Dependencies:
    pytest; vakr.domain.interest.

Example:
    $ uv run pytest tests/unit/domain/test_interest.py
"""

from typing import Any

import pytest

from tests.contract import contract_samples as s
from vakr.domain.enums import InterestClass
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, new_id
from vakr.domain.interest import (
    FromDescription,
    effective_interest,
    interest_found,
    interest_listed,
    interest_rank,
    on_wan_page,
)
from vakr.domain.interfaces import InterfaceAnnotation

HIGH, PRIMARY, OTHER, IGNORED = InterestClass


@pytest.mark.parametrize(
    ("mark", "keyword", "counts"),
    [
        (None, None, OTHER),
        (None, PRIMARY, PRIMARY),
        (None, OTHER, OTHER),
        (HIGH, None, HIGH),
        (HIGH, OTHER, HIGH),
        (PRIMARY, OTHER, PRIMARY),
        (OTHER, PRIMARY, OTHER),  # a person says no to a keyword
        (IGNORED, PRIMARY, IGNORED),  # only a mark ignores (E.45 #17)
    ],
)
def test_meta012_the_mark_counts_then_the_keyword_then_other(
    mark: InterestClass | None, keyword: InterestClass | None, counts: InterestClass
) -> None:
    """META-011, META-012, E.42 #2: the precedence, on a whole interface.

    Args:
        mark: What a person or the file set.
        keyword: What a description keyword gives.
        counts: The tier that counts.

    Returns:
        None

    Raises:
        None
    """
    iface = s.interface(new_id(DeviceId), annotation=InterfaceAnnotation(interest=mark),
                        from_description=FromDescription(keyword))  # fmt: skip
    assert iface.interest is counts


def test_a_keyword_never_gives_high_priority() -> None:
    """E.42 #3: the record itself refuses it, whatever a configuration says.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError, match="never gives high"):
        FromDescription(HIGH)
    assert FromDescription(IGNORED).interest is IGNORED  # E.48 replaces E.45 #17


def test_meta012_a_keyword_ignores_unless_marked_or_a_circuit() -> None:
    """E.48 #21: a mark wins over Ignored; a circuit is never ignored; Ignored leaves the WAN page.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert effective_interest(None, IGNORED) is IGNORED
    assert effective_interest(PRIMARY, IGNORED) is PRIMARY
    assert effective_interest(None, IGNORED, circuit=True) is OTHER
    assert on_wan_page(False, False, FromDescription(is_wan_circuit=True))
    assert not on_wan_page(False, True, FromDescription(is_wan_circuit=True))
    assert on_wan_page(True, False, FromDescription())
    both = FromDescription(IGNORED, is_wan_circuit=True)
    assert not on_wan_page(False, False, both, ignored=True)
    assert on_wan_page(True, False, both, ignored=False)


def test_life_t03_the_five_ranks() -> None:
    """E.42 #4, E.45 #18: High 1; Primary 2 when sticky or WAN, else 3; Other 4; Ignored 5.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ranks = {(t, p): interest_rank(t, pinned=p) for t in InterestClass for p in (True, False)}
    assert ranks == {(HIGH, True): 1, (HIGH, False): 1, (PRIMARY, True): 2, (PRIMARY, False): 3,
                     (OTHER, True): 4, (OTHER, False): 4, (IGNORED, True): 5,
                     (IGNORED, False): 5}  # fmt: skip


def test_ui017_a_filter_finds_what_the_pages_show() -> None:
    """E.42 #5: Primary finds High priority too, as the device's Primary table does.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = {w: [t for t in InterestClass if interest_found(w, t)] for w in (None, *InterestClass)}
    assert found == {None: [HIGH, PRIMARY, OTHER, IGNORED], HIGH: [HIGH],
                     PRIMARY: [HIGH, PRIMARY], OTHER: [OTHER], IGNORED: [IGNORED]}  # fmt: skip


def test_meta011_lists_show_ignored_only_when_asked() -> None:
    """META-011, E.45 #18: no list, ranking or graph shows Ignored unless it asks for it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    shown = {w: [t for t in InterestClass if interest_listed(w, t)] for w in (None, *InterestClass)}
    assert shown == {None: [HIGH, PRIMARY, OTHER], HIGH: [HIGH], PRIMARY: [HIGH, PRIMARY],
                     OTHER: [OTHER], IGNORED: [IGNORED]}  # fmt: skip


@pytest.mark.parametrize(
    "circuit",
    [{"is_wan_circuit": True}, {"carrier": "Example Carrier"}, {"down_bps": 100_000_000},
     {"enterprise_circuit_id": "ENT-0001"}],
)  # fmt: skip
def test_meta011_an_interface_with_a_circuit_is_never_ignored(circuit: dict[str, Any]) -> None:
    """META-011, E.45 #19: the record itself refuses it, whatever way the change came in.

    Args:
        circuit: One field that says the interface carries a circuit.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError, match="carries a circuit, so it can't be ignored"):
        InterfaceAnnotation(interest=IGNORED, **circuit)
    assert InterfaceAnnotation(interest=OTHER, **circuit).carries_circuit
    assert not InterfaceAnnotation(interest=IGNORED, sticky=True).carries_circuit


@pytest.mark.parametrize(
    ("mark", "keyword", "rule", "counts"),
    [
        (None, None, None, OTHER),  # the default
        (None, None, HIGH, HIGH),  # a rule, when nothing above it speaks
        (None, None, PRIMARY, PRIMARY),
        (None, None, OTHER, OTHER),
        (None, PRIMARY, HIGH, PRIMARY),  # a keyword outranks a rule
        (None, OTHER, HIGH, OTHER),
        (OTHER, PRIMARY, HIGH, OTHER),  # a mark outranks both
        (HIGH, OTHER, OTHER, HIGH),
        (None, IGNORED, HIGH, IGNORED),  # Ignored is still the strictest
        (IGNORED, None, HIGH, IGNORED),
        (None, None, IGNORED, OTHER),  # a rule never ignores (E.48 #20)
    ],
)
def test_meta012_e52_the_mark_then_the_keyword_then_the_rule_then_other(
    mark: InterestClass | None,
    keyword: InterestClass | None,
    rule: InterestClass | None,
    counts: InterestClass,
) -> None:
    """META-012, E.52: the four sources in order, for each tier, on a whole interface.

    Args:
        mark: What a person or the file set.
        keyword: What a description keyword gives.
        rule: What the highest-precedence matching policy rule gives.
        counts: The tier that counts.

    Returns:
        None

    Raises:
        None
    """
    assert effective_interest(mark, keyword, rule) is counts
    if rule is not IGNORED:
        said, marked = FromDescription(keyword), InterfaceAnnotation(interest=mark)
        iface = s.interface(new_id(DeviceId), annotation=marked, from_description=said,
                            rule_interest=rule)  # fmt: skip
        assert iface.interest is counts


def test_e52_a_circuit_keeps_a_rule_s_tier_under_a_keyword_s_ignored() -> None:
    """E.48 #21, E.52: a keyword never ignores a circuit; the rule's tier counts then.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert effective_interest(None, IGNORED, PRIMARY, circuit=True) is PRIMARY
    assert effective_interest(None, IGNORED, PRIMARY) is IGNORED
