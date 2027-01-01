"""CLI: ``vakr collector add`` on the primary, and ``vakr setup`` on both nodes (MPOS-013, E.90).

Dependencies:
    pytest; the install of ``test_replication_cli`` and the helpers of the retiring.

Example:
    $ uv run pytest tests/unit/replication/test_collector_setup_cli.py
"""

import io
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
    asked = ["https://vakr-west.example.net" if a == "https://PEER" else a for a in step(text, 6)]
    assert step(text, 4)[:4] == ["replication", "token", "create", "east"]
    password = new_password()
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{password}\n{password}\n"))
    assert run(capsys, "setup", "--role", "primary", "--position", "east")[0] == 0  # the admin
    code, said = run(capsys, *asked)  # one is there, and that is no mistake now
    assert (code, said.count("\n"), "already exists" in said) == (0, 1, False), said
    settings = node_settings(load_effective_config(root / "etc/vakr"))
    assert settings.peer_url == "https://vakr-west.example.net"
    assert run(capsys, "setup", "--peer-url", "")[0] == 0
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
        "west starts ping for each device that is added later",
        "  - the devices of today keep what they have"])  # fmt: skip
    (root / "etc/vakr/config.toml").write_text(
        f'config_version = 3\n[node]\nrole = "peer"\nposition = "west"\nprimary_url = "{PRIMARY}"\n'
    )
    for argv in (("add", "north"), ("start", "west", "on")):
        code, text = run(capsys, "collector", *argv)
        assert (code, PRIMARY in text) == (1, True), text
