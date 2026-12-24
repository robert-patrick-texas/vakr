"""The word and the level of a port (E.56 #1 to #3, UI-011, invariant 1).

Dependencies:
    pytest; vakr.logic.link_state.

Example:
    $ uv run pytest tests/unit/logic/test_link_state.py
"""

from datetime import timedelta

import pytest

from vakr.domain.enums import IfAdminStatus as Admin
from vakr.domain.enums import IfOperStatus as Oper
from vakr.logic.link_state import LinkLevel, LinkWord, level_of, word_of

MINUTE, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)


@pytest.mark.parametrize(
    ("admin", "oper", "word"),
    [
        (Admin.UP, Oper.UP, "Up"),
        (Admin.UP, Oper.DOWN, "Down"),
        (Admin.UP, Oper.LOWER_LAYER_DOWN, "Down"),
        (Admin.UP, Oper.NOT_PRESENT, "Down"),
        (Admin.UP, Oper.DORMANT, "Down"),
        (Admin.UP, Oper.TESTING, "Down"),
        (Admin.DOWN, Oper.DOWN, "Admin down"),
        (Admin.DOWN, Oper.UP, "Admin down"),
        (Admin.TESTING, Oper.TESTING, "Admin down"),
        (Admin.UP, Oper.UNKNOWN, "Unknown"),
        (Admin.UP, None, "Unknown"),
        (None, Oper.DOWN, "Unknown"),
        (None, None, "Unknown"),
    ],
)
def test_e56_1_one_word_tells_the_state(admin: Admin | None, oper: Oper | None, word: str) -> None:
    """E.56 #1: who shut it, or that it lost its link; a status that was not read proves nothing.

    Args:
        admin: ``ifAdminStatus``.
        oper: ``ifOperStatus``.
        word: The expected word.

    Returns:
        None

    Raises:
        None
    """
    assert word_of(admin, oper).value == word


@pytest.mark.parametrize(
    ("quiet_for", "level"),
    [
        (timedelta(0), "error"),
        (HOUR, "error"),
        (HOUR + MINUTE, "warning"),
        (DAY, "warning"),
        (DAY + MINUTE, "attention"),
        (10 * DAY, "attention"),
        (10 * DAY + MINUTE, "neutral"),
        (None, "neutral"),
    ],
)
def test_e56_2_the_level_follows_the_last_traffic(quiet_for: timedelta | None, level: str) -> None:
    """E.56 #2: red to 1 h, orange to 24 h, amber to ``lifecycle.stale_after``, then gray.

    Args:
        quiet_for: How long ago the port carried traffic.
        level: The expected level.

    Returns:
        None

    Raises:
        None
    """
    assert level_of(LinkWord.DOWN, watched=True, quiet_for=quiet_for).value == level
    assert level_of(LinkWord.DOWN, watched=False, quiet_for=quiet_for) is LinkLevel.NONE


def test_e56_3_only_a_watched_port_that_lost_its_link_is_a_concern() -> None:
    """E.56 #2, #3: up is good, shut and unknown are gray, and Other gets no color when down.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    quick = timedelta(minutes=1)
    assert level_of(LinkWord.UP, watched=False) is LinkLevel.GOOD
    assert level_of(LinkWord.ADMIN_DOWN, watched=True, quiet_for=quick) is LinkLevel.NEUTRAL
    assert level_of(LinkWord.ADMIN_DOWN, watched=False, quiet_for=quick) is LinkLevel.NONE
    assert level_of(LinkWord.UNKNOWN, watched=True, quiet_for=quick) is LinkLevel.NEUTRAL
    longer = level_of(LinkWord.DOWN, watched=True, quiet_for=20 * DAY, stale_after=30 * DAY)
    assert longer is LinkLevel.ATTENTION  # ``lifecycle.stale_after`` as configured
