"""The state of a port, and how long ago something was, as text for a table (E.56 #7, TUI-005).

``vakr status`` and ``vakr tui`` print these, so both say the same as the API.

Dependencies:
    vakr.query.detail_views: The state of a port.

Safety:
    Pure.

Example:
    >>> ago(None, datetime(2026, 1, 1))
    '—'
"""

from datetime import datetime

from vakr.logic.link_state import LinkWord
from vakr.query.detail_views import LinkView
from vakr.query.text import age_text
from vakr.query.views import DASH


def link_words(link: LinkView, pair: object) -> str:
    """Word a port's state for a text table, with its two states when it is not up (E.56 #7).

    Args:
        link: The state.
        pair: Its ``admin/oper`` pair, such as ``up/down``, or ``None``.

    Returns:
        str: Such as ``"Up"`` or ``"Down (up/down)"``.

    Raises:
        None
    """
    down = link.word in (LinkWord.DOWN, LinkWord.ADMIN_DOWN)
    return f"{link.word.value} ({pair})" if down and pair else link.word.value


def ago(at: datetime | None, now: datetime) -> str:
    """Say how long ago something was, for a text table.

    Args:
        at: When, if it is known.
        now: The time of the view (UTC).

    Returns:
        str: Such as ``"2 h 5 min"``; "—" when it is not known.

    Raises:
        None
    """
    return DASH if at is None else age_text((now - at).total_seconds())
