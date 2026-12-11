"""The master time zone for ``vakr`` commands (TIME-003, ADR-039).

Commands show every time a person reads in the master time zone
(``time.timezone``), with ``vakr.query.text.shown``, and name backup files
in it. ``--json`` output and logs stay in UTC (TIME-004). When a command
cannot trust the zone, it uses the default zone, America/New_York, and
says why on stderr. Every time it prints still names its zone.

Dependencies:
    vakr.config: The operator files.
    vakr.query.settings: The zone, read leniently, and the reason to warn.

Safety:
    Reads configuration only; never secrets. A warning never repeats the
    configured value.

Example:
    >>> zone_of(EffectiveConfig({"time": {"timezone": "Europe/Berlin"}}))
    zoneinfo.ZoneInfo(key='Europe/Berlin')
"""

import sys
from datetime import tzinfo
from pathlib import Path

from vakr.config.loader import EffectiveConfig
from vakr.paths import InstallPaths
from vakr.query.settings import config_zone, read_zone


def _warned(found: tuple[tzinfo, str | None]) -> tzinfo:
    """Return the zone, after a warning on stderr when there is a problem.

    Args:
        found: The zone, and the problem or ``None``.

    Returns:
        tzinfo: The zone.

    Raises:
        None
    """
    zone, problem = found
    if problem:
        print(f"vakr: {problem}; times are in {zone} (see `vakr config validate`)", file=sys.stderr)
    return zone


def zone_of(config: EffectiveConfig) -> tzinfo:
    """Return the master time zone of a configuration the command loaded itself.

    Args:
        config: Effective configuration.

    Returns:
        tzinfo: The zone; the default one, with a warning, when
        ``time.timezone`` is not an IANA zone.

    Raises:
        None
    """
    return _warned(config_zone(config))


def cli_zone(config_dir: Path | None = None) -> tzinfo:
    """Return the master time zone, read leniently from the operator files.

    Files that cannot be read give the default zone, with a warning, so a
    broken file never stops a listing; ``vakr config validate`` names the
    problem.

    Args:
        config_dir: The operator files; ``None`` means the installed ones.

    Returns:
        tzinfo: The zone.

    Raises:
        None
    """
    return _warned(read_zone(config_dir or InstallPaths.from_environment().config_dir))
