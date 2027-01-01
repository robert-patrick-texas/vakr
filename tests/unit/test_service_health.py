"""The ``services`` health check: systemd gave up on a vakr service (OPS-001, OPS-T01, E.27).

systemd is played by a fake that answers as ``systemctl show`` does on
Ubuntu 26.04; ``packaging/container/systemd-upgrade-test.sh`` asks the real one.

Dependencies:
    pytest; vakr.health.service_check; vakr.cli.cmd_check.

Example:
    $ uv run pytest tests/unit/test_service_health.py
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

import pytest

from vakr.cli import cmd_check
from vakr.cli.selfupdate_extras import health_hook
from vakr.health import next_start, registry, service_check
from vakr.health.lifecycle_checks import check_update
from vakr.health.model import CheckResult, Status
from vakr.lifecycle.update.process import RunResult
from vakr.lifecycle.update.state import UpdateState, save_state
from vakr.service.units import COLLECTOR, SYSTEMCTL, UNITS, UPDATE_SERVICE, UPDATE_TIMER

API = UNITS[1]
FAILED_78 = ("failed", "enabled", "exit-code", "78")
SAVED = "configuration invalid: invalid inventory file: 1 problem"
"""What the check of the saved files finds in these tests (E.50)."""
RUNNING = ("active", "enabled", "success", "0")


class FakeSystemd:
    """Answers ``systemctl show`` for a few units.

    Attributes:
        units: State, enablement, result, and exit status by unit name; a unit
            that is not there answers as one that is not installed.
        broken: The answer when systemd cannot be asked, or ``None``.
        asked: Every command, with its time limit.
    """

    def __init__(self) -> None:
        """Start with both services running.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.units: dict[str, tuple[str, str, str, str]] = dict.fromkeys(UNITS, RUNNING)
        self.broken: RunResult | None = None
        self.asked: list[tuple[str, float]] = []

    def __call__(self, argv: Sequence[str], *, timeout: float) -> RunResult:
        """Answer one command.

        Args:
            argv: Command.
            timeout: Time limit.

        Returns:
            RunResult: What ``systemctl show`` prints.

        Raises:
            None
        """
        assert argv[:2] == (SYSTEMCTL, "show")
        self.asked.append((argv[0], timeout))
        blocks = []
        for unit in argv[3:]:
            state, enabled, result, status = self.units.get(unit, ("inactive", "", "success", "0"))
            blocks.append(f"Id={unit}\nActiveState={state}\nUnitFileState={enabled}\n"
                          f"Result={result}\nExecMainStatus={status}\n")  # fmt: skip
        return self.broken or RunResult(0, "\n".join(blocks))


@pytest.fixture
def systemd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeSystemd:
    """Relocate an installed node on which systemd runs.

    Args:
        tmp_path: Temporary directory.
        monkeypatch: Relocates the paths and replaces the command runner.

    Returns:
        FakeSystemd: Its units, both running.

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    (tmp_path / "run/systemd/system").mkdir(parents=True)
    fake = FakeSystemd()
    monkeypatch.setattr(service_check, "run_command", fake)
    found = CheckResult(next_start.NAME, Status.WARNING,
                        f"{next_start.REFUSES}{SAVED}; {next_start.HINT}")  # fmt: skip
    monkeypatch.setattr(next_start, "check_next_start", lambda: found)
    return fake


@pytest.mark.parametrize(
    ("status", "step"),
    [
        (Status.OK, "the saved files pass, so the cause may be a database schema; "
                    "run `sudo vakr db status`, then "),
        (Status.UNKNOWN, "run `sudo vakr config validate`, and `sudo vakr db status` for a "
                         "database schema, then "),
    ],
)  # fmt: skip
def test_e50_exit_78_names_the_cause_and_the_command_that_shows_it(
    systemd: FakeSystemd, monkeypatch: pytest.MonkeyPatch, status: Status, step: str
) -> None:
    """E.50, OPS-T01: a refusal that the saved files don't explain points at the schema.

    Args:
        systemd: The node's units.
        monkeypatch: Replaces the check of the saved files.
        status: What that check found.
        step: The start of the next step.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(next_start, "check_next_start",
                        lambda: CheckResult(next_start.NAME, status, ""))  # fmt: skip
    systemd.units[COLLECTOR] = FAILED_78
    found = service_check.check_services()
    assert found.summary == (
        f"{COLLECTOR} failed (exit code 78); {step}"
        f"`sudo systemctl status {COLLECTOR}` and `sudo journalctl -u {COLLECTOR}`"
    )


@pytest.mark.parametrize(
    ("result", "status", "reason", "step"),
    [
        ("exit-code", "78", "exit code 78", f"{SAVED}; run `sudo vakr config validate`, then "),
        ("exit-code", "1", "exit code 1", "see "),
        ("exit-code", "0", "exit-code", "see "),  # ExecStartPre failed, so no main process ran
        ("start-limit-hit", "15", "start-limit-hit", "see "),  # 15: the signal of its last stop
        ("oom-kill", "9", "oom-kill", "see "),
    ],
)
def test_ops_t01_a_failed_service_is_critical_with_its_reason_and_the_next_step(
    systemd: FakeSystemd, result: str, status: str, reason: str, step: str
) -> None:
    """OPS-T01: CRITICAL names the service, systemd's reason, and what to run.

    Args:
        systemd: The node's units.
        result: systemd's result.
        status: Exit status, or the signal's number.
        reason: How the check says it.
        step: The start of the next step.

    Returns:
        None

    Raises:
        None
    """
    systemd.units[COLLECTOR] = ("failed", "enabled", result, status)
    found = service_check.check_services()
    assert (found.name, found.status) == ("services", Status.CRITICAL)
    assert found.summary == (
        f"{COLLECTOR} failed ({reason}); {step}`sudo systemctl status {COLLECTOR}` "
        f"and `sudo journalctl -u {COLLECTOR}`"
    )


def test_ops_t01_two_failed_services_share_one_line_with_one_set_of_commands(
    systemd: FakeSystemd,
) -> None:
    """OPS-001: the line stays one line, and each command names both services.

    Args:
        systemd: The node's units.

    Returns:
        None

    Raises:
        None
    """
    systemd.units = {COLLECTOR: FAILED_78, API: ("failed", "enabled", "start-limit-hit", "0")}
    found = service_check.check_services()
    assert found.status is Status.CRITICAL
    assert found.summary == (
        f"{COLLECTOR} failed (exit code 78), {API} failed (start-limit-hit); "
        f"{SAVED}; run `sudo vakr config validate`, then `sudo systemctl status {COLLECTOR} {API}` "
        f"and `sudo journalctl -u {COLLECTOR} -u {API}`"
    )


@pytest.mark.parametrize(
    ("unit", "summary"),
    [
        (RUNNING, "active"),
        (("inactive", "enabled", "success", "0"), "inactive"),
        (("inactive", "enabled", "exit-code", "78"), "inactive"),  # its failure was cleared
        (("activating", "enabled", "exit-code", "1"), "activating"),  # systemd tries again
        (("deactivating", "enabled", "success", "0"), "deactivating"),
        (("reloading", "enabled", "success", "0"), "reloading"),
        (("failed", "disabled", "exit-code", "78"), "failed (disabled)"),
        (("failed", "masked", "signal", "9"), "failed (masked)"),
        (("failed", "", "exit-code", "1"), "failed (not installed)"),
    ],
)
def test_ops_t01_only_failed_and_enabled_is_an_alarm(
    systemd: FakeSystemd, unit: tuple[str, str, str, str], summary: str
) -> None:
    """OPS-T01: a stop, a start, a restart, and a service nobody wants raise no alarm.

    Args:
        systemd: The node's units.
        unit: The collector, as systemd describes it.
        summary: What the check says of it.

    Returns:
        None

    Raises:
        None
    """
    systemd.units[COLLECTOR] = unit
    found = service_check.check_services()
    assert (found.status, found.summary) == (Status.OK, f"{COLLECTOR} {summary}, {API} active")


def test_ops_t01_no_systemd_and_no_answer_are_said_but_are_no_alarm(
    systemd: FakeSystemd, tmp_path: Path
) -> None:
    """OPS-T01: a container has no systemd, and a busy one gets 2 s (E.27).

    Args:
        systemd: The node's units.
        tmp_path: The node's root.

    Returns:
        None

    Raises:
        None
    """
    systemd.units[COLLECTOR] = FAILED_78
    systemd.broken = RunResult(124, "", "timed out")
    found = service_check.check_services()
    assert (found.status, found.summary) == (
        Status.OK, "not known: systemd did not answer within 2 s")  # fmt: skip
    assert systemd.asked == [(SYSTEMCTL, 2.0)]
    (tmp_path / "run/systemd/system").rmdir()
    found = service_check.check_services()
    assert (found.status, found.summary) == (Status.OK, "systemd does not run here")
    assert len(systemd.asked) == 1


def test_the_check_is_registered() -> None:
    """OPS-001: ``vakr check health`` and ``vakr doctor`` run it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert service_check.check_services in registry.CHECKS
    # An unfinished installation also makes these warn, with commands that refuse until then.
    later = (registry.check_config, registry.check_metadata_db)
    assert registry.CHECKS.index(check_update) < min(map(registry.CHECKS.index, later))


@pytest.mark.parametrize(
    ("timer", "service", "last", "status"),
    [
        ("active", "failed", "never", Status.WARNING),
        ("active", "failed", "success", Status.WARNING),
        ("inactive", "failed", "success", Status.OK),  # the timer is off: nobody waits for it
        ("active", "activating", "success", Status.OK),  # an update runs now
        ("active", "inactive", "never", Status.OK),
    ],
)
def test_upd006_a_failed_daily_run_is_a_warning_of_the_update_check(
    systemd: FakeSystemd, tmp_path: Path, timer: str, service: str, last: str, status: Status
) -> None:
    """UPD-006, OPS-T01: collection goes on, so a daily run that failed is never CRITICAL.

    Such a run may leave no update record: GitHub could not be reached, or
    systemd stopped it after its hour.

    Args:
        systemd: The node's units.
        tmp_path: The node's root.
        timer: State of the timer.
        service: State of its service.
        last: Result of the last recorded update.
        status: Expected status.

    Returns:
        None

    Raises:
        None
    """
    systemd.units[UPDATE_TIMER] = (timer, "enabled", "success", "0")
    systemd.units[UPDATE_SERVICE] = (service, "static", "exit-code", "1")
    if last != "never":
        state = UpdateState(last, "2026-12-10T19:03:22Z", "7.2.0", "7.3.0", "ok")
        save_state(tmp_path / "var/lib/vakr-update/update-state.json", state)
    found = check_update()
    assert (found.name, found.status) == ("update", status)
    said = "; the daily run failed (exit code 1); see `sudo journalctl -u vakr-update.service`"
    assert found.summary.endswith(said) is (status is Status.WARNING)
    assert service_check.check_services().status is Status.OK


def test_upd006_the_update_gate_counts_a_failed_service_unless_the_updater_watches_itself(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """UPD-006, E.14 decision 7: an older updater rolls back; this one knows what ran before.

    Args:
        monkeypatch: Supplies a failed service and the updaters' variables.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    failed = CheckResult("services", Status.CRITICAL, f"{API} failed (exit code 78)")
    monkeypatch.setattr(cmd_check, "run_checks", lambda: (failed,))
    older = ("VAKR_HEALTH_RETRY_FOR=0",)  # all that an older release's updater sets
    env = health_hook("/opt/vakr/venv/bin/vakr", 0).argv[1:-3]
    for variables, status in ((older, Status.CRITICAL), (env, Status.WARNING)):
        for variable in variables:
            monkeypatch.setenv(*variable.split("=", 1))
        assert cmd_check.run_health(argparse.Namespace()) == status.exit_code
    assert "self-update checks the services that ran before" in capsys.readouterr().out
