"""Config migration 1 to 2: the host's zone gives way to the master time zone (TIME-T02, ADR-039).

Before this release an empty ``time.timezone`` meant the host's zone. The
master time zone has one source, the setting, so migration 1 to 2 turns an
explicit empty value into ``America/New_York``. A file at version 1 still
loads, migrated in memory, until ``vakr config upgrade`` rewrites it; a
file at version 2 may no longer leave the zone empty (CFGM-002, CFGM-003).

Dependencies:
    tests.unit.config.conftest: ``root``, a relocated installation.
    vakr.cli.main: ``vakr config upgrade``.
    vakr.config.loader: Loading and validation.

Example:
    $ uv run pytest tests/unit/config/test_master_zone_config.py
"""

import tomllib
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from vakr.cli.main import main
from vakr.config.loader import ConfigError, load_effective_config
from vakr.domain.timestamps import FILE_STAMP
from vakr.paths import InstallPaths

SITE = "conf.d/50-site.toml"


def test_time_t02_an_empty_zone_at_version_one_becomes_new_york(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """TIME-T02, CFGM-002: it loads at once; ``config upgrade`` writes it, comment kept.

    Args:
        root: Relocated installation.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    site = root.config_dir / SITE
    site.write_text('config_version = 1\n\n[time]\ntimezone = ""  # the host\'s\n')
    assert load_effective_config(root.config_dir).get("time.timezone") == "America/New_York"
    assert main(["config", "upgrade"]) == 0
    assert "upgraded 1 file(s) to config_version 2" in capsys.readouterr().out
    text = site.read_text()
    assert 'timezone = "America/New_York"  # the host\'s' in text
    assert tomllib.loads(text)["config_version"] == 2
    backups = list((root.state_dir / "config-backups").iterdir())
    assert len(backups) == 1
    made = datetime.strptime(backups[0].name, FILE_STAMP)  # TIME-T04: the master time zone's offset
    assert made.utcoffset() == made.astimezone(ZoneInfo("America/New_York")).utcoffset()


def test_time_t02_a_chosen_zone_is_kept_and_an_empty_one_is_refused_at_version_two(
    root: InstallPaths,
) -> None:
    """TIME-T02, CONF-009: another zone survives the migration; version 2 needs a zone.

    Args:
        root: Relocated installation.

    Returns:
        None

    Raises:
        None
    """
    site = root.config_dir / SITE
    site.write_text('config_version = 1\n[time]\ntimezone = "Europe/Berlin"\n')
    assert load_effective_config(root.config_dir).get("time.timezone") == "Europe/Berlin"
    site.write_text('config_version = 2\n[time]\ntimezone = ""\n')
    with pytest.raises(ConfigError, match=r"time\.timezone"):
        load_effective_config(root.config_dir)
