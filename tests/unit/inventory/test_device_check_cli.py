"""CLI: ``vakr device check DEVICE... [--from COLLECTOR]`` (MPOS-011, E.85).

Runs the real command against a relocated install (``VAKR_ROOT``) with a SQLite
metadata database. A thread stands in for the collector and records the
answers. Covered: one line for each collector, ``--from`` by position, the exit
status that a script can use, JSON with the API's fields, every refusal, a peer
that takes the command, and a device's text that holds a terminal escape.

Dependencies:
    pytest, threading; vakr.cli.main; the SQLite metadata adapter.

Example:
    $ uv run pytest tests/unit/inventory/test_device_check_cli.py
"""

import json
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.cli import operation_follow
from vakr.cli.main import main
from vakr.domain.catalog import Collector
from vakr.domain.check_answers import CheckAnswer, PingAnswer, SnmpAnswer
from vakr.domain.collector_retirement import retired
from vakr.domain.enums import AdminState
from vakr.domain.operations import Operation
from vakr.operations import CollectorOperations, limits
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock

type Answers = Callable[[Operation], tuple[CheckAnswer, ...]]
SEEN = SnmpAnswer(12_000, name="edge1\x1b[31m", description="Cisco IOS\r\nSoftware",
                  uptime_ticks=8_640_000, object_id="1.3.6.1.4.1.9.1.2435")  # fmt: skip


@pytest.fixture
def pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Collector, Collector]:
    """Build a relocated install with a device, a retired one, and two collectors.

    Args:
        tmp_path: Install root.
        monkeypatch: ``VAKR_ROOT`` and a fast wait.

    Returns:
        tuple[Collector, Collector]: East and west.

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    monkeypatch.setattr(limits, "WAIT_POLL_S", 0.05)
    state = tmp_path / "var/lib/vakr"
    state.mkdir(parents=True)
    (tmp_path / "etc/vakr").mkdir(parents=True)
    metadata_migrations(state / METADATA_FILE).migrate()
    store = SqliteMetadataStore(state / METADATA_FILE)
    both = s.collector("east"), s.collector("west")
    with sqlite_uow_factory(store)() as uow:
        for c in both:
            uow.collectors.add(c)
        uow.devices.add(s.device("edge1"))
        uow.devices.add(s.device("old", poll_address="192.0.2.9",
                                 own_admin_state=AdminState.RETIRED))  # fmt: skip
        uow.commit()
    store.close()
    return both


def checked(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, root: Path,
    answers: Answers, *argv: str,
) -> tuple[int, str]:  # fmt: skip
    """Run the command while a thread answers as the collector of this node does.

    Args:
        capsys: Captures output.
        monkeypatch: Starts the thread at the command's own look for a collector.
        root: The install root.
        answers: Gives the answers of a claimed check.
        *argv: Arguments after ``vakr device check``.

    Returns:
        tuple[int, str]: Exit code, and stdout plus stderr.

    Raises:
        None
    """

    def work() -> None:
        """Claim every queued check and record its answers.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        store = SqliteMetadataStore(root / "var/lib/vakr" / METADATA_FILE)
        with sqlite_uow_factory(store)() as uow:
            east = uow.collectors.get_by_name("east")
        assert east is not None
        runs = CollectorOperations(sqlite_uow_factory(store), SystemClock(), east.id)
        for op in runs.pending():
            claimed = runs.claim(op)
            assert claimed is not None
            runs.finish(claimed, answers(claimed), None)
        store.close()

    thread = threading.Thread(target=work, daemon=True)

    def reporting(_command: str) -> bool:
        """Start the collector's stand-in, and report a collector.

        Args:
            _command: The command that asks.

        Returns:
            bool: True.

        Raises:
            None
        """
        thread.start()
        return True

    monkeypatch.setattr(operation_follow, "collectors_reporting", reporting)
    code = main(["device", "check", *argv])
    thread.join(5)
    out = capsys.readouterr()
    return code, out.out + out.err


def test_mpos011_each_collector_has_a_line_and_the_exit_status_says_who_answers(
    pair: tuple[Collector, Collector], tmp_path: Path, capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """MPOS-011, E.85: 0 when every collector got a ping and SNMP, 1 when a part has a reason.

    Args:
        pair: East and west.
        tmp_path: The install root.
        capsys: Output capture.
        monkeypatch: See ``checked``.

    Returns:
        None

    Raises:
        None
    """
    east, west = pair
    good = CheckAnswer(east.id, s.T0, PingAnswer(1, 900), SEEN)
    silent = CheckAnswer(west.id, s.T0, PingAnswer(3, error="no answer to 3 pings"),
                         SnmpAnswer(error="no answer"))  # fmt: skip
    gone = CheckAnswer(west.id, s.T0, error="the other node can't be reached: timed out")
    code, out = checked(capsys, monkeypatch, tmp_path, lambda _op: (good, silent), "edge1")
    assert code == 1
    assert "queued check of edge1 (operation " in out
    assert ("\n  east: ping 0.90 ms; SNMP 12.0 ms: edge1?[31m, up 1 d, Cisco IOS Software, "
            "1.3.6.1.4.1.9.1.2435\n") in out  # fmt: skip
    assert "\n  west: no ping (no answer to 3 pings); no SNMP (no answer)\n" in out
    assert "\x1b" not in out
    code, out = checked(capsys, monkeypatch, tmp_path, lambda _op: (good, gone), "edge1", "--json")
    assert code == 1
    (row,) = json.loads(out)["operations"]
    assert (row["kind"], row["state"], row["target_id"]) == ("check", "succeeded", None)
    assert [a["position"] for a in row["answer"]] == ["east", "west"]
    assert row["answer"][0]["ping"] == {"sent": 1, "rtt_us": 900, "error": None}
    assert row["answer"][1]["error"].startswith("the other node can't be reached")
    only = CheckAnswer(west.id, s.T0, PingAnswer(2, 61_000), SEEN)
    asked: list[Operation] = []

    def from_west(op: Operation) -> tuple[CheckAnswer, ...]:
        """Note the operation, and answer for west.

        Args:
            op: The claimed check.

        Returns:
            tuple[CheckAnswer, ...]: West's answer.

        Raises:
            None
        """
        asked.append(op)
        return (only,)

    code, out = checked(capsys, monkeypatch, tmp_path, from_west, "edge1", "--from", "WEST")
    assert code == 0
    assert "\n  west: ping 61.0 ms at ping 2; SNMP 12.0 ms: " in out
    assert [op.target_id for op in asked] == [west.id]
    assert main(["inventory", "operations"]) == 0
    listed = capsys.readouterr().out
    assert "check succeeded: east: ping 0.90 ms" in listed
    store = SqliteMetadataStore(InstallPaths.under(tmp_path).state_dir / METADATA_FILE)
    with sqlite_uow_factory(store)() as uow:
        uow.collectors.update(retired(west, s.T0, s.T0.date(), ()), writer=west.managed_by)
        uow.commit()
    store.close()
    assert main(["inventory", "operations"]) == 0
    assert capsys.readouterr().out == listed  # an old answer keeps its position (MPOS-012)


def test_mpos011_refusals_a_peer_and_a_node_without_a_collector(
    pair: tuple[Collector, Collector], tmp_path: Path, capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """E.85: all or none; an unknown collector lists those there are; a peer takes a check.

    Args:
        pair: East and west.
        tmp_path: The install root.
        capsys: Output capture.
        monkeypatch: Switches the collector check.

    Returns:
        None

    Raises:
        None
    """
    assert main(["device", "check", "edge1", "old", "nosuch"]) == 1
    err = capsys.readouterr().err
    assert "nothing queued; 2 devices refused" in err
    assert "old is retired" in err
    assert "no device nosuch" in err
    assert main(["device", "check", "edge1", "--from", "north"]) == 1
    assert "no collector 'north'; vakr knows east, west" in capsys.readouterr().err
    assert main(["device", "check", *["edge1"] * 101]) == 1
    assert "name 1 to 100 devices" in capsys.readouterr().err
    (tmp_path / "etc/vakr/config.toml").write_text(
        'config_version = 1\n\n[node]\nrole = "peer"\nposition = "west"\n'
        'primary_url = "https://vakr-east.example.net"\n'
    )
    assert main(["device", "check", "edge1"]) == 3  # taken, and no collector reports
    shown = capsys.readouterr()
    assert "queued check of edge1" in shown.out
    assert "it expires 2 min after the request" in shown.err
    monkeypatch.setattr(operation_follow, "collectors_reporting", lambda _command: True)
    assert main(["device", "check", "edge1", "--timeout", "1"]) == 3
    assert "still queued after 1 s" in capsys.readouterr().err
    assert pair[0].name == "east"
