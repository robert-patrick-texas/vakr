"""Operator-facing number formatting for the status CLI and TUI (18.3, 12.3).

Rates use SI prefixes on bits per second, as interface speeds are quoted
(``1 Gb/s`` is 10^9 b/s). Ages and uptimes are short and coarse, because an
operator scanning a list needs "3 min", not "187.4 s". Every formatter takes
a real number; missing values never reach them, so a missing rate can never
print as ``0 b/s`` (invariant 1). A measured zero still prints as zero, and only
that does: a rate that would round to 0 reads ``under 1 pps`` (E.54 #5), and a
share below a tenth of a percent reads ``under 0.1%`` (E.73 #1).
``local_time`` and ``shown`` write a time in the master time zone, on the
24-hour clock, with the zone named (ADR-039).

Dependencies:
    datetime, zoneinfo, vakr.query.zone: The master time zone (TIME-002, TIME-003).

Safety:
    Pure functions.

Example:
    >>> bits_per_second(1_234_000), age_text(187.4), percent(37.25)
    ('1.23 Mb/s', '3 min', '37.2%')
    >>> percent(0.00097), percent(0)
    ('under 0.1%', '0.0%')
    >>> uptime_text(123_456_789)
    '14 d 6 h'
    >>> shown(datetime(2026, 12, 10, 19, 3, tzinfo=UTC), display_zone("America/New_York"))
    '2026-12-10 14:03:00 EST'
    >>> shown(None, UTC), shown("2026-12-10T19:03:00+00:00", UTC)
    ('never', '2026-12-10 19:03:00 UTC')
"""

from datetime import UTC, datetime, tzinfo
from zoneinfo import ZoneInfo

from vakr.query.zone import UTC_NAME, zone_name

_PREFIXES = ("", "k", "M", "G", "T")
UNDER_A_TENTH = "under 0.1%"
"""A share above 0 that one decimal can't show (E.73 #1). The web UI has the same words."""


def _decimals(value: float) -> int:
    """Return how many decimals leave three significant digits, once the number is rounded.

    Args:
        value: A number that is not negative.

    Returns:
        int: 2 below 10, 1 below 100, else 0. 99.97 has none, because it reads "100".

    Raises:
        None
    """
    return 2 if value < 9.995 else 1 if value < 99.95 else 0


def _si(value: float, unit: str) -> str:
    """Format a non-negative quantity with an SI prefix and three significant digits.

    Args:
        value: The quantity.
        unit: Unit suffix, such as ``b/s``.

    Returns:
        str: For example ``"12.3 Mb/s"``; ``"0 b/s"`` for a measured zero alone.

    Raises:
        None
    """
    scaled, index = float(value), 0
    while abs(scaled) >= 999.5 and index < len(_PREFIXES) - 1:
        scaled, index = scaled / 1000, index + 1
    if index == 0:
        whole = f"{scaled:.0f}"
        return f"{'under 1' if whole == '0' and scaled > 0 else whole} {unit}"
    return f"{scaled:.{_decimals(abs(scaled))}f} {_PREFIXES[index]}{unit}"


def bits_per_second(bps: float) -> str:
    """Format a bit rate.

    Args:
        bps: Bits per second.

    Returns:
        str: Such as ``"950 b/s"`` or ``"10.0 Gb/s"``.

    Raises:
        None
    """
    return _si(bps, "b/s")


def packets_per_second(pps: float) -> str:
    """Format a packet rate.

    Args:
        pps: Packets per second.

    Returns:
        str: Such as ``"12.3 kpps"``.

    Raises:
        None
    """
    return _si(pps, "pps")


def percent(value: float) -> str:
    """Format a percentage with one decimal, rounded half to even.

    Args:
        value: Percent, such as ``37.25``.

    Returns:
        str: Such as ``"37.2%"``; ``"0.0%"`` for a measured zero alone (E.73 #1).

    Raises:
        None
    """
    return UNDER_A_TENTH if 0 < value < 0.1 else f"{round(value, 1):.1f}%"


def milliseconds(microseconds: int) -> str:
    """Format an RTT stored in microseconds as milliseconds.

    Args:
        microseconds: RTT in integer microseconds (ICMP-003).

    Returns:
        str: Such as ``"1.23 ms"``, ``"45.6 ms"``, or ``"812 ms"``.

    Raises:
        None
    """
    ms = microseconds / 1000
    return f"{ms:.{_decimals(ms)}f} ms"


def age_text(seconds: float) -> str:
    """Format an observation age coarsely.

    A negative age means the observation is stamped after ``now``: the
    collector's clock is ahead. It is shown, not hidden (E.17 #14).

    Args:
        seconds: Age in seconds.

    Returns:
        str: ``"42 s"``, ``"3 min"``, ``"2 h 5 min"``, ``"3 d 4 h"``, or
        ``"5 s ahead"`` for a future timestamp.

    Raises:
        None
    """
    if seconds < 0:
        return f"{age_text(-seconds)} ahead"
    s = int(seconds)
    if s < 120:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86_400:
        hours, minutes = divmod(s // 60, 60)
        return f"{hours} h {minutes} min" if minutes else f"{hours} h"
    days, hours = divmod(s // 3600, 24)
    return f"{days} d {hours} h" if hours else f"{days} d"


def uptime_text(ticks: int) -> str:
    """Format ``sysUpTime`` (hundredths of a second) as days and hours.

    Args:
        ticks: ``sysUpTime`` ticks.

    Returns:
        str: Such as ``"14 d 6 h"`` or ``"42 s"``.

    Raises:
        None
    """
    return age_text(ticks / 100)


def interval_text(seconds: float) -> str:
    """Format a poll interval.

    Args:
        seconds: Interval in seconds.

    Returns:
        str: ``"60 s"``, ``"5 min"``, or ``"1 h"``.

    Raises:
        None
    """
    return age_text(seconds)


def display_zone(name: str) -> tzinfo:
    """Return the master time zone (TIME-002, TIME-003, ADR-039).

    Args:
        name: ``time.timezone``.

    Returns:
        tzinfo: The zone; UTC when this host does not know the name.

    Raises:
        None
    """
    known = zone_name(name)
    return UTC if known == UTC_NAME else ZoneInfo(known)


def local_time(when: datetime, zone: tzinfo) -> str:
    """Format an aware time in the master time zone, on the 24-hour clock, with the zone named.

    Args:
        when: Aware time (stored as UTC).
        zone: The master time zone.

    Returns:
        str: Such as ``"2026-10-20 14:03:22 CDT"``.

    Raises:
        None
    """
    return when.astimezone(zone).strftime("%Y-%m-%d %H:%M:%S %Z").strip()


def shown(when: datetime | str | None, zone: tzinfo, missing: str = "never") -> str:
    """Format a time for text output, as ``local_time`` does, also from state-file text.

    Args:
        when: An aware time; an ISO 8601 text with an offset, as state files
            hold; or ``None``.
        zone: The master time zone.
        missing: The text for ``None`` or an empty text.

    Returns:
        str: Such as ``2026-12-10 14:03:22 EST``. A text that is not an
        ISO 8601 time with an offset comes back unchanged.

    Raises:
        None
    """
    if when is None or when == "":
        return missing
    if isinstance(when, str):
        try:
            parsed = datetime.fromisoformat(when)
        except ValueError:
            return when
        if parsed.tzinfo is None:
            return when
        when = parsed
    return local_time(when, zone)


def utc_iso(when: datetime | None) -> str | None:
    """Format an aware time as ISO 8601 UTC with ``Z`` (TIME-004).

    Args:
        when: Aware time, or ``None``.

    Returns:
        str | None: Such as ``"2026-10-20T19:03:22Z"``; ``None`` for ``None``.

    Raises:
        None
    """
    if when is None:
        return None
    return when.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
