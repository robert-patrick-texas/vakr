"""The four tiers of interfaces and the number that orders them (META-011, E.42, E.48, E.49).

Operators look at some interfaces every day and at others once a year. The
tier says which: ``high`` for the few on the High-priority page, ``primary``
for the uplinks and transit of a device, ``secondary`` for the rest, and
``ignored`` for those vakr need not poll. A mark by a person or
``inventory.toml`` decides first, then a keyword in the interface's
description, then a policy rule, else the interface is Other (META-012,
E.52). A keyword may ignore an interface, but never one that carries a
circuit, and an interface that is Ignored leaves the WAN page (E.48 #21).
Inside its tier, a person's number orders an interface (``display_rank``):
one range for every way in (E.49 #13).

Dependencies:
    vakr.domain.checks, enums, errors: Invariant checks and the four values.

Safety:
    Pure. Of the four tiers, only Ignored changes what is collected: nothing (E.45 #17, E.48).

Example:
    >>> effective_interest(None, InterestClass.PRIMARY).value
    'primary'
    >>> effective_interest(InterestClass.SECONDARY, InterestClass.PRIMARY).value
    'secondary'
    >>> effective_interest(None, None, InterestClass.HIGH).value
    'high'
"""

from dataclasses import dataclass

from vakr.domain.checks import require_bool, require_enum, require_int
from vakr.domain.enums import InterestClass
from vakr.domain.errors import ValidationError

MIN_DISPLAY_RANK, MAX_DISPLAY_RANK = 0, 1_000_000
"""The range of an interface's number, on every way in: the file's range since E.29 (E.49 #13)."""


@dataclass(frozen=True, slots=True)
class FromDescription:
    """What the keywords in an interface's description say about it (META-012, E.15).

    Attributes:
        interest: ``PRIMARY``, ``SECONDARY`` or ``IGNORED`` (E.48), or ``None`` when no
            keyword gives a tier. Never ``HIGH``: only a person or the file gives that.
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
            raise ValidationError("a description keyword never gives high",
                                  field="keyword interest")  # fmt: skip


def effective_interest(
    mark: InterestClass | None,
    keyword: InterestClass | None,
    rule: InterestClass | None = None,
    *,
    circuit: bool = False,
) -> InterestClass:
    """Return the tier that counts: the mark, a keyword, a rule, else Other (META-012, E.52).

    The one rule of the order: the pages, the API, the plans and ``vakr policy explain``
    all call it (E.42 #2, E.48, E.52).

    Args:
        mark: What a person or the file set, or ``None`` when not marked.
        keyword: What the description's keywords say (``FromDescription.interest``).
        rule: What the highest-precedence matching policy rule says, or ``None``.
            A rule never ignores an interface (E.48 #20).
        circuit: The interface carries a circuit, so a keyword never ignores it:
            the WAN rates need it (E.45 #19, E.48 #21).

    Returns:
        InterestClass: The tier.

    Raises:
        None
    """
    keyword = keyword_counts(keyword, circuit=circuit)
    if rule is InterestClass.IGNORED:
        rule = None
    return mark or keyword or rule or InterestClass.SECONDARY


def keyword_counts(keyword: InterestClass | None, *, circuit: bool) -> InterestClass | None:
    """Return a keyword's tier as it counts: its Ignored never counts on a circuit (E.48 #21).

    ``effective_interest`` and ``vakr policy explain``'s trace both apply it, so the
    two can't give different tiers.

    Args:
        keyword: What the description's keywords say.
        circuit: The interface carries a circuit: the WAN rates need it (E.45 #19).

    Returns:
        InterestClass | None: The keyword's tier, or ``None`` when it doesn't count.

    Raises:
        None
    """
    return None if keyword is InterestClass.IGNORED and circuit else keyword


def on_wan_page(
    marked: bool, not_marked: bool, from_description: FromDescription, ignored: bool = False
) -> bool:
    """Tell whether the WAN page lists an interface: a mark, else a keyword (E.48 #21, #23).

    Args:
        marked: A person or the file marked it a WAN circuit.
        not_marked: A person marked it "not a WAN circuit", which wins over a keyword.
        from_description: What the description's keywords say.
        ignored: The interface is Ignored, so no keyword lists it: a keyword's
            Ignored wins over a keyword's WAN page (the Architect, 2026-12-19).

    Returns:
        bool: ``True`` when the WAN page lists it.

    Raises:
        None
    """
    return marked or (from_description.is_wan_circuit and not not_marked and not ignored)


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


def require_rank(value: object, name: str) -> None:
    """Refuse a number outside its range, the one bound of every way in (E.49 #13).

    Args:
        value: The number, or ``None`` when not set.
        name: The field, for the message.

    Returns:
        None

    Raises:
        ValidationError: If it is not a whole number from 0 to 1,000,000.
    """
    require_int(value, name, minimum=MIN_DISPLAY_RANK, maximum=MAX_DISPLAY_RANK, optional=True)
