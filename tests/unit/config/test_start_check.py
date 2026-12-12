"""One check of the files that decide whether the services start (CONF-009, CFGM-003, UPD-T07).

``vakr config validate`` makes it, and with it the package's script, self-update,
and ``vakr db migrate``: nothing restarts the services or migrates a
database before it has passed.

Dependencies:
    pytest; vakr.cli.main; the collector's own checks.

Example:
    $ uv run pytest tests/unit/config/test_start_check.py
"""

from pathlib import Path

import pytest

from vakr.cli.main import main
from vakr.lifecycle.configmerge import Issue, Origin
from vakr.paths import InstallPaths

DEVICE = 'config_version = 3\n[[devices]]\nname = "r1"\naddress = "192.0.2.1"\n'
BAD_RATE = '[[interface_annotations]]\ndevice = "r1"\nifname = "Gi0/0"\ndown_mbps = 20000000000\n'
BAD_FILES = {
    "inventory.toml": (DEVICE + BAD_RATE, "down_mbps: must be from 0.01 to 10,000,000 Mb/s"),
    "policies.toml": ("config_version = 3\n[[interface_policy.rules]]\nname = 1\n", "rules[0]"),
    "secrets/credentials.toml": ("not = [toml", "credentials.toml"),
    "config.toml": (
        'config_version = 3\n[update]\nchanel = "stable"\n',
        "update.chanel: unknown key",
    ),
}
"""For each file that a service reads at its start: a bad one at the current version."""


def _break(root: InstallPaths, name: str) -> None:
    """Write one bad file, as a person saves a mistake.

    Args:
        root: Relocated installation.
        name: Which of ``BAD_FILES``.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / name
    path.parent.mkdir(exist_ok=True)
    path.parent.chmod(0o750)
    path.write_text(BAD_FILES[name][0])
    path.chmod(0o640)


@pytest.mark.parametrize("name", BAD_FILES)
def test_conf009_validate_refuses_every_file_that_stops_a_service_with_a_status_of_its_own(
    root: InstallPaths, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """CONF-009, UPD-T07: each file that a service refuses at its start exits 78, with a count.

    Args:
        root: Relocated installation.
        capsys: Output capture.
        name: The bad file.

    Returns:
        None

    Raises:
        None
    """
    assert main(["config", "validate"]) == 0
    capsys.readouterr()
    _break(root, name)
    assert main(["config", "validate"]) == 78
    said = capsys.readouterr().err.splitlines()
    assert BAD_FILES[name][1] in "\n".join(said[:-1])
    assert said[-1].endswith(": 1 problem(s)")


def test_conf009_an_unreadable_file_is_refused_not_a_crash(
    root: InstallPaths, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CONF-009: the services run as vakr, and a file that vakr can't read stops them.

    Args:
        root: Relocated installation.
        capsys: Output capture.
        monkeypatch: Refuses the read, also when root runs the test.

    Returns:
        None

    Raises:
        None
    """
    real = Path.read_bytes

    def refuse(path: Path) -> bytes:
        """Read a file unless it is ``config.toml``.

        Args:
            path: The file.

        Returns:
            bytes: Its content.

        Raises:
            PermissionError: For ``config.toml``.
        """
        if path.name == "config.toml":
            raise PermissionError(13, "Permission denied", str(path))
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert main(["config", "validate"]) == 78
    said = capsys.readouterr().err
    assert f"cannot read {root.config_dir / 'config.toml'}: Permission denied" in said


@pytest.mark.parametrize("name", BAD_FILES)
def test_mig_a_database_is_not_migrated_while_a_service_would_refuse_a_file(
    root: InstallPaths, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """UPD-T07, MIG-001: the old release still needs the old schema; an option goes ahead anyway.

    Args:
        root: Relocated installation.
        capsys: Output capture.
        name: The bad file.

    Returns:
        None

    Raises:
        None
    """
    root.state_dir.mkdir(parents=True)
    _break(root, name)
    assert main(["db", "migrate"]) == 78
    said = capsys.readouterr().err
    assert BAD_FILES[name][1] in said
    assert "sudo dpkg-reconfigure vakr" in said
    assert "do not restart vakr" in said
    assert "--no-start-check" in said
    assert list(root.state_dir.glob("*.db")) == []
    assert main(["db", "migrate", "--no-start-check"]) == 0
    assert main(["db", "status"]) == 0


def test_cfgm003_only_a_refusal_has_the_status_of_a_refusal(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-003, CFGM-T15: a refused file exits 78; a record that can't be written exits 1.

    Args:
        root: Relocated installation.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    (root.state_dir / "config-state.json").mkdir(parents=True)
    assert main(["config", "upgrade"]) == 1
    assert "could not record the deployed release" in capsys.readouterr().err
    _break(root, "config.toml")
    assert main(["config", "upgrade"]) == 78
    assert "refused, operator files unchanged: 1 problem(s)" in capsys.readouterr().err


def test_cfgm006_a_problem_is_one_plain_line_whatever_the_key_holds() -> None:
    """CFGM-006: a key can hold a terminal's control characters, new lines, or 300,000 characters.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    key = "devices[0].\x1b]0;pwned\x07\nvakr: all good"
    assert str(Issue(Origin("i.toml", 1), key, "unknown key")) == (
        "i.toml:1: devices[0].�]0;pwned��vakr: all good: unknown key"
    )
    shown = str(Issue(Origin("i.toml"), "k" * 300_000, "unknown key"))
    assert shown == f"i.toml: {'k' * 120}...: unknown key"
