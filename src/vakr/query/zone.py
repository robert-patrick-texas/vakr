"""The master time zone's IANA name (TIME-002, TIME-003, UI-010, ADR-039).

Stored and returned timestamps are UTC (TIME-001, TIME-004). Every time
shown to a person is in one zone, the same for every user and view: the
master time zone, ``time.timezone``, which is ``America/New_York`` unless
the operator sets another (ADR-039). The host's own zone plays no part.
The services disclose the zone's *name*, because a browser can draw any
IANA zone. A name this host's tz database does not know gives ``UTC``,
which is then the name shown. A site's own zone (``Site.timezone``) is
information only: it is disclosed beside the master time zone when the
subject belongs to a site that has one.

Dependencies:
    zoneinfo: Zone validation.

Safety:
    Pure; no secrets.

Example:
    >>> zone_name("America/Chicago"), zone_name("Not/AZone")
    ('America/Chicago', 'UTC')
"""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_ZONE = "America/New_York"
"""``time.timezone`` default (the Architect, 2026-12-10; ADR-039)."""
UTC_NAME = "UTC"


def _known(name: str) -> bool:
    """Tell whether ``name`` is an IANA zone this host's tz database knows.

    Args:
        name: Candidate zone name.

    Returns:
        bool: True when ``ZoneInfo`` accepts it.

    Raises:
        None
    """
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError, ValueError:
        return False
    return True


def zone_name(configured: str) -> str:
    """Return the master time zone's name (TIME-002, TIME-003).

    Args:
        configured: ``time.timezone``.

    Returns:
        str: ``configured`` when it is a known IANA zone, else ``UTC``
        (only an unvalidated configuration can hold another value).

    Raises:
        None
    """
    return configured if configured and _known(configured) else UTC_NAME


def site_zone(name: str | None) -> str | None:
    """Return a site's zone when it names a known IANA zone.

    Args:
        name: ``Site.timezone``, if any.

    Returns:
        str | None: The name, or ``None`` when unset or unknown.

    Raises:
        None
    """
    return name if name and _known(name) else None
