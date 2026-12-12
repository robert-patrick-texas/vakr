"""The master time zone's IANA name (TIME-002, TIME-003, UI-010, ADR-039).

Stored and returned timestamps are UTC (TIME-001, TIME-004). Every time
shown to a person is in one zone, the same for every user and view: the
master time zone, ``time.timezone``, which is ``America/New_York`` unless
the operator sets another (ADR-039). The host's own zone plays no part.
The services disclose the zone's *name*, because a browser can draw any
IANA zone. A name that is not an IANA zone in this host's tz database
gives the one fallback, the default zone; only an unvalidated
configuration can hold one. ``localtime`` and ``posixrules`` are such
names: they are files, and ``localtime`` is the host's own zone. A site's
own zone (``Site.time_zone``) is information only: it is disclosed beside
the master time zone when the subject belongs to a site that has one.

Dependencies:
    vakr.lifecycle.configmerge: ``known_zone``, the check that validates
        ``time.timezone``.

Safety:
    Pure; no secrets.

Example:
    >>> zone_name("America/Chicago"), zone_name("localtime")
    ('America/Chicago', 'America/New_York')
"""

from vakr.lifecycle.configmerge import known_zone

DEFAULT_ZONE = "America/New_York"
"""``time.timezone`` default (the Architect, 2026-12-10; ADR-039)."""
UTC_NAME = "UTC"


def zone_name(configured: str) -> str:
    """Return the master time zone's name (TIME-002, TIME-003).

    Args:
        configured: ``time.timezone``.

    Returns:
        str: ``configured`` when it is a known IANA zone, else the default
        zone (only an unvalidated configuration can hold another value);
        ``UTC`` on a host whose tz database lacks both.

    Raises:
        None
    """
    for name in (configured, DEFAULT_ZONE):
        if known_zone(name):
            return name
    return UTC_NAME


def site_zone(name: str | None) -> str | None:
    """Return a site's zone when it names a known IANA zone.

    Args:
        name: ``Site.time_zone``, if any.

    Returns:
        str | None: The name, or ``None`` when unset or unknown.

    Raises:
        None
    """
    return name if name and known_zone(name) else None
