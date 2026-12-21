"""One check of the files that decide whether the services start (CONF-009, CFGM-003, UPD-T07).

``vakr config validate`` makes it, and with it the package's script, self-update,
and ``vakr db migrate``: nothing restarts the services or migrates a
database before it has passed. ``vakr check health`` makes it every minute
(OPS-T02), so a mistake that waits for the next start is told before it.

Dependencies:
    pytest; vakr.cli.main; the collector's own checks.

Example:
    $ uv run pytest tests/unit/config/test_start_check.py
"""

import os
from pathlib import Path

import pytest

from vakr.app.collector.inventory_service import read_policy
from vakr.app.collector.preflight import PreflightError, check_config
from vakr.cli.main import main
from vakr.config import api_serve
from vakr.config.start_check import RUNNING_ENV
from vakr.health import next_start, service_check
from vakr.health.model import Status
from vakr.lifecycle.configmerge import Issue, Origin
from vakr.lifecycle.update.process import RunResult
from vakr.paths import InstallPaths
from vakr.policy.errors import PolicyError
from vakr.service.units import UNITS

DEVICE = 'config_version = 5\n[[devices]]\nname = "r1"\naddress = "192.0.2.1"\n'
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


def test_conf009_a_profile_other_than_compact_is_refused(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """CONF-009, E.52: validate and the collector's start check name the key and the one value.

    Args:
        root: Relocated installation.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    (root.config_dir / "conf.d/50-profile.toml").write_text('[profile]\nname = "lite"\n')
    assert main(["config", "validate"]) == 78
    said = capsys.readouterr().err
    assert "profile.name: expected one of: compact" in said
    with pytest.raises(PreflightError) as refused:
        check_config(root.config_dir)
    assert "profile.name: expected one of: compact" in str(refused.value)


@pytest.fixture
def systemd(root: InstallPaths, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Let systemd run on the relocated node.

    Args:
        root: Relocated installation.
        monkeypatch: Replaces the command runner.

    Returns:
        dict[str, str]: State, enablement, and ``ProtectHome`` of each service, to change.

    Raises:
        None
    """
    units = dict.fromkeys(UNITS, "active enabled")

    def run(argv: tuple[str, ...], **_options: object) -> RunResult:
        """Answer ``systemctl show``.

        Args:
            argv: Command.
            _options: Runner options, ignored.

        Returns:
            RunResult: The units.

        Raises:
            None
        """
        blocks = []
        for name in argv[3:]:
            state, enabled, home = f"{units[name]} ".split(" ")[:3]
            blocks.append(f"Id={name}\nActiveState={state}\nUnitFileState={enabled}\n"
                          f"ProtectHome={home}\n")  # fmt: skip
        return RunResult(0, "\n".join(blocks))

    monkeypatch.setattr(service_check, "run_command", run)
    # Another program on this host may hold 8080; E.49's own tests use ports of their own.
    monkeypatch.setattr(api_serve, "tcp_problems", lambda *_a, **_k: [])
    (root.run_dir.parent / "systemd/system").mkdir(parents=True)
    root.run_dir.mkdir()
    return units


def test_conf009_what_the_files_alone_cannot_decide_is_a_note(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """CONF-009: a drop-in or the host may make it right, so it never refuses anything.

    Args:
        root: Relocated installation.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    path = root.root / "home/inv.toml"
    path.parent.mkdir()
    path.write_text(DEVICE)
    (root.config_dir / "conf.d/50.toml").write_text(
        f'[inventory]\nfile = "{path}"\n'
        f'[api]\nlisten_address = "192.0.2.77"\nport = 80\nsocket_path = "{root.root}/x/a.sock"\n'
    )
    assert main(["config", "validate"]) == 0
    notes = [x for x in capsys.readouterr().out.splitlines() if x.startswith("note: not checked")]
    assert [n.split(": ")[2] for n in notes] == [
        str(path), "api.socket_path", "api.port", "api.listen_address",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("folder", "protect", "state", "statuses"),
    [
        ("home/ops", "yes", "active", (78, 78)),
        ("root", "yes", "active", (78, 78)),
        ("run/user/1", "yes", "active", (78, 78)),
        ("home/ops", "yes", "inactive", (78, 0)),  # nothing runs that an update could stop
        ("home/ops", "no", "active", (0, 0)),  # a drop-in
        ("home/ops", "", "active", (0, 0)),
        ("var/tmp", "yes", "active", (0, 0)),  # the services start there, without the file
    ],
)
def test_conf009_an_inventory_that_protect_home_hides_is_refused(
    root: InstallPaths, systemd: dict[str, str], monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], folder: str, protect: str, state: str,
    statuses: tuple[int, int],
) -> None:  # fmt: skip
    """CONF-009, 15.3: both services exit 78 there, for certain, while systemd says so.

    Args:
        root: Relocated installation.
        systemd: The services.
        monkeypatch: Sets what an update sets.
        capsys: Output capture.
        folder: Where the file is; the configuration holds a link to it.
        protect: What systemd says of ``ProtectHome``.
        state: State of both services, which are enabled.
        statuses: Exit status for a person, and for an update.

    Returns:
        None

    Raises:
        None
    """
    path = root.root / folder / "inv.toml"
    path.parent.mkdir(parents=True)
    path.write_text(DEVICE)
    (root.config_dir / "inventory.toml").symlink_to(path)
    systemd.update(dict.fromkeys(UNITS, f"{state} enabled {protect}"))
    person, update = statuses
    assert main(["config", "validate"]) == person
    said = capsys.readouterr()
    assert ("ProtectHome=yes" in said.err, "note: not checked: " in said.out) == (
        person == 78, person == 0)  # fmt: skip
    monkeypatch.setenv(RUNNING_ENV, "1")
    assert main(["config", "validate"]) == update


@pytest.mark.parametrize("name", BAD_FILES)
@pytest.mark.parametrize(
    ("collector", "api", "person", "update"),
    [
        ("active enabled", "active enabled", True, True),
        ("active disabled", "inactive disabled", True, True),
        ("inactive enabled", "active enabled", True, False),
        ("failed enabled", "active enabled", True, False),
        ("inactive disabled", "active enabled", False, False),
        ("failed enabled", "failed enabled", True, None),
    ],
)
def test_upd_t07_an_update_checks_only_what_a_running_service_needs(
    root: InstallPaths, systemd: dict[str, str], monkeypatch: pytest.MonkeyPatch, name: str,
    collector: str, api: str, person: bool, update: bool | None,
) -> None:  # fmt: skip
    """UPD-T07, E.14 decision 8: nothing blocks an update for a service that does not run.

    Both services read the options and the inventory; only the collector
    reads the rules and the credentials.

    Args:
        root: Relocated installation.
        systemd: The services.
        monkeypatch: Sets what an update sets.
        name: The bad file.
        collector: State and enablement of the collector.
        api: The same of the API.
        person: Whether ``vakr config validate`` refuses the collector's own files.
        update: Whether an update does; ``None`` when no service runs, so nothing is refused.

    Returns:
        None

    Raises:
        None
    """
    _break(root, name)
    systemd.update({UNITS[0]: collector, UNITS[1]: api})
    shared = name in ("config.toml", "inventory.toml")
    assert main(["config", "validate"]) == (78 if shared or person else 0)
    monkeypatch.setenv(RUNNING_ENV, "1")
    refused = update is not None and (shared or update)
    assert main(["config", "validate"]) == (78 if refused else 0)


@pytest.mark.parametrize("name", BAD_FILES)
def test_mig_a_database_is_not_migrated_while_a_service_would_refuse_a_file(
    root: InstallPaths, systemd: dict[str, str], capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """UPD-T07, MIG-001: the old release still needs the old schema; an option goes ahead anyway.

    Args:
        root: Relocated installation.
        systemd: The services, which run.
        capsys: Output capture.
        name: The bad file.

    Returns:
        None

    Raises:
        None
    """
    assert set(systemd.values()) == {"active enabled"}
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


STATES = [
    ("active enabled", "active enabled"),
    ("inactive enabled", "active enabled"),
    ("failed enabled", "failed enabled"),
    ("inactive disabled", "active enabled"),
    ("inactive disabled", "inactive disabled"),
]
"""State and enablement of the collector and of the API."""


@pytest.mark.parametrize("name", BAD_FILES)
@pytest.mark.parametrize(("collector", "api"), STATES)
def test_ops_t02_health_warns_exactly_when_validate_refuses(
    root: InstallPaths, systemd: dict[str, str], capsys: pytest.CaptureFixture[str],
    name: str, collector: str, api: str,
) -> None:  # fmt: skip
    """OPS-T02: each file, in each state of the services; OK before the mistake and after it.

    Args:
        root: Relocated installation.
        systemd: The services.
        capsys: Output capture.
        name: The bad file.
        collector: State and enablement of the collector.
        api: The same of the API.

    Returns:
        None

    Raises:
        None
    """
    systemd.update({UNITS[0]: collector, UNITS[1]: api})
    path = root.config_dir / name
    before = path.read_bytes() if path.exists() else None
    assert next_start.check_next_start().status is Status.OK
    _break(root, name)
    refused = main(["config", "validate"]) == 78
    assert refused or collector == "inactive disabled"
    found = next_start.check_next_start()
    assert (found.name, found.status) == ("next_start", Status.WARNING if refused else Status.OK)
    if refused:
        what = capsys.readouterr().err.splitlines()[-1]
        assert found.summary.endswith(f": {what}; run `sudo vakr config validate`")
    path.unlink() if before is None else path.write_bytes(before)
    assert next_start.check_next_start().status is Status.OK


def test_ops_t02_health_warns_of_a_rule_between_options_and_of_a_hidden_inventory(
    root: InstallPaths, systemd: dict[str, str]
) -> None:
    """OPS-T02: each value is valid alone, and each file is well-formed.

    Args:
        root: Relocated installation.
        systemd: The services.

    Returns:
        None

    Raises:
        None
    """
    dropin = root.config_dir / "conf.d/50.toml"
    dropin.write_text("[spool]\nwarning_pct = 90\ncritical_pct = 80\n")
    found = next_start.check_next_start()
    assert found.status is Status.WARNING
    assert "inconsistent spool settings: 1 problem(s)" in found.summary
    dropin.unlink()
    hidden = root.root / "home/inv.toml"
    hidden.parent.mkdir()
    hidden.write_text(DEVICE)
    (root.config_dir / "inventory.toml").symlink_to(hidden)
    systemd.update(dict.fromkeys(UNITS, "active enabled yes"))
    found = next_start.check_next_start()
    assert found.status is Status.WARNING
    assert "ProtectHome=yes" in found.summary


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
@pytest.mark.parametrize("closed", [*BAD_FILES, "secrets"])
def test_ops_t02_an_account_that_cannot_read_a_file_does_not_call_it_wrong(
    root: InstallPaths, systemd: dict[str, str], monkeypatch: pytest.MonkeyPatch, closed: str
) -> None:
    """OPS-T02: UNKNOWN for such an account; WARNING when the services can't read it either.

    Args:
        root: Relocated installation.
        systemd: The services, which run.
        monkeypatch: Plays root, whose question the ``vakr`` user answers.
        closed: The file or folder that the account can't read.

    Returns:
        None

    Raises:
        None
    """
    assert set(systemd.values()) == {"active enabled"}
    path = root.config_dir / closed
    file = path / "credentials.toml" if closed == "secrets" else path
    file.parent.mkdir(exist_ok=True)
    file.write_text("" if "credentials" in file.name else "config_version = 3\n")
    path.chmod(0)
    try:
        found = next_start.check_next_start()
        monkeypatch.setattr(os, "geteuid", lambda: 0)  # with VAKR_ROOT, no child is started
        for_the_services = next_start.check_next_start()
    finally:
        path.chmod(0o700)
    assert found.status is Status.UNKNOWN
    assert f"this account can't read {file}" in found.summary
    assert "run as root" in found.summary
    assert for_the_services.status is Status.WARNING


@pytest.mark.usefixtures("systemd")
def test_ops_t02_a_path_of_the_wrong_type_or_with_a_new_line_breaks_nothing(
    root: InstallPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OPS-T02: an account other than root looks for the file that ``inventory.file`` names.

    Args:
        root: Relocated installation.
        monkeypatch: Names a path that nobody can read.

    Returns:
        None

    Raises:
        None
    """
    (root.config_dir / "conf.d/50.toml").write_text("[inventory]\nfile = 5\n")
    found = next_start.check_next_start()
    assert (found.status, "configuration invalid: 1 problem(s)" in found.summary) == (
        Status.WARNING, True)  # fmt: skip
    odd = Path("/x\nVAKR OK - all good" + "x" * 5000)
    monkeypatch.setattr(next_start, "_unreadable", lambda: odd)
    found = next_start.check_next_start()
    assert found.status is Status.UNKNOWN
    assert "\n" not in found.summary
    assert len(found.summary) < 300


def test_ops_t02_a_check_that_could_not_run_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """OPS-T02: root can't become the ``vakr`` user, so nobody knows.

    Args:
        monkeypatch: Makes the child process fail.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(next_start, "ask_as_service_user", lambda _work: None)
    found = next_start.check_next_start()
    assert found.status is Status.UNKNOWN
    assert found.summary == "could not check as the vakr user; run `sudo vakr config validate`"


@pytest.mark.skipif(os.geteuid() == 0, reason="root opens every folder")
@pytest.mark.parametrize("name", ["conf.d", "policies.toml"])
def test_conf009_a_file_that_a_closed_folder_hides_is_refused_not_skipped(
    root: InstallPaths,
    systemd: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    """CONF-009, OPS-T02: the start, ``config validate``, and ``check health`` all say so.

    Args:
        root: Relocated installation.
        systemd: The services, which run.
        capsys: Output capture.
        monkeypatch: Plays root, whose question the ``vakr`` user answers.
        name: What the account can't open.

    Returns:
        None

    Raises:
        None
    """
    assert set(systemd.values()) == {"active enabled"}
    path = root.config_dir / name
    closed = path if name == "conf.d" else root.config_dir / "site"
    closed.mkdir(exist_ok=True)
    if name == "policies.toml":
        (closed / name).write_text("")
        path.symlink_to(closed / name)
    assert main(["config", "validate"]) == 0
    closed.chmod(0)
    try:
        assert main(["config", "validate"]) == 78
        found = next_start.check_next_start()
        monkeypatch.setattr(os, "geteuid", lambda: 0)  # with VAKR_ROOT, no child is started
        for_the_services = next_start.check_next_start()
        start = check_config if name == "conf.d" else read_policy
        with pytest.raises((PreflightError, PolicyError), match=str(path)):
            start(root.config_dir)
    finally:
        closed.chmod(0o700)
    said = capsys.readouterr().err
    assert str(path) in said
    assert "Permission denied" in said
    assert found.status is Status.UNKNOWN
    assert f"this account can't read {path}" in found.summary
    assert for_the_services.status is Status.WARNING


@pytest.mark.parametrize("key", ["native_retention_days", "rollup_retention_days"])
def test_e10_the_services_refuse_to_start_with_more_than_ten_years_of_retention(
    root: InstallPaths, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    """E.10, CONF-009: 3653 days start the services; one more stops them, with file and line.

    Args:
        root: Relocated installation.
        capsys: Output capture.
        key: The option.

    Returns:
        None

    Raises:
        None
    """
    file = root.config_dir / "config.toml"
    file.write_text(f"config_version = 5\n[telemetry]\n{key} = 3653\n")
    assert check_config(root.config_dir).get(f"telemetry.{key}") == 3653
    assert main(["config", "validate"]) == 0
    file.write_text(f"config_version = 5\n[telemetry]\n{key} = 3654\n")
    problem = f"{file}:3: telemetry.{key}: must be at most 3653"
    with pytest.raises(PreflightError) as refused:
        check_config(root.config_dir)
    assert problem in str(refused.value)
    assert main(["config", "validate"]) == 78
    assert problem in capsys.readouterr().err
