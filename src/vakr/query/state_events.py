"""The overview's feeds of devices and ports that went down or came back (12.2 widget 7, E.56).

Dependencies:
    vakr.query.overview_views: The feed.

Safety:
    Read-only.

Example:
    >>> [f.kind for f in state_feeds()]
    ['device_state', 'link_state']
"""

from vakr.query.overview_views import EventFeed


def state_feeds() -> tuple[EventFeed, EventFeed]:
    """Return the device-state feed and the link-state feed.

    Args:
        None

    Returns:
        tuple[EventFeed, EventFeed]: The feeds.

    Raises:
        None
    """
    return (EventFeed("device_state", False, "not read yet", (), 0),
            EventFeed("link_state", False, "not read yet", (), 0))  # fmt: skip
