"""CLI: ``vakr collector add`` on the primary, and ``vakr setup`` on both nodes (MPOS-013, E.90).

Dependencies:
    pytest; the install of ``test_replication_cli`` and the helpers of the retiring.

Example:
    $ uv run pytest tests/unit/replication/test_collector_setup_cli.py
"""

import io
import json
import os
import re
import shlex
from datetime import timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.auth.auth_testkit import new_password
from tests.unit.inventory.test_collector_retire_cli import be, ids, report
from tests.unit.inventory.test_device_cli import root, run, store
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.app.collector.identity import identity_path, load_identity, resolve_identity
from vakr.auth.replication_tokens import ReplicationTokenService
from vakr.config import node_edit
from vakr.config.loader import load_effective_config
from vakr.config.node import node_settings
from vakr.credentials.secret import Secret
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.ids import CollectorId, new_id
from vakr.health.collector_check import check_collector
from vakr.health.model import Status
from vakr.inventory.reads import all_devices
from vakr.ports.clock import SystemClock

__all__ = ["root"]
PRIMARY = "https://vakr-east.example.net"


def primary(root: Path) -> None:
    """Make the install the node East, with one device.

    Args:
        root: Install root.

    Returns:
        None

    Raises:
        None
    """
    (root / "etc/vakr/config.toml").write_text("config_version = 1  # keep me\n")
    opened = store(root)
    with sqlite_uow_factory(opened)() as uow:
        east = uow.collectors.add(s.collector("east"))
        uow.devices.add(s.device("r1", tags=frozenset(), groups=frozenset()))
        uow.commit()
    opened.close()
    be(root, east.id)


def step(text: str, number: int) -> list[str]:
    """Return one printed step as the arguments of ``vakr``.

    Args:
        text: The output of ``vakr collector add``.
        number: The step.

    Returns:
        list[str]: What follows ``sudo vakr``.

    Raises:
        AssertionError: If there is no such step.
    """
    found = re.search(rf"^  {number}\. (?:There: |Here: )?sudo vakr (.+)$", text, re.MULTILINE)
    assert found is not None, text
    return shlex.split(found[1])


def test_mpos013_add_prints_steps_that_work_on_both_nodes(
    root: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """MPOS-013, E.90 #1, #4: the printed commands, run as they are, give both nodes one record.

    Args:
        root: The primary's install root.
        tmp_path_factory: Makes the new node's.
        monkeypatch: Switches between the two.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    primary(root)
    code, text = run(capsys, "collector", "add", "west", "--start", "off", "--position", "site-b")
    assert code == 0, text
    assert step(text, 3) == ["config", "edit", "credentials.toml"]
    west = ids(root)["west"]
    opened = store(root)
    service = ReplicationTokenService(sqlite_uow_factory(opened), SystemClock())
    (token,) = re.findall(r"vkr_[A-Za-z0-9_-]+", text)
    assert service.validate(Secret(token)) is not None
    with sqlite_uow_factory(opened)() as uow:
        (device,) = all_devices(uow)
        assert device.mode_at(west) is CollectorMode.OFF
    opened.close()
    assert token not in run(capsys, "collector", "list")[1]

    other = tmp_path_factory.mktemp("west")
    for folder in ("etc/vakr/conf.d", "var/lib/vakr"):
        (other / folder).mkdir(parents=True)
    config = other / "etc/vakr/config.toml"
    config.write_text("config_version = 1  # keep me\n")
    config.chmod(0o640)
    dropin = other / "etc/vakr/conf.d/10-place.toml"
    dropin.write_text('[node]\nposition = "old"\n')
    monkeypatch.setenv("VAKR_ROOT", str(other))
    asked = [PRIMARY if a == "https://PRIMARY" else a for a in step(text, 1)]
    code, said = run(capsys, *asked)
    assert (code, "Go on with the next step" in said) == (0, True), said
    found = load_effective_config(other / "etc/vakr")
    node = node_settings(found)
    assert (node.role, node.position, node.primary_url) == ("peer", "site-b", PRIMARY)
    assert found.get("scheduler.collector_name") == "west"
    assert 'position = "site-b"' in dropin.read_text()  # where it takes effect
    assert ("# keep me" in config.read_text(), config.stat().st_mode & 0o777) == (True, 0o640)
    path = identity_path(other / "var/lib/vakr")
    assert (load_identity(path), path.stat().st_mode & 0o777) == (west, 0o640)
    before = {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in (config, dropin, path)}
    code, said = run(capsys, *asked)
    assert (code, "Nothing to change" in said) == (0, True), said
    assert {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in before} == before
    meta = _opened(other)  # its first start: the record of the primary
    mine = resolve_identity(sqlite_uow_factory(meta), other / "var/lib/vakr", "west", "site-b")
    meta.close()
    assert (mine.id, mine.name, mine.position) == (west, "west", "site-b")


def test_mpos013_the_way_back_is_one_command_on_the_primary(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-013, E.90 #4: ``--peer-url`` sets where the peer is, and an empty one removes it.

    Args:
        root: Install root.
        monkeypatch: Gives the admin's password.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    primary(root)
    text = run(capsys, "collector", "add", "west")[1]
    asked = ["https://vakr-west.example.net" if a == "https://PEER" else a for a in step(text, 7)]
    assert step(text, 5)[:4] == ["replication", "token", "create", "east"]
    assert text.count("sudo install -D -m 0640 -o root -g vakr /dev/stdin ") == 2  # steps 2 and 6
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    code, said = run(capsys, *asked)  # no admin is there yet: it asks for none
    assert (code, said) == (0, "Set node.peer_url = https://vakr-west.example.net; restart "
                            "vakr.target to apply.\n")  # fmt: skip
    settings = node_settings(load_effective_config(root / "etc/vakr"))
    assert settings.peer_url == "https://vakr-west.example.net"
    password = new_password()
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{password}\n{password}\n"))
    assert run(capsys, "setup", "--role", "primary", "--position", "east")[0] == 0  # the admin
    code, said = run(capsys, *asked)  # one is there, and that is no mistake
    assert (code, said) == (0, "Nothing to change in the settings: node.peer_url = "
                            "https://vakr-west.example.net.\n")  # fmt: skip
    code, said = run(capsys, "setup", "--peer-url", "")
    assert (code, said.startswith("Set node.peer_url = '' (this node asks no")) == (0, True), said
    assert node_settings(load_effective_config(root / "etc/vakr")).peer_url == ""


def _opened(root: Path) -> SqliteMetadataStore:
    """Make and open the metadata database of a node.

    Args:
        root: Install root.

    Returns:
        SqliteMetadataStore: The store.

    Raises:
        None
    """
    metadata_migrations(root / "var/lib/vakr" / METADATA_FILE).migrate()
    return store(root)


def test_mpos013_setup_refuses_another_identity_and_writes_both_or_nothing(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-013, E.90 #4: the spool and the history of a node belong to the ID that it has.

    Args:
        root: Install root.
        monkeypatch: Makes the write of the configuration fail.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    config = root / "etc/vakr/config.toml"
    config.write_text("config_version = 1\n")
    path = identity_path(root / "var/lib/vakr")
    asked = ["setup", "--role", "peer", "--position", "west", "--primary-url", PRIMARY,
             "--collector-name", "west", "--collector-id"]  # fmt: skip
    new = str(new_id(CollectorId))

    def full(*_: object) -> None:
        """Fail as a full disk does.

        Args:
            *_: The change.

        Returns:
            None

        Raises:
            OSError: Always.
        """
        raise OSError(28, "No space left on device", str(config))

    with monkeypatch.context() as broken:
        broken.setattr(node_edit, "commit", full)
        code, said = run(capsys, *asked, new)
    assert (code, "No space left on device" in said, path.exists()) == (1, True, False), said
    for wrong, why in (
        ([*asked[:-1]], "--collector-name and --collector-id go together"),
        ([*asked[:-2], "not a name", "--collector-id", new], "scheduler.collector_name must be"),
        (["setup", "--peer-url", "http://x"], "node.peer_url must be the peer's https:// address"),
    ):
        code, said = run(capsys, *wrong)
        assert (code, why in said, path.exists()) == (1, True, False), said
    be(root, held := new_id(CollectorId))
    code, said = run(capsys, *asked, new)
    why = f"this node's collector is {held}, not {new}, so nothing was changed"
    assert (code, why in said) == (1, True), said
    assert (load_identity(path), config.read_text()) == (held, "config_version = 1\n")
    assert os.access(path, os.R_OK)


def test_mpos013_add_again_start_and_the_refusals_of_a_peer(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-013, MPOS-003: a lost node, the start mode, a bad name, and a peer.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    primary(root)
    for argv, why in (
        (("add", "no name"), "1-63 letters, digits"),
        (("add", "west", "--position", "a b"), "the position must be 1 to 32 letters"),
        (("add", "west", "--lifetime", "soon"), "--lifetime must be a number of days"),
    ):
        code, text = run(capsys, "collector", *argv)
        assert (code, why in text) == (1, True), text
    assert run(capsys, "collector", "add", "west")[0] == 0
    west = ids(root)["west"]
    report(root, west, timedelta(hours=2))
    code, text = run(capsys, "collector", "add", "west")
    assert (code, f"west is there already (ID {west})" in text) == (0, True), text
    assert "Its older replication token west, made" in text
    assert str(west) in step(text, 1)
    code, text = run(capsys, "collector", "start", "west", "ping")
    assert (code, text.splitlines()) == (0, [
        "a new device gets Ping only from west",
        "  - the devices of today keep what they have"])  # fmt: skip
    (root / "etc/vakr/config.toml").write_text(
        f'config_version = 3\n[node]\nrole = "peer"\nposition = "west"\nprimary_url = "{PRIMARY}"\n'
    )
    for argv in (("add", "north"), ("start", "west", "on")):
        code, text = run(capsys, "collector", *argv)
        assert (code, PRIMARY in text) == (1, True), text


def test_mpos013_a_lost_node_may_have_another_token_and_the_answer_names_it(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-013, SEC-018, E.90 #5: after a rotation as the guide says it, then West is lost.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    primary(root)
    text = run(capsys, "collector", "add", "west")[1]
    assert ("Other tokens are in force" in text, "do step 2 alone" in text) == (False, False)
    assert run(capsys, "replication", "token", "create", "west-2026")[0] == 0
    assert run(capsys, "replication", "token", "revoke", "west")[0] == 0
    report(root, ids(root)["west"], timedelta(seconds=5))  # it runs; nobody loses a token by it
    code, text = run(capsys, "collector", "add", "west")
    assert code == 0, text
    assert "Other tokens are in force: west-2026. If the lost node used one, revoke it" in text
    assert "If its node still has its files, do step 2 alone" in text
    assert "never start the old node again" in text
    assert "Do steps 7 and 8 too if you removed `node.peer_url` here" in text


@pytest.mark.parametrize(
    "mistake",
    ["[scheduler]\ncollector_name = 5\n", "[scheduler]\nno_such_key = 1\n", "not toml [\n"],
)
def test_mpos003_a_peer_with_a_mistake_in_its_configuration_changes_no_collector(
    root: Path, capsys: pytest.CaptureFixture[str], mistake: str
) -> None:
    """MPOS-003, MPOS-013: nobody can tell there whether it is a peer; the list works on.

    Args:
        root: Install root.
        capsys: Captures output.
        mistake: What is wrong.

    Returns:
        None

    Raises:
        None
    """
    primary(root)
    assert run(capsys, "collector", "add", "west")[0] == 0
    before = run(capsys, "collector", "list")[1]
    (root / "etc/vakr/config.toml").write_text(
        f'config_version = 3\n[node]\nrole = "peer"\nposition = "west"\nprimary_url = "{PRIMARY}"\n'
        + mistake)  # fmt: skip
    for argv in (("add", "north"), ("start", "west", "ping"), ("retire", "west"), ("restore", "w")):
        code, text = run(capsys, "collector", *argv)
        assert (code, "vkr_" in text) == (1, False), text
    assert set(ids(root)) == {"east", "west"}
    code, after = run(capsys, "collector", "list")
    assert (code, before.splitlines()[-1] in after) == (0, True), after


@pytest.mark.parametrize(
    "content", ["", "{}", "[]", '{"format": "vakr-collector-identity", "version": 1}', "not json"]
)
def test_mpos013_setup_names_an_identity_file_that_can_not_be_used(
    root: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    """MPOS-013, E.90 #4: no traceback, and the file is named.

    Args:
        root: Install root.
        capsys: Captures output.
        content: What the file holds.

    Returns:
        None

    Raises:
        None
    """
    (root / "etc/vakr/config.toml").write_text("config_version = 1\n")
    path = identity_path(root / "var/lib/vakr")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    code, text = run(capsys, "setup", "--role", "peer", "--position", "west", "--primary-url",
                     PRIMARY, "--collector-name", "west", "--collector-id",
                     str(new_id(CollectorId)))  # fmt: skip
    assert (code, text) == (1, f"vakr: {path} is not a vakr collector identity file\n")
    assert path.read_text() == content


def test_mpos013_the_wrong_command_for_a_collector_says_what_it_is(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-012, E.89: one in use is not retired, and a retired one is retired already.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    primary(root)
    assert run(capsys, "collector", "add", "west")[0] == 0
    code, text = run(capsys, "collector", "restore", "west")
    assert (code, text) == (1, "vakr: west is not retired\n")
    report(root, ids(root)["west"], timedelta(hours=2))
    assert run(capsys, "collector", "retire", "west")[0] == 0
    code, text = run(capsys, "collector", "retire", "west")
    assert (code, "is retired already" in text) == (1, True), text
    code, text = run(capsys, "collector", "retire", "nowhere")
    assert (code, "no collector 'nowhere'; vakr knows east, west (retired" in text) == (1, True), (
        text
    )


def test_mpos013_check_health_names_a_collector_that_never_came(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-013, OPS-001, E.90 #7: on the primary, a day after it was added; not on a peer.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    primary(root)
    opened = store(root)
    west = s.collector_id_of(SystemClock().now_utc() - timedelta(days=2))
    with sqlite_uow_factory(opened)() as uow:
        uow.collectors.add(s.collector("west", id=west))
        uow.commit()
    opened.close()
    report(root, ids(root)["east"], timedelta(seconds=5))
    said = check_collector()
    assert said.status is Status.WARNING
    assert re.match(r"vakr has no report of west, which was added on \d{4}-.*: do", said.summary)
    assert "no report; added 2" in run(capsys, "collector", "list")[1]
    config = root / "etc/vakr/config.toml"
    text = config.read_text()
    config.write_text(f'config_version = 3\n[node]\nrole = "peer"\nposition = "x"\n'
                      f'primary_url = "{PRIMARY}"\n')  # fmt: skip
    assert check_collector().status is Status.OK  # the primary says it, where a person can act
    config.write_text(text)
    report(root, west, timedelta(days=1))
    assert check_collector().status is Status.OK


def test_mpos013_the_commands_read_the_file_and_the_address_of_the_other_node(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-013, E.90 #3, #8: a start mode looks at ``inventory.toml``, and retire at ``peer_url``.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    primary(root)
    assert run(capsys, "collector", "add", "west")[0] == 0
    assert run(capsys, "setup", "--peer-url", "https://vakr-west.example.net")[0] == 0
    file = root / "etc/vakr/inventory.toml"
    file.write_text('config_version = 1\n[[devices]]\nname = "b"\naddress = "192.0.2.22"\n'
                    'collectors_off = ["west"]\n')  # fmt: skip
    code, text = run(capsys, "collector", "start", "east", "off")
    assert (code, "nobody would poll 1 device of inventory.toml: b" in text) == (1, True), text
    file.write_text(file.read_text() + '[[devices]]\nname = "c"\n')  # another mistake
    code, text = run(capsys, "collector", "start", "east", "off")
    assert (code, "inventory.toml can't be used now, so vakr did not" in text) == (0, True), text
    file.write_text("config_version = 1\n")
    assert run(capsys, "collector", "start", "east", "on")[0] == 0
    report(root, ids(root)["west"], timedelta(hours=2))
    code, text = run(capsys, "collector", "retire", "west")
    assert (code, "still asks https://vakr-west.example.net" in text) == (0, True), text


def test_mpos013_the_list_of_tokens_says_whose_an_ended_one_was(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-013, SEC-018, E.90 #8: its label holds an ID, and a person reads the name.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    primary(root)
    assert run(capsys, "collector", "add", "west")[0] == 0
    assert run(capsys, "replication", "token", "create", "spare")[0] == 0
    report(root, west := ids(root)["west"], timedelta(hours=2))
    assert run(capsys, "collector", "retire", "west")[0] == 0
    lines = sorted(run(capsys, "replication", "token", "list")[1].splitlines())
    assert [line.partition("  ")[0] for line in lines] == [
        "ended, was of the collector west", "spare"]  # fmt: skip
    assert str(west) not in lines[0]
    rows = json.loads(run(capsys, "replication", "token", "list", "--json")[1])[
        "replication_tokens"
    ]
    assert {(r["ended_of"], r["live"]) for r in rows} == {("west", False), (None, True)}
