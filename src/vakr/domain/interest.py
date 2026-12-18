"""The four tiers of interfaces: High priority, Primary, Other, Ignored (META-011, E.42, E.45).

Operators look at some interfaces every day and at others once a year. The
tier says which: ``high`` for the few on the High-priority page, ``primary``
for the uplinks and transit of a device, ``secondary`` for the rest, and
``ignored`` for those vakr need not poll. A mark by a person or
``inventory.toml`` decides first, then a keyword in the interface's
description, else the interface is Other. Only a mark ignores an interface.

Dependencies:
    vakr.domain.checks, enums, errors: Invariant checks and the three values.

Safety:
    Pure. Of the four tiers, only Ignored changes what is collected: nothing (E.45 #17).

Example:
    >>> effective_interest(None, FromDescription(InterestClass.PRIMARY)).value
    'primary'
    >>> effective_interest(InterestClass.SECONDARY, FromDescription(InterestClass.PRIMARY)).value
    'secondary'
"""

from dataclasses import dataclass

from vakr.domain.checks import require_bool, require_enum
from vakr.domain.enums import InterestClass
from vakr.domain.errors import ValidationError


@dataclass(frozen=True, slots=True)
class FromDescription:
    """What the keywords in an interface's description say about it (META-012, E.15).

    Attributes:
        interest: ``PRIMARY`` or ``SECONDARY``, or ``None`` when no keyword gives a
            tier. Never ``HIGH`` or ``IGNORED``: only a person or the file gives those.
        sticky: A keyword says sticky.
        is_wan_circuit: A keyword says WAN circuit.
    """

    interest: InterestClass | None = None
    sticky: bool = False
    is_wan_circuit: bool = False

    def __post_init__(self) -> None:
        """Validate the values.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a value has the wrong type, or a keyword gives ``HIGH``
                or ``IGNORED``.
        """
        require_enum(self.interest, InterestClass, "keyword interest", optional=True)
        require_bool(self.sticky, "keyword sticky")
        require_bool(self.is_wan_circuit, "keyword is_wan_circuit")
        if self.interest in (InterestClass.HIGH, InterestClass.IGNORED):
            raise ValidationError(f"a description keyword never gives {self.interest.value}",
                                  field="keyword interest")  # fmt: skip


def effective_interest(
    mark: InterestClass | None, from_description: FromDescription
) -> InterestClass:
    """Return the tier that counts: the mark, else the keyword's, else Other (E.42 #2).

    Args:
        mark: What a person or the file set, or ``None`` when not marked.
        from_description: What the description's keywords say.

    Returns:
        InterestClass: The tier.

    Raises:
        None
    """
    return mark or from_description.interest or InterestClass.SECONDARY


def interest_rank(interest: InterestClass, *, pinned: bool) -> int:
    """Return an interface's place in every list, 1 (top) to 5 (bottom) (E.42 #4, E.45 #18).

    Args:
        interest: The tier that counts.
        pinned: It is sticky or a WAN circuit, by a mark or by its description.

    Returns:
        int: 1 High priority, 2 Primary and pinned, 3 other Primary, 4 Other, 5 Ignored.

    Raises:
        None
    """
    if interest is InterestClass.HIGH:
        return 1
    if interest is InterestClass.PRIMARY:
        return 2 if pinned else 3
    return 5 if interest is InterestClass.IGNORED else 4


def interest_found(wanted: InterestClass | None, interest: InterestClass) -> bool:
    """Tell whether a filter finds a tier: ``primary`` finds High priority too (E.42 #5).

    Args:
        wanted: The filter, or ``None`` for every tier.
        interest: An interface's tier.

    Returns:
        bool: ``True`` when the filter finds it.

    Raises:
        None
    """
    if wanted is InterestClass.PRIMARY:
        return interest in (InterestClass.HIGH, InterestClass.PRIMARY)
    return wanted is None or interest is wanted


def interest_listed(wanted: InterestClass | None, interest: InterestClass) -> bool:
    """Tell whether a list, a ranking or a graph shows a tier: Ignored only when asked (E.45 #18).

    Args:
        wanted: The filter, or ``None`` for every tier but Ignored.
        interest: An interface's tier.

    Returns:
        bool: ``True`` when the list shows it.

    Raises:
        None
    """
    if wanted is None:
        return interest is not InterestClass.IGNORED
    return interest_found(wanted, interest)
