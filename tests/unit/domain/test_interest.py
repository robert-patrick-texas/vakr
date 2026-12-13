"""The three tiers of interfaces: which one counts, its rank, and what a filter finds (E.42).

Dependencies:
    pytest; vakr.domain.interest.

Example:
    $ uv run pytest tests/unit/domain/test_interest.py
"""

import pytest

from tests.contract import contract_samples as s
from vakr.domain.enums import InterestClass
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, new_id
from vakr.domain.interest import FromDescription, interest_found, interest_rank
from vakr.domain.interfaces import InterfaceAnnotation

HIGH, PRIMARY, OTHER = InterestClass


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
    with pytest.raises(ValidationError, match="never gives high priority"):
        FromDescription(HIGH)


def test_life_t03_the_four_ranks() -> None:
    """E.42 #4: High priority 1; Primary 2 when sticky or WAN, else 3; Other 4 in any case.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ranks = {(t, p): interest_rank(t, pinned=p) for t in InterestClass for p in (True, False)}
    assert ranks == {(HIGH, True): 1, (HIGH, False): 1, (PRIMARY, True): 2, (PRIMARY, False): 3,
                     (OTHER, True): 4, (OTHER, False): 4}  # fmt: skip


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
    assert found == {None: [HIGH, PRIMARY, OTHER], HIGH: [HIGH], PRIMARY: [HIGH, PRIMARY],
                     OTHER: [OTHER]}  # fmt: skip
