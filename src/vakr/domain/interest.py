"""The three tiers of interfaces: High priority, Primary, Other (META-011, META-012, E.42).

Operators look at some interfaces every day and at others once a year. The
tier says which: ``high`` for the few on the High-priority page, ``primary``
for the uplinks and transit of a device, ``secondary`` for the rest. A mark
by a person or ``inventory.toml`` decides first, then a keyword in the
interface's description, else the interface is Other.

Dependencies:
    vakr.domain.checks, enums, errors: Invariant checks and the three values.

Safety:
    Pure. A tier never changes what is collected, only where it shows.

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
            tier. Never ``HIGH``: only a person or the file gives that.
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
            ValidationError: If a value has the wrong type, or a keyword gives ``HIGH``.
        """
        require_enum(self.interest, InterestClass, "keyword interest", optional=True)
        require_bool(self.sticky, "keyword sticky")
        require_bool(self.is_wan_circuit, "keyword is_wan_circuit")
        if self.interest is InterestClass.HIGH:
            raise ValidationError("a description keyword never gives high priority",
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
    """Return an interface's place in every list, 1 (top) to 4 (bottom) (E.42 #4).

    Args:
        interest: The tier that counts.
        pinned: It is sticky or a WAN circuit, by a mark or by its description.

    Returns:
        int: 1 High priority, 2 Primary and pinned, 3 other Primary, 4 Other.

    Raises:
        None
    """
    if interest is InterestClass.HIGH:
        return 1
    if interest is InterestClass.PRIMARY:
        return 2 if pinned else 3
    return 4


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
        return interest is not InterestClass.SECONDARY
    return wanted is None or interest is wanted
