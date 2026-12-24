"""What the feeds "down and back" are read from, and the words they share (E.56).

Dependencies:
    vakr.query.snapshot, settings: The inventory, and the defaults.
    vakr.query.outages: A turn of a device or a port.

Safety:
    Holds records and settings; it reads nothing.

Example:
    >>> EVENT_WINDOW
    datetime.timedelta(days=1)
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from vakr.domain.interfaces import Interface
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.outages import Seen, Turn
from vakr.query.overview_views import EventChange
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import Inventory
from vakr.query.text import age_text

EVENT_WINDOW = timedelta(hours=24)
"""How far back the two feeds look (E.56)."""

US = 1_000_000
"""Microseconds in a second."""

_DOWN = {
    Seen.LIVE: "went down",
    Seen.FOUND: "found down after a time without readings",
    Seen.AFTER_WORK: "still down after a maintenance",
}


@dataclass(frozen=True, slots=True)
class EventRead:
    """What the two feeds are read from.

    Attributes:
        telemetry: Opens a telemetry view, or ``None`` without a store.
        inventory: The devices and the collectors.
        interfaces: Every interface.
        settings: The freshness rule and the defaults.
        now: The time of the view (UTC).
    """

    telemetry: Callable[[], TelemetryBackend] | None
    inventory: Inventory
    interfaces: Sequence[Interface]
    settings: QuerySettings
    now: datetime

    @property
    def window(self) -> TimeWindow:
        """The time that the feeds cover.

        Args:
            None

        Returns:
            TimeWindow: The last ``EVENT_WINDOW``.

        Raises:
            None
        """
        return TimeWindow(self.now - EVENT_WINDOW, self.now + timedelta(seconds=1))


def turn_text(turn: Turn, why: str) -> str:
    """Word a turn: what was seen, and what was only found (E.56 #8, #10).

    Args:
        turn: The turn.
        why: For one that went down: what shows it, such as ``it lost its link``.

    Returns:
        str: Such as ``"came back after 12 min"``. One that nobody saw gives no time.

    Raises:
        None
    """
    if turn.down:
        return f"{_DOWN[turn.how]}: {why}"
    if turn.how is Seen.FOUND:
        return "found up again after a time without readings"
    if turn.since_us is None:
        return "came back"
    return f"came back after {age_text((turn.at_us - turn.since_us) / US)}"


def change_of(turn: Turn) -> EventChange:
    """Name the direction of a turn.

    Args:
        turn: The turn.

    Returns:
        EventChange: ``DOWN`` or ``UP``.

    Raises:
        None
    """
    return EventChange.DOWN if turn.down else EventChange.UP
