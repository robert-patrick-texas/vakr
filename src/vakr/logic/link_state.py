"""The state of a port in one word and one level (E.56, UI-011, invariant 1).

SNMP gives two states for a port: ``ifAdminStatus``, what a person set, and
``ifOperStatus``, what the port does. A bare pair such as ``up/down`` makes the
reader work it out, so every view shows a word instead: a port that a person
shut is "Admin down", and a port that lost its link is "Down".

How much a lost link matters depends on how recently the port carried traffic:
a circuit that was busy an hour ago is a fault, and a port that was quiet for
ten days is a port that nobody uses. The level says so, for the ports that a
person watches (High priority, Primary, sticky, or a WAN circuit). Another
port that is down is no concern and has no colour.

Dependencies:
    datetime, enum: Ages and vocabularies.
    vakr.domain.enums: IF-MIB statuses.
    vakr.logic.lifecycle_model: The ten days after which a port is stale (E.6).

Safety:
    Pure. A status that was not read gives "Unknown", never "Down".

Example:
    >>> word_of(IfAdminStatus.UP, IfOperStatus.DOWN).value
    'Down'
    >>> level_of(LinkWord.DOWN, watched=True, quiet_for=timedelta(minutes=5)).value
    'error'
"""

from datetime import timedelta
from enum import StrEnum

from vakr.domain.enums import IfAdminStatus, IfOperStatus
from vakr.logic.lifecycle_model import STALE_AFTER

RED_WITHIN = timedelta(hours=1)
"""A watched port that went quiet at most this long ago is an error (E.56)."""

ORANGE_WITHIN = timedelta(hours=24)
"""After ``RED_WITHIN``, and at most this long ago: a warning (E.56)."""


class LinkWord(StrEnum):
    """The state of a port, as every view words it (E.56)."""

    UP = "Up"
    DOWN = "Down"
    ADMIN_DOWN = "Admin down"
    UNKNOWN = "Unknown"


class LinkLevel(StrEnum):
    """How much a port's state matters; always shown with its word (E.56, UI-011)."""

    GOOD = "good"  # up
    ERROR = "error"  # down, and it carried traffic in the last hour
    WARNING = "warning"  # in the last 24 hours
    ATTENTION = "attention"  # in the last ten days
    NEUTRAL = "neutral"  # longer ago or never, shut by a person, or unknown
    NONE = "none"  # not up, on a port that nobody watches: no colour


def word_of(admin: IfAdminStatus | None, oper: IfOperStatus | None) -> LinkWord:
    """Word a port's two states.

    Args:
        admin: ``ifAdminStatus``, if it was read.
        oper: ``ifOperStatus``, if it was read.

    Returns:
        LinkWord: ``UNKNOWN`` when the pair proves nothing: a state that was not
        read, or an ``ifOperStatus`` of ``unknown`` (E.6).

    Raises:
        None
    """
    if admin is None:
        return LinkWord.UNKNOWN
    if admin is not IfAdminStatus.UP:
        return LinkWord.ADMIN_DOWN  # ``testing`` too: a person set it, and it passes no packets
    if oper is None or oper is IfOperStatus.UNKNOWN:
        return LinkWord.UNKNOWN
    return LinkWord.UP if oper is IfOperStatus.UP else LinkWord.DOWN


def level_of(
    word: LinkWord, *, watched: bool, quiet_for: timedelta | None = None,
    stale_after: timedelta = STALE_AFTER,
) -> LinkLevel:  # fmt: skip
    """Say how much a port's state matters (E.56).

    Args:
        word: The state.
        watched: The port is High priority, Primary, sticky, or a WAN circuit.
        quiet_for: How long ago it last carried traffic; ``None`` when no stored
            sample shows any.
        stale_after: ``lifecycle.stale_after`` (E.6).

    Returns:
        LinkLevel: The level.

    Raises:
        None
    """
    if word is LinkWord.UP:
        return LinkLevel.GOOD
    if word is LinkWord.UNKNOWN:
        return LinkLevel.NEUTRAL
    if not watched:
        return LinkLevel.NONE
    if word is LinkWord.ADMIN_DOWN or quiet_for is None:
        return LinkLevel.NEUTRAL
    limits = ((RED_WITHIN, LinkLevel.ERROR), (ORANGE_WITHIN, LinkLevel.WARNING),
              (stale_after, LinkLevel.ATTENTION))  # fmt: skip
    return next((level for limit, level in limits if quiet_for <= limit), LinkLevel.NEUTRAL)
