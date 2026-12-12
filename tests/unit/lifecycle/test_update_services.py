"""The services across an update: running before, running after, on every path (UPD-006, E.14).

An update starts each service once, a refused one or a rollback twice more,
and systemd allows five starts in ten minutes. Two refused updates in a row
used to leave both services in ``failed (start-limit-hit)`` while
self-update reported "health check: ok, updated".

Dependencies:
    tests.unit.lifecycle.helpers: ``Harness``, with faked systemd units.

Example:
    $ uv run pytest tests/unit/lifecycle/test_update_services.py
"""

from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from tests.unit.lifecycle.helpers import UNITS, FakeClock, Harness, unit_blocks
from vakr.lifecycle.update.policy import Request
from vakr.lifecycle.update.process import RunResult
from vakr.lifecycle.update.services import Services
from vakr.lifecycle.update.state import load_state
from vakr.lifecycle.update.versions import Version

V = Version.parse
COLLECTOR, API = UNITS
CLEAR = f"reset-failed {COLLECTOR} {API}"
RESTART = "try-restart vakr.target"
CHECK = "config validate"
MIGRATE = "db migrate"


def yes(question: str) -> bool:
    """Confirm every question.

    Args:
        question: Ignored prompt.

    Returns:
        bool: Always ``True``.

    Raises:
        None
    """
    del question
    return True


def _breaks(h: Harness, version: str, state: str = "failed") -> Callable[[Path], None]:
    """Make the collector stop when one version is installed, and run again on any other.

    Args:
        h: Harness, whose log of commands gets the installs too.
        version: The version on which the collector does not run.
        state: What systemd says of it then.

    Returns:
        Callable[[Path], None]: The installer's side effect.

    Raises:
        None
    """

    def on_install(package: Path) -> None:
        """Log the install and set the collector's state.

        Args:
            package: Package being installed.

        Returns:
            None

        Raises:
            None
        """
        h.runner.calls.append(package.name)
        h.runner.units[COLLECTOR] = state if version in package.name else "active"

    return on_install


def test_upd006_an_update_that_stops_a_service_is_rolled_back(harness: Harness) -> None:
    """UPD-006, UPD-T06: health says OK, but the collector that ran before does not run.

    Args:
        harness: Updater with fakes.

    Returns:
        None

    Raises:
        None
    """
    h = harness
    h.publish("7.2.0")
    h.publish("7.3.0")
    h.runner.units = dict.fromkeys(UNITS, "active")
    h.installer.on_install = _breaks(h, "7.3.0")
    outcome = h.updater.update(V("7.2.0"), Request(), yes)
    assert (outcome.status, outcome.exit_code) == ("failed", 1)
    assert outcome.message.startswith(
        f"not running after the update: {COLLECTOR} (failed, exit code 78)"
    )
    assert API not in outcome.message
    assert "rollback: reinstalled vakr_7.2.0_amd64.deb" in outcome.message
    assert load_state(h.kit.layout.state_file).failed_versions == ("7.3.0",)
    assert "update.rollback.done" in h.ids()
    # Each install and each restart starts with the counters at zero (SVC-009).
    assert h.runner.calls == [
        CHECK, CLEAR, "vakr_7.3.0_amd64.deb", CHECK, "config upgrade", "check health",
        f"reset-failed {API}", "vakr_7.2.0_amd64.deb", CHECK, MIGRATE, CLEAR, RESTART,
    ]  # fmt: skip


def test_upd006_only_a_service_that_ran_before_must_run_after(harness: Harness) -> None:
    """UPD-006, PKG-003: a service that was stopped or failing before holds no update back.

    Args:
        harness: Updater with fakes.

    Returns:
        None

    Raises:
        None
    """
    h = harness
    h.publish("7.3.0")
    h.runner.units = {COLLECTOR: "failed", API: "active"}
    h.installer.on_install = _breaks(h, "7.3.0")
    assert h.updater.update(V("7.2.0"), Request(), yes).status == "updated"
    assert ("update.services.ok", f"running after the update: {API}") in h.events
    # The collector keeps its failed state: cleared, `vakr check health` would fall silent.
    assert h.runner.calls[1] == f"reset-failed {API}"


def test_upd005_a_rollback_whose_services_stay_down_is_not_called_done(harness: Harness) -> None:
    """UPD-005, UPD-006: ``--rollback`` reports a service that did not come back.

    Args:
        harness: Updater with fakes.

    Returns:
        None

    Raises:
        None
    """
    h = harness
    h.publish("7.2.0")
    h.publish("7.3.0")
    h.runner.units = dict.fromkeys(UNITS, "active")
    assert h.updater.update(V("7.2.0"), Request(), yes).status == "updated"
    h.runner.calls.clear()
    h.installer.on_install = _breaks(h, "7.2.0", "activating")
    outcome = h.updater.rollback(V("7.3.0"), yes)
    assert (outcome.status, outcome.exit_code) == ("failed", 1)
    assert f"not running after the rollback: {COLLECTOR} (activating)" in outcome.message
    assert h.runner.calls == [CLEAR, "vakr_7.2.0_amd64.deb", CHECK, MIGRATE, CLEAR, RESTART]
    assert "update.rollback.incomplete" in h.ids()


def test_upd_t07_a_mistake_in_a_file_stops_the_update_before_anything_changes(
    harness: Harness,
) -> None:
    """UPD-T07, E.14 decision 8: the services run, but a restart would stop them.

    Somebody saved a mistake, or ``apt`` installed a release that refuses a
    file. The installed release then refuses it too, so a rollback would
    end with both releases down.

    Args:
        harness: Updater with fakes.

    Returns:
        None

    Raises:
        None
    """
    h = harness
    h.publish("7.3.0")
    h.runner.units = dict.fromkeys(UNITS, "active")
    h.runner.codes[CHECK] = 78
    timer = Request(if_newer=True, unattended=True)
    outcome = h.updater.update(V("7.2.0"), timer, yes)
    assert (outcome.status, outcome.exit_code) == ("refused", 1)
    assert "a restart would stop the services that run now" in outcome.message
    assert "start check failed (exit 78)" in outcome.message
    assert (h.installer.installed, h.http.downloads()) == ([], [])
    assert h.runner.calls == [CHECK]
    assert load_state(h.kit.layout.state_file).result == "never"  # the last good one stays known
    assert "update.refused" in h.ids()
    assert h.updater.update(V("7.3.0"), timer, yes).status == "up-to-date"


def test_upd_t07_with_no_service_running_the_update_may_be_the_cure(harness: Harness) -> None:
    """UPD-T07: a release that takes the files can be installed when nothing is left to stop.

    Args:
        harness: Updater with fakes.

    Returns:
        None

    Raises:
        None
    """
    h = harness
    h.publish("7.3.0")
    h.runner.codes[CHECK] = 78
    h.installer.on_install = lambda _package: h.runner.codes.clear()
    assert h.updater.update(V("7.2.0"), Request(), yes).status == "updated"


@pytest.mark.parametrize(
    ("command", "said"),
    [(CHECK, "start check failed (exit 78)"), (MIGRATE, "db migrate failed (exit 78)")],
)
def test_upd_t07_a_rollback_never_restarts_onto_files_or_a_schema_that_the_release_refuses(
    harness: Harness, command: str, said: str
) -> None:
    """UPD-T07, UPD-005: what still runs goes on, and the summary says what to correct.

    The restored database may be older than the reinstalled release, after
    an installation that was never finished.

    Args:
        harness: Updater with fakes.
        command: What fails after the restore.
        said: How the summary says it.

    Returns:
        None

    Raises:
        None
    """
    h = harness
    h.publish("7.2.0")
    h.publish("7.3.0")
    h.runner.units = dict.fromkeys(UNITS, "active")
    assert h.updater.update(V("7.2.0"), Request(), yes).status == "updated"
    h.runner.calls.clear()
    h.runner.codes[command] = 78
    outcome = h.updater.rollback(V("7.3.0"), yes)
    assert outcome.status == "failed"
    assert said in outcome.message
    assert h.runner.calls[-1] == command  # no limit cleared, and no restart


def test_upd006_a_service_that_was_not_restarted_does_not_run_the_new_release(
    harness: Harness,
) -> None:
    """UPD-006: ``active`` is not enough, the run must be a new one.

    Args:
        harness: Updater with fakes.

    Returns:
        None

    Raises:
        None
    """
    h = harness
    h.publish("7.3.0")
    h.runner.units = dict.fromkeys(UNITS, "active")
    h.installer.restart = lambda: None
    outcome = h.updater.update(V("7.2.0"), Request(), yes)
    assert outcome.status == "failed"
    assert f"{COLLECTOR} (active, but not restarted)" in outcome.message


def test_upd006_no_answer_from_systemd_is_said(harness: Harness) -> None:
    """UPD-006: an update goes on when systemd can't say what runs, with a warning.

    Args:
        harness: Updater with fakes.

    Returns:
        None

    Raises:
        None
    """
    h = harness
    h.publish("7.3.0")
    h.runner.answers = False
    assert h.updater.update(V("7.2.0"), Request(), yes).status == "updated"
    assert "update.services.unknown" in h.ids()


def _services(clock: FakeClock, states: Sequence[str], settle_s: float) -> Services:
    """Build the check for one unit whose state changes each second.

    Args:
        clock: Fake time.
        states: The state in each second; the last one stays.
        settle_s: How long the unit may take to come up.

    Returns:
        Services: Ready to ask.

    Raises:
        None
    """

    def run(argv: Sequence[str], **_options: object) -> RunResult:
        """Answer ``systemctl show`` for the current second.

        Args:
            argv: Command.
            _options: Runner options, ignored.

        Returns:
            RunResult: The state.

        Raises:
            None
        """
        assert (argv[0], argv[1], argv[3:]) == ("systemctl", "show", ("a.service",))
        state = states[min(int(clock.now), len(states) - 1)]
        return RunResult(0, unit_blocks({"a.service": state})) if state else RunResult(124)

    return Services(run, "systemctl", ("a.service",), settle_s, clock, clock.sleep)


@pytest.mark.parametrize(
    ("states", "settle_s", "down", "seconds"),
    [
        (["active"], 30, (), 5),
        (["active"], 0, (), 5),  # 0 checks once, then watches like any other
        (["failed"], 0, ("a.service (failed, exit code 78)",), 0),
        (["activating"] * 12 + ["active"], 30, (), 16),  # systemd tried again after 10 s
        (["failed"], 30, ("a.service (failed, exit code 78)",), 30),
        ((["active"] * 3 + ["activating"] * 10) * 4, 30, ("a.service (activating)",), 30),
        ([""], 2, ("a.service (unknown)",), 2),
        (["activating/start-pre"] * 60 + ["active"], 30, (), 64),  # slow, but within its limit
        (["activating/start"], 30, ("a.service (activating)",), 180),
        (["activating/auto-restart"], 30, ("a.service (activating)",), 30),
    ],
    ids=[
        "steady",
        "steady-0",
        "down-0",
        "second-try",
        "down",
        "crash-loop",
        "no-answer",
        "slow-start",
        "endless-start",
        "between-tries",
    ],
)
def test_e14_a_service_counts_as_running_after_five_seconds_in_a_row(
    states: list[str], settle_s: int, down: tuple[str, ...], seconds: int
) -> None:
    """E.14: up for 5 s in a row is running; down once the settle time is over is not.

    Args:
        states: What systemd says each second.
        settle_s: ``update.health_settle_seconds``.
        down: What the check reports.
        seconds: How long it takes.

    Returns:
        None

    Raises:
        None
    """
    clock = FakeClock()
    assert _services(clock, states, settle_s).stopped({"a.service": "0"}) == down
    assert clock.now == seconds
    assert _services(clock, states, settle_s).stopped({}) == ()
