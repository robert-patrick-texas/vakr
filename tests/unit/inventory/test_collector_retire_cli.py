"""CLI: ``vakr collector list``, ``retire``, ``restore``, and the health check (MPOS-012, E.89).

Dependencies:
    pytest; the install of ``test_device_cli``.

Example:
    $ uv run pytest tests/unit/inventory/test_collector_retire_cli.py
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.test_collector_cli import add
from tests.unit.inventory.test_device_cli import root, run, store
from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetry,
    SqliteTelemetryStore,
    telemetry_migrations,
)
from vakr.app.collector.checkpoint import save_checkpoint
from vakr.app.collector.identity import identity_path
from vakr.app.collector.problems import TROUBLE_FILE, TroubleReport, write_trouble
from vakr.domain.ids import BatchId, CollectorId, new_id
from vakr.domain.paging import PageRequest
from vakr.domain.timestamps import to_epoch_us
from vakr.health import collector_running
from vakr.health.collector_check import check_collector
from vakr.health.model import Status
from vakr.ingest.fileops import FileOps
from vakr.lifecycle.update.units import Unit
from vakr.service.units import COLLECTOR

__all__ = ["root"]


def ids(root: Path) -> dict[str, CollectorId]:
    """Return the IDs of the collectors in use.

    Args:
        root: Install root.

    Returns:
        dict[str, CollectorId]: By name.

    Raises:
        None
    """
    opened = store(root)
    try:
        with sqlite_uow_factory(opened)() as uow:
            return {c.name: c.id for c in uow.collectors.list_page(PageRequest()).items}
    finally:
        opened.close()


def be(root: Path, collector: CollectorId) -> None:
    """Make the install the node of a collector.

    Args:
        root: Install root.
        collector: The collector.

    Returns:
        None

    Raises:
        None
    """
    data = {"format": "vakr-collector-identity", "version": 1, "collector_id": str(collector)}
    save_checkpoint(data, identity_path(root / "var/lib/vakr"))


def report(root: Path, collector: CollectorId, ago: timedelta) -> None:
    """Store a health report of a collector.

    Args:
        root: Install root; its telemetry database is made when missing.
        collector: The collector.
        ago: How long ago it reported.

    Returns:
        None

    Raises:
        None
    """
    path = root / "var/lib/vakr" / TELEMETRY_FILE
    telemetry_migrations(path).migrate()
    opened = SqliteTelemetryStore(path)
    try:
        at = datetime.now(UTC) - ago
        SqliteTelemetry(opened).writer.write_batch(new_id(BatchId), [samples.health(collector, at)])
    finally:
        opened.close()


def test_mpos012_the_commands_list_retire_and_restore(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-012, SEC-018: by name, by position, and by the name that it had; refusals say why.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    add(root, "a")
    found = ids(root)
    be(root, found["east"])
    code, text = run(capsys, "collector", "retire", "west")
    assert (code, "can't read when west last reported" in text) == (1, True), text
    report(root, found["west"], timedelta(minutes=3))
    code, text = run(capsys, "collector", "retire", "west")
    assert (code, "west reported in the last 10 minutes; stop it first" in text) == (1, True), text
    code, text = run(capsys, "collector", "retire", "east")
    assert (code, "a node can't retire its own" in text) == (1, True), text
    code, text = run(capsys, "collector", "retire", "north")
    assert (code, "no collector 'north'; vakr knows east, west" in text) == (1, True), text
    (root / "var/lib/vakr" / TELEMETRY_FILE).unlink()
    report(root, found["west"], timedelta(hours=2))

    code, text = run(capsys, "collector", "list")
    (head, east, west) = text.splitlines()
    assert (code, head.split()) == (
        0,
        ["NAME", "POSITION", "STATE", "ON", "PING", "ONLY", "OFF", "NEW", "DEVICES", "ID"],
    )
    assert east.split()[:4] == ["east", "(this", "node)", "east"]
    assert ("waits for its first report" in east, "silent since" in west) == (True, True)
    assert west.split()[-5:] == ["1", "0", "0", "on", str(found["west"])]

    code, text = run(capsys, "collector", "retire", "West", "--json")
    gone = json.loads(text)
    assert (code, gone["name"].startswith("west (retired 20"), gone["version"]) == (0, True, 2)
    code, text = run(capsys, "collector", "list", "--json")
    last = json.loads(text)["collectors"][-1]
    assert (last["id"], last["standing"], last["devices_on"]) == (
        str(found["west"]), "retired", None)  # fmt: skip
    assert "retired since" in run(capsys, "collector", "list")[1]
    code, text = run(capsys, "device", "collector", "west", "off", "a", "--dev")
    assert (code, "no collector 'west'; vakr knows east" in text) == (1, True), text
    code, text = run(capsys, "collector", "restore", "west")
    assert (code, text.splitlines()[0]) == (
        0, "restored west; the choices made for it count again")  # fmt: skip
    assert ids(root) == found


def test_mpos003_a_peer_refuses_both(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """MPOS-003, MPOS-012: the refusal names the primary; the list works there.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    add(root)
    (root / "etc/vakr/config.toml").write_text(
        'config_version = 3\n[node]\nrole = "peer"\nprimary_url = "https://192.0.2.20"\n'
    )
    for action in ("retire", "restore"):
        code, text = run(capsys, "collector", action, "west")
        assert (code, "192.0.2.20" in text) == (1, True), text
    assert run(capsys, "collector", "list")[0] == 0


def test_mpos012_check_health_warns_of_a_retired_collector_that_runs(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """MPOS-012, OPS-001, E.95: on each node while it runs; one that was stopped is no alarm.

    Args:
        root: Install root.
        capsys: Captures output.
        monkeypatch: Plays systemd for the stop.

    Returns:
        None

    Raises:
        None
    """
    add(root)
    found = ids(root)
    be(root, found["east"])
    report(root, found["west"], timedelta(hours=2))
    assert (check_collector().status, check_collector().summary) == (Status.OK, "no report yet")
    assert run(capsys, "collector", "retire", "west")[0] == 0
    assert check_collector().status is Status.OK
    report(root, found["west"], timedelta(seconds=20))  # it runs on, or somebody started it
    said = check_collector()
    assert (said.status, "still reports; stop vakr-collector on its node" in said.summary) == (
        Status.WARNING, True)  # fmt: skip
    assert "still runs: stop it" in run(capsys, "collector", "list")[1]
    trouble = TroubleReport(str(found["east"]), to_epoch_us(datetime.now(UTC)), "overloaded",
                            ("the spool is 95% full",))  # fmt: skip
    spool = root / "var/lib/vakr/spool" / str(found["east"])
    spool.mkdir(parents=True)
    write_trouble(spool, trouble, FileOps())
    both = check_collector()  # this node's own trouble comes first, and hides nothing
    assert both.status is Status.WARNING
    assert both.summary.startswith("overloaded: the spool is 95% full; west (retired ")
    (spool / TROUBLE_FILE).unlink()
    be(root, found["west"])
    said = check_collector()
    assert (said.status, "so it polls nothing; stop vakr-collector here" in said.summary) == (
        Status.WARNING, True)  # fmt: skip
    own = root / "var/lib/vakr/spool" / str(found["west"])  # somebody stopped it 10 minutes ago
    own.mkdir(parents=True)
    then = to_epoch_us(datetime.now(UTC) - timedelta(minutes=10))
    write_trouble(own, TroubleReport(str(found["west"]), then, "unavailable"), FileOps())
    unit = Unit("inactive", "disabled", "success", "0")
    monkeypatch.setattr(collector_running, "ask_systemd", lambda _units: {COLLECTOR: unit})
    said = check_collector()
    assert (said.status, said.summary) == (Status.OK, "no report for 600 s")
