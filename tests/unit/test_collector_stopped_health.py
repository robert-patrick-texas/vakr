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
from vakr.health import collector_running
from vakr.health.collector_check import STALE_S, check_collector
from vakr.health.collector_running import TARGET
from vakr.health.model import Status
from vakr.ingest.fileops import FileOps
from vakr.lifecycle.update.units import Unit
from vakr.ports.clock import SystemClock
from vakr.service.units import COLLECTOR

OLD_ID = "01929b4a-0000-7000-8000-0000000000a1"
NEW_ID = "01929b4a-0000-7000-8000-0000000000a2"
ENABLE = f"sudo systemctl enable --now {COLLECTOR} {TARGET}"
SEE = f"see `sudo journalctl -u {COLLECTOR}`"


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


def _systemd_says(
    monkeypatch: pytest.MonkeyPatch, state: str | None, enabled: str = "", *,
    target: str = "enabled", **more: str,
) -> None:  # fmt: skip
    """Play systemd.

    Args:
        monkeypatch: Replaces the question.
        state: The collector's state; ``None`` on a host without systemd.
        enabled: Its enablement.
        target: The enablement of ``vakr.target``.
        **more: Other fields of the collector's ``Unit``.

    Returns:
        None

    Raises:
        None
    """
    found = None if state is None else {
        COLLECTOR: Unit(state, enabled, **{"result": "success", "status": "0"} | more),
        TARGET: Unit("inactive", target, "success", "0"),
    }  # fmt: skip
    monkeypatch.setattr(collector_running, "ask_systemd", lambda _units: found)


@pytest.mark.parametrize("last", ["healthy", "unavailable", "degraded"])
@pytest.mark.parametrize(
    ("state", "enabled", "command"),
    [
        ("inactive", "enabled", f"run `sudo systemctl start {COLLECTOR}`"),
        ("deactivating", "enabled", f"run `sudo systemctl start {COLLECTOR}`"),
        ("inactive", "disabled", f"run `{ENABLE}`"),
        ("inactive", "masked", f"run `sudo systemctl unmask {COLLECTOR}`, then `{ENABLE}`"),
        ("inactive", "masked-runtime",
         f"run `sudo systemctl unmask --runtime {COLLECTOR}`, then `{ENABLE}`"),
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
        root: The node, whose new collector was stopped some seconds ago.
        monkeypatch: Plays systemd.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, OLD_ID, 900_000)
    _reported(root, NEW_ID, 20)
    _systemd_says(monkeypatch, "inactive", "enabled")
    assert check_collector().status is Status.OK


@pytest.mark.parametrize(
    ("unit", "said"),
    [
        (("failed", "disabled", {"result": "exit-code", "status": "78"}),
         f"{COLLECTOR} failed (exit code 78), so no device is polled; the last report of the "
         f"collector is 10 min old; {SEE}, then run `{ENABLE}`"),
        (("inactive", "enabled", {"target": "disabled"}),
         f"{COLLECTOR} does not run, so no device is polled; the last report of the collector is "
         f"10 min old; run `{ENABLE}`"),
        (("activating", "enabled", {"restarts": "4"}),
         f"systemd has tried 4 times to start {COLLECTOR} again, and no device is polled; the last "
         f"report of the collector is 10 min old; {SEE}"),
        (("active", "enabled", {"since": "1"}),
         f"{COLLECTOR} runs, but it sends no report; the last report of the collector is 10 min "
         f"old; {SEE}"),
    ],
    ids=["failed and disabled", "the target is disabled", "starts in vain", "runs and is silent"],
)  # fmt: skip
def test_ops_t03_each_way_to_poll_nothing_has_its_words(
    root: Path, monkeypatch: pytest.MonkeyPatch, unit: tuple[str, str, dict[str, str]], said: str
) -> None:
    """OPS-T03, E.95: the line gives what systemd knows, and a command that helps.

    Args:
        root: The node.
        monkeypatch: Plays systemd; the host is up for an hour.
        unit: The collector's state, its enablement, and more of what systemd says.
        said: The sentence.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, NEW_ID, 600)
    monkeypatch.setattr("vakr.lifecycle.update.units.time.monotonic", lambda: 3600.0)
    _systemd_says(monkeypatch, unit[0], unit[1], **unit[2])
    assert (check_collector().status, check_collector().summary) == (Status.WARNING, said)


@pytest.mark.parametrize(
    "more", [{"job": "18166"}, {"state": "activating", "restarts": "2"},
             {"state": "active", "since": "3500000000"}],
    ids=["its start waits for the network", "its second try", "active for 100 s"],
)  # fmt: skip
def test_ops_t03_the_first_minutes_of_a_boot_are_no_alarm(
    root: Path, monkeypatch: pytest.MonkeyPatch, more: dict[str, str]
) -> None:
    """OPS-T03, E.95: after hours off the last report is old, and the collector is on its way.

    Args:
        root: The node.
        monkeypatch: Plays systemd; the host is up for an hour.
        more: What systemd says.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, NEW_ID, 36_000)
    monkeypatch.setattr("vakr.lifecycle.update.units.time.monotonic", lambda: 3600.0)
    said = {"state": "inactive"} | more
    _systemd_says(monkeypatch, said.pop("state"), "enabled", **said)
    assert check_collector().status is Status.OK


@pytest.mark.parametrize("old_folder", [False, True])
def test_ops_t03_a_report_from_the_future_hides_no_stop(
    root: Path, monkeypatch: pytest.MonkeyPatch, old_folder: bool
) -> None:
    """OPS-T03: the clock was ahead and was set back; the collector stopped since.

    Args:
        root: The node.
        monkeypatch: Plays systemd.
        old_folder: Whether the report from the future is another collector's.

    Returns:
        None

    Raises:
        None
    """
    _reported(root, OLD_ID, -36_000)
    if old_folder:
        _reported(root, NEW_ID, 7200)
    _systemd_says(monkeypatch, "inactive", "enabled")
    found = check_collector()
    assert found.status is Status.WARNING
    assert ("is 2 h old" if old_folder else "has a time 9 h 59 min ahead of this") in found.summary


def test_ops_t03_a_stopped_peer_may_have_been_retired_without_hearing_it(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OPS-T03, MPOS-012: only a running collector copies the metadata, so the line names both ways.

    Args:
        root: The node.
        monkeypatch: Plays systemd.

    Returns:
        None

    Raises:
        None
    """
    (root / "etc/vakr/config.toml").write_text(
        'config_version = 3\n[node]\nrole = "peer"\nposition = "west"\n'
        'primary_url = "https://192.0.2.20"\n'
    )
    _reported(root, NEW_ID, 600)
    _systemd_says(monkeypatch, "inactive", "disabled")
    said = check_collector().summary
    assert said.endswith(f"run `{ENABLE}`, or remove vakr here if this collector was retired")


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
