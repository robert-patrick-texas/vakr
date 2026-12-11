"""The master time zone for ``vakr`` commands (TIME-003, ADR-039).

Commands show every time a person reads in the master time zone
(``time.timezone``), with ``vakr.query.text.shown``, and name backup files
in it. ``--json`` output and logs stay in UTC (TIME-004).

Dependencies:
    vakr.config: The operator files, read leniently.
    vakr.query.settings, vakr.query.text: The zone.

Safety:
    Reads configuration only; never secrets.

Example:
    >>> zone_of(EffectiveConfig({"time": {"timezone": "Europe/Berlin"}}))
    zoneinfo.ZoneInfo(key='Europe/Berlin')
"""

from datetime import tzinfo
from pathlib import Path

from vakr.config.loader import ConfigError, EffectiveConfig, load_effective_config
from vakr.paths import InstallPaths
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone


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
