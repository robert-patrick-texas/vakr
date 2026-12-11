"""Times in the text output of ``vakr`` commands: the master time zone (TIME-003, ADR-039).

Every time a person reads in a command's text output is in the master time
zone (``time.timezone``), on the 24-hour clock, with the zone named, such
as ``2026-12-10 14:03:22 EST``. Everybody who reads it then means the same
moment, whatever zone they are in. ``--json`` output, logs, and file names
stay in UTC (TIME-004).

Dependencies:
    vakr.config: The operator files, read leniently.
    vakr.query.settings, vakr.query.text: The zone and the format.

Safety:
    Reads configuration only; never secrets.

Example:
    >>> from datetime import UTC, datetime
    >>> from zoneinfo import ZoneInfo
    >>> shown(datetime(2026, 12, 10, 19, 3, tzinfo=UTC), ZoneInfo("America/New_York"))
    '2026-12-10 14:03:00 EST'
    >>> shown(None, UTC), shown("2026-12-10T19:03:00+00:00", UTC)
    ('never', '2026-12-10 19:03:00 UTC')
"""

from datetime import datetime, tzinfo
from pathlib import Path

from vakr.config.loader import ConfigError, EffectiveConfig, load_effective_config
from vakr.paths import InstallPaths
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone, local_time


def zone_of(config: EffectiveConfig) -> tzinfo:
    """Return the master time zone of a loaded configuration.

    Args:
        config: Effective configuration.

    Returns:
        tzinfo: The zone; the packaged default when ``time.timezone`` is unset.

    Raises:
        None
    """
    return display_zone(zone_from_config(config))


def cli_zone(config_dir: Path | None = None) -> tzinfo:
    """Return the master time zone, read leniently from the operator files.

    A file that cannot be read gives the packaged default, so a broken file
    never stops a listing; ``vakr config validate`` names the problem.

    Args:
        config_dir: The operator files; ``None`` means the installed ones.

    Returns:
        tzinfo: The zone.

    Raises:
        None
    """
    where = config_dir or InstallPaths.from_environment().config_dir
    try:
        config = load_effective_config(where, strict=False)
    except ConfigError, OSError:
        config = EffectiveConfig({})
    return zone_of(config)


def shown(when: datetime | str | None, zone: tzinfo, missing: str = "never") -> str:
    """Format a time for text output.

    Args:
        when: An aware time; an ISO 8601 text with an offset, as state files
            hold; or ``None``.
        zone: The master time zone.
        missing: The text for ``None``.

    Returns:
        str: Such as ``2026-12-10 14:03:22 EST``. A text that is not an
        ISO 8601 time with an offset comes back unchanged.

    Raises:
        None
    """
    if when is None:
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
