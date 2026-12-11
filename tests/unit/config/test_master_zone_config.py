"""Config migration 1 to 2: the host's zone gives way to the master time zone (TIME-T02, ADR-039).

Before this release an empty ``time.timezone`` meant the host's zone. The
master time zone has one source, the setting, so migration 1 to 2 turns an
explicit empty value into ``America/New_York``. A file at version 1 still
loads, migrated in memory, until ``vakr config upgrade`` rewrites it; a
file at version 2 may no longer leave the zone empty (CFGM-002, CFGM-003).
TIME-T10: only an IANA zone passes; ``localtime`` would bring back the
host's zone. TIME-T11: a command that cannot trust the zone uses the
default one and says why on stderr. TIME-T04: ``new-options --annotate``
names its backup in the master time zone.

Dependencies:
    tests.unit.config.conftest: ``root``, a relocated installation.
    vakr.cli.main: ``vakr config upgrade`` and ``new-options``.
    vakr.cli.times, vakr.query.zone: The zone a command uses.
    vakr.config.loader: Loading and validation.

Example:
    $ uv run pytest tests/unit/config/test_master_zone_config.py
"""

import os
import tomllib
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from vakr.cli.main import main
from vakr.cli.times import cli_zone
from vakr.config.loader import ConfigError, load_effective_config
from vakr.domain.timestamps import FILE_STAMP
from vakr.paths import InstallPaths
from vakr.query.text import shown
from vakr.query.zone import DEFAULT_ZONE, site_zone, zone_name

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


@pytest.mark.parametrize("name", ["localtime", "posixrules", "Factory", ""])
def test_time_t10_only_an_iana_zone_passes(root: InstallPaths, name: str) -> None:
    """TIME-T10, CONF-009: a name that is not an IANA zone is refused; the message names one.

    Args:
        root: Relocated installation.
        name: A name ``ZoneInfo`` opens, or the empty one; none is an IANA zone.

    Returns:
        None

    Raises:
        None
    """
    site = root.config_dir / SITE
    site.write_text(f'config_version = 2\n[time]\ntimezone = "{name}"\n')
    expected = r"time\.timezone: expected an IANA timezone such as America/New_York"
    with pytest.raises(ConfigError, match=expected):
        load_effective_config(root.config_dir)
    assert zone_name(name) == DEFAULT_ZONE  # an unvalidated file: the one fallback
    assert site_zone(name) is None
    site.write_text('config_version = 2\n[time]\ntimezone = "Asia/Kathmandu"\n')
    assert load_effective_config(root.config_dir).get("time.timezone") == "Asia/Kathmandu"
    assert zone_name("Asia/Kathmandu") == site_zone("Asia/Kathmandu") == "Asia/Kathmandu"


def test_time_t11_a_command_falls_back_to_the_default_zone_and_says_why(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """TIME-T11: one fallback, America/New_York, with one warning; times stay labelled.

    Args:
        root: Relocated installation.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    site, when = root.config_dir / SITE, datetime(2026, 12, 10, 19, 3, 22, tzinfo=UTC)
    site.write_text('config_version = 2\n[time]\ntimezone = "Europe/Berlin"\n')
    assert str(cli_zone(root.config_dir)) == "Europe/Berlin"
    assert capsys.readouterr().err == ""
    site.write_text('config_version = 2\n[time]\ntimezone = "localtime"\n')
    assert shown(when, cli_zone(root.config_dir)) == "2026-12-10 14:03:22 EST"
    assert capsys.readouterr().err == (
        "vakr: time.timezone is not an IANA time zone; times are in America/New_York "
        "(see `vakr config validate`)\n"
    )
    site.write_text('config_version = 2\n[time]\ntimezone = "Europe/Berlin"\n')
    (root.config_dir / "conf.d/60-broken.toml").write_text("[time\n")  # invalid TOML
    assert str(cli_zone(root.config_dir)) == "Europe/Berlin"
    assert "the configuration has problems; times are in Europe/Berlin" in capsys.readouterr().err
    if os.geteuid() == 0:
        pytest.skip("root reads a file of mode 000")
    (root.config_dir / "config.toml").chmod(0)  # as for an account outside the vakr group
    assert shown(when, cli_zone(root.config_dir)) == "2026-12-10 14:03:22 EST"
    err = capsys.readouterr().err
    assert err.startswith("vakr: cannot read the configuration (")
    assert err.endswith("; times are in America/New_York (see `vakr config validate`)\n")
    assert err.count("\n") == 1


def test_time_t04_annotate_names_its_backup_in_the_master_zone(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """TIME-T04, CFGM-004: ``new-options --annotate`` names its backup as ``config upgrade`` does.

    Asia/Kathmandu keeps +0545 all year, so the offset in the name is fixed.

    Args:
        root: Relocated installation.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    (root.config_dir / SITE).write_text('config_version = 2\n[time]\ntimezone = "Asia/Kathmandu"\n')
    assert main(["config", "new-options", "--since", "0.0.1", "--annotate"]) == 0
    assert "annotated" in capsys.readouterr().out
    (backup,) = (root.state_dir / "config-backups").iterdir()
    made = datetime.strptime(backup.name, FILE_STAMP)
    assert made.utcoffset() == timedelta(hours=5, minutes=45)
