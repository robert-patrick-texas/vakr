"""``vakr check health`` says that the collector does not run any more (OPS-001, OPS-T03, E.95).

A collector that somebody stopped, or that a reboot did not start, polls nothing. Every
other check stays quiet then, so the ``collector`` check has to say it.

Dependencies:
    pytest; vakr.health.collector_check; vakr.app.collector.problems.

Example:
    $ uv run pytest tests/unit/test_collector_stopped_health.py
"""

from pathlib import Path

import pytest

from vakr.app.collector.problems import TroubleReport, write_trouble
from vakr.domain.timestamps import to_epoch_us
from vakr.health import collector_check
from vakr.health.collector_check import STALE_S, check_collector
from vakr.health.model import Status
from vakr.ingest.fileops import FileOps
from vakr.lifecycle.update.units import Unit
from vakr.ports.clock import SystemClock
from vakr.service.units import COLLECTOR

OLD_ID = "01929b4a-0000-7000-8000-0000000000a1"
NEW_ID = "01929b4a-0000-7000-8000-0000000000a2"


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Relocate an installed node.

    Args:
        tmp_path: Its root.
        monkeypatch: Sets ``VAKR_ROOT``.

    Returns:
        Path: The root.

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    (tmp_path / "etc/vakr").mkdir(parents=True)
    return tmp_path


def _reported(root: Path, collector: str, ago_s: float, state: str = "healthy") -> None:
    """Write a collector's last report, as its health tick does.

    Args:
        root: The node's root.
        collector: Its ID.
        ago_s: How many seconds ago.
        state: The state in it; ``unavailable`` after a clean stop.

    Returns:
        None

    Raises:
        None
    """
    spool = root / "var/lib/vakr/spool" / collector
    spool.mkdir(parents=True, exist_ok=True)
    taken = to_epoch_us(SystemClock().now_utc()) - round(ago_s * 1e6)
    write_trouble(spool, TroubleReport(collector, taken, state), FileOps())


def _systemd_says(monkeypatch: pytest.MonkeyPatch, state: str | None, enabled: str = "") -> None:
    """Play systemd.

    Args:
        monkeypatch: Replaces the question.
        state: The collector's state; ``None`` on a host without systemd.
        enabled: Its enablement.

    Returns:
        None

    Raises:
        None
    """
    found = None if state is None else {COLLECTOR: Unit(state, enabled, "success", "0")}
    monkeypatch.setattr(collector_check, "ask_systemd", lambda _units: found)


@pytest.mark.parametrize("last", ["healthy", "unavailable", "degraded"])
@pytest.mark.parametrize(
    ("state", "enabled", "command"),
    [
        ("inactive", "enabled", f"run `sudo systemctl start {COLLECTOR}`"),
        ("deactivating", "enabled", f"run `sudo systemctl start {COLLECTOR}`"),
        ("inactive", "disabled", f"run `sudo systemctl enable --now {COLLECTOR}`"),
        ("failed", "disabled", f"run `sudo systemctl enable --now {COLLECTOR}`"),
        ("inactive", "masked", f"run `sudo systemctl unmask {COLLECTOR}`, then "
                               f"`sudo systemctl enable --now {COLLECTOR}`"),
    ],
)  # fmt: skip
def test_ops_t03_a_collector_that_does_not_run_any_more_is_a_warning(
    root: Path, monkeypatch: pytest.MonkeyPatch, state: str, enabled: str, command: str, last: str
) -> None:
    """OPS-T03, E.95: whoever stopped it, and however clean: the check says so, and what to run.

    Args:
        root: The node.
        monkeypatch: Plays systemd.
        state: What systemd says.
        enabled: Whether it starts at boot.
        command: The end of the sentence.
        last: The state in its last report.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, NEW_ID, 600, last)
    _systemd_says(monkeypatch, state, enabled)
    found = check_collector()
    assert found.status is Status.WARNING
    assert found.summary == (
        f"{COLLECTOR} does not run, so no device is polled; "
        f"the last report of the collector is 10 min old; {command}"
    )


@pytest.mark.parametrize(
    ("state", "enabled", "why"),
    [
        ("active", "enabled", "it has just started, and reports within a minute"),
        ("activating", "enabled", "systemd starts it, or tries again"),
        ("failed", "enabled", "the services check is CRITICAL and has the reason"),
    ],
)
def test_ops_t03_a_collector_that_starts_or_that_another_check_names_is_no_second_alarm(
    root: Path, monkeypatch: pytest.MonkeyPatch, state: str, enabled: str, why: str
) -> None:
    """OPS-T03, E.95: one trouble is one alarm, and a start after a long stop is none.

    Args:
        root: The node.
        monkeypatch: Plays systemd.
        state: What systemd says.
        enabled: Whether it starts at boot.
        why: Why there is no alarm.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, NEW_ID, 3600)
    _systemd_says(monkeypatch, state, enabled)
    assert check_collector().status is Status.OK, why


def test_ops_t03_a_short_stop_is_no_alarm(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """OPS-T03: a restart or an update takes less than three reports.

    Args:
        root: The node.
        monkeypatch: Plays systemd.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, NEW_ID, STALE_S - 20, "unavailable")
    _systemd_says(monkeypatch, "inactive", "enabled")
    assert (check_collector().status, check_collector().summary) == (Status.OK, "stopped")


def test_ops_t03_the_folder_of_an_old_id_is_no_alarm(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OPS-T03, MPOS-013: a node that was built again keeps the old folder; the newest one counts.

    Args:
        root: The node.
        monkeypatch: Plays systemd.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, OLD_ID, 900_000)
    _reported(root, NEW_ID, 20)
    _systemd_says(monkeypatch, "active", "enabled")
    assert check_collector().status is Status.OK


@pytest.mark.parametrize("state", [None, "inactive"], ids=["no systemd", "no such unit"])
def test_ops_t03_without_an_answer_from_systemd_the_old_report_is_the_warning(
    root: Path, monkeypatch: pytest.MonkeyPatch, state: str | None
) -> None:
    """OPS-T03: what nobody knows is not said as known, and no command is guessed.

    Args:
        root: The node.
        monkeypatch: Plays systemd.
        state: What systemd says.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, NEW_ID, 600)
    _systemd_says(monkeypatch, state)
    found = check_collector()
    assert found.status is Status.WARNING
    assert found.summary == ("the last report of the collector is 10 min old; if it does not run, "
                             "no device is polled")  # fmt: skip


def test_ops_t03_a_retired_collector_that_was_stopped_is_told_nothing_of_a_start(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OPS-T03, MPOS-012: nobody wants it to run.

    Args:
        root: The node.
        monkeypatch: Plays systemd and the list of collectors.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, NEW_ID, 600)
    _systemd_says(monkeypatch, "inactive", "disabled")
    monkeypatch.setattr(collector_check, "own_is_retired", lambda _paths: True)
    assert "systemctl" not in check_collector().summary
