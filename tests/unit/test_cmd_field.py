"""Unit tests for ``vakr field collect`` (FIELD-001).

Once vakr is installed, ``vakr field collect`` must run the packaged
``vakr-fieldkit.pyz`` with vakr's own interpreter and pass every argument
through untouched, so both ways of running the kit accept the same options.
It puts only the master time zone first (TIME-T13). A missing zipapp must
produce a clear error rather than a traceback.

Dependencies:
    pytest: ``monkeypatch`` relocates the install root, ``capsys`` captures output.

Example:
    $ uv run pytest tests/unit/test_cmd_field.py
"""

import json
import sys
import tomllib
from pathlib import Path

import pytest

from vakr.cli import cmd_field
from vakr.cli.main import main
from vakr.paths import InstallPaths

STAND_IN = """\
import json, sys
print(json.dumps({"exe": sys.executable, "argv": sys.argv[1:]}))
sys.exit(7)
"""


def _install_stand_in(path: Path) -> Path:
    """Write a script that reports how it was invoked and exits 7.

    Args:
        path: Where to write it (named like the zipapp).

    Returns:
        Path: The script path.

    Raises:
        OSError: If it cannot be written.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(STAND_IN, encoding="utf-8")
    return path


def test_collect_runs_packaged_zipapp_with_arguments_passed_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """The packaged kit runs under vakr's interpreter with every option unchanged (TIME-T13).

    The master time zone goes first, so an operator's own ``--timezone`` wins.

    Args:
        tmp_path: Install root for ``VAKR_ROOT``.
        monkeypatch: Sets ``VAKR_ROOT`` and clears ``VAKR_FIELDKIT``.
        capfd: Captures the child's stdout.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    monkeypatch.delenv(cmd_field.FIELDKIT_ENV, raising=False)
    _install_stand_in(tmp_path / "opt/vakr/share/fieldkit/vakr-fieldkit.pyz")
    options = ["--profile", "host,snmp", "--devices", "d.txt", "--help", "--", "-x"]
    assert main(["field", "collect", *options]) == 7
    seen = json.loads(capfd.readouterr().out)
    assert seen["exe"] == sys.executable
    assert seen["argv"] == ["collect", "--timezone", "America/New_York", *options]
    config = InstallPaths.from_environment().config_dir / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text('[time]\ntimezone = "Europe/Berlin"\n', encoding="utf-8")
    assert main(["field", "collect"]) == 7
    assert json.loads(capfd.readouterr().out)["argv"] == ["collect", "--timezone", "Europe/Berlin"]


def test_environment_override_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """``VAKR_FIELDKIT`` points at a different zipapp, for example a newer release asset.

    Args:
        tmp_path: Directory holding the override.
        monkeypatch: Sets ``VAKR_FIELDKIT``.
        capfd: Captures the child's stdout.

    Returns:
        None

    Raises:
        None
    """
    override = _install_stand_in(tmp_path / "newer" / "vakr-fieldkit.pyz")
    monkeypatch.setenv(cmd_field.FIELDKIT_ENV, str(override))
    assert cmd_field.fieldkit_path() == override
    assert main(["field", "collect"]) == 7
    assert json.loads(capfd.readouterr().out)["argv"][0] == "collect"


def test_missing_zipapp_is_a_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without the zipapp the command explains where it looked and how to fix it.

    Args:
        tmp_path: Empty install root.
        monkeypatch: Sets ``VAKR_ROOT`` and clears ``VAKR_FIELDKIT``.
        capsys: Captures stderr.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    monkeypatch.delenv(cmd_field.FIELDKIT_ENV, raising=False)
    assert main(["field", "collect", "--profile", "host"]) == cmd_field.MISSING_EXIT
    err = capsys.readouterr().err
    assert str(tmp_path / "opt/vakr/share/fieldkit/vakr-fieldkit.pyz") in err
    assert cmd_field.FIELDKIT_ENV in err


def test_default_path_follows_install_layout() -> None:
    """The default location is ``<opt_dir>/share/fieldkit/vakr-fieldkit.pyz``.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    path = cmd_field.fieldkit_path({"VAKR_ROOT": "/srv/t"})
    assert path == Path("/srv/t/opt/vakr/share/fieldkit/vakr-fieldkit.pyz")
    assert cmd_field.fieldkit_path({}) == Path("/opt/vakr/share/fieldkit/vakr-fieldkit.pyz")


def test_field_without_subcommand_prints_usage(capsys: pytest.CaptureFixture[str]) -> None:
    """``vakr field`` alone is a usage error that lists ``collect``.

    Args:
        capsys: Captures stderr.

    Returns:
        None

    Raises:
        None
    """
    assert main(["field"]) == 2
    assert "collect" in capsys.readouterr().err


def test_e12_the_field_kit_never_runs_a_command_that_could_show_a_secret() -> None:
    """E.12, FIELD-002, CRED-002: the kit's vakr commands touch no tokens, accounts, or credentials.

    ``vakr kiosk create`` prints a kiosk token, and ``vakr user`` and ``vakr
    credentials`` handle accounts and SNMP secrets, so none of them may ever
    become a field-kit diagnostic; the kit never copies a database either.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    config = Path(__file__).parents[2] / "tools/fieldkit/fieldkit.toml"
    commands = tomllib.loads(config.read_text(encoding="utf-8"))["fieldkit"]["app"]["commands"]
    assert commands, "the app profile lists its commands"
    for argv in commands:
        assert argv[0] not in {"kiosk", "user", "credentials", "setup", "db"}, argv
        assert not any(".db" in a or "secrets" in a for a in argv), argv
