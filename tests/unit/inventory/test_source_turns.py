"""What happens meanwhile: a person, the timer and an admin at the same time (E.43 #2, #14, #19).

A question may wait for minutes, and so may a pull. Each test changes something in the
middle and looks at what is written after it.

Dependencies:
    pytest; tests.unit.inventory.source_cli_kit, test_source_sync.

Example:
    $ uv run pytest tests/unit/inventory/test_source_turns.py
"""

import fcntl
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.unit.inventory.source_cli_kit import configure, run
from tests.unit.inventory.source_small import device, doc
from tests.unit.inventory.source_worlds import NOW, pulled
from tests.unit.inventory.test_source_sync import AUTO, Terminal, auto, says, states
from vakr.adapters.memory import memory_uow_factory
from vakr.cli import inventory_sync
from vakr.cli.main import main
from vakr.health import source_check
from vakr.health.model import Status
from vakr.health.source_check import check_source, timer_problem
from vakr.inventory.source import apply_kept, files
from vakr.inventory.source.kept import read_record
from vakr.inventory.source.terms import Terms
from vakr.lifecycle.update.units import Unit
from vakr.ports.clock import ManualClock
from vakr.service.units import INVENTORY_SERVICE, INVENTORY_TIMER

__all__ = ["auto"]
LATER = "2026-12-13T13:30:00Z"
PEER = '[node]\nposition = "west"\nrole = "peer"\nprimary_url = "https://east.example.net:8443"\n'


class Slow(Terminal):
    """A person who answers yes, after something else happened."""

    def __init__(self, meanwhile: Callable[[], object]) -> None:
        """Take what happens first.

        Args:
            meanwhile: Runs before the answer.

        Returns:
            None

        Raises:
            None
        """
        super().__init__("y\n")
        self.meanwhile = meanwhile

    def readline(self, size: int = -1, /) -> str:
        """Let it happen, then answer.

        Args:
            size: As ``StringIO`` has it.

        Returns:
            str: ``y``.

        Raises:
            None
        """
        self.meanwhile()
        return super().readline(size)


def test_e43_an_answer_never_puts_an_older_bundle_back(
    auto: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #2, #14: hirdir is put right and the timer applies it, while a person is asked.

    Args:
        auto: Install root.
        capsys: Captures output.
        monkeypatch: Puts a person at the terminal.

    Returns:
        None

    Raises:
        None
    """

    def put_right() -> None:
        """Correct the mistake in hirdir, and let the timer take it.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        says(auto, 7, generated_at=LATER)
        assert main(["inventory", "sync", "--unattended"]) == 0

    says(auto, 6, (1, 2), generated_at="2026-12-13T12:30:00Z")
    run(capsys, "pull")
    monkeypatch.setattr("sys.stdin", Slow(put_right))
    code, _, err = run(capsys, "apply")
    assert (code, "a newer bundle was applied while you answered" in err) == (1, True)
    assert states(capsys) == ["enabled"] * 7
    assert (read_record(auto / "var/lib/vakr").applied_from or "").startswith("2026-12-13T13:30")


def test_cfg022_another_device_that_would_stop_asks_again(
    auto: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #14: an admin starts a device meanwhile, of which the question said nothing.

    Args:
        auto: Install root.
        capsys: Captures output.
        monkeypatch: Puts a person at the terminal.

    Returns:
        None

    Raises:
        None
    """
    assert main(["device", "set", "r3", "--admin-state", "disabled", "--dev"]) == 0
    says(auto, 6, (1, 2, 3))
    run(capsys, "pull")
    start = ["device", "set", "r3", "--admin-state", "enabled", "--dev"]
    monkeypatch.setattr("sys.stdin", Slow(lambda: main(start)))
    code, _, err = run(capsys, "apply")
    assert (code, "stop 2 of the 5 devices" in err) == (1, True)
    assert "the inventory changed while you answered, and now it would stop 3 of the 6" in err
    assert states(capsys) == ["enabled"] * 6


def test_cfg022_yes_is_no_answer_for_a_bundle_that_came_after_the_plan(
    auto: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #14: the timer brought another bundle since; the person reads the plan again.

    Args:
        auto: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    says(auto, 6, (1, 2))
    run(capsys, "pull")
    run(capsys, "plan")
    says(auto, 6, range(1, 7), generated_at=LATER)
    assert run(capsys, "sync", "--unattended")[0] == 1
    code, _, err = run(capsys, "apply", "--yes")
    assert (code, "stop 6 of the 6" in err, "Read `vakr inventory plan` again" in err) == (
        1, True, True)  # fmt: skip
    assert "newer than the one that you planned last" in err
    assert states(capsys) == ["enabled"] * 6
    assert "note:" not in run(capsys, "plan")[1]
    assert run(capsys, "apply", "--yes")[0] == 0
    assert states(capsys) == ["disabled"] * 6


@pytest.mark.parametrize(
    ("change", "code", "says_so"),
    [
        (AUTO + PEER, 0, "nothing to do: "),
        (AUTO.replace('"auto"', '"review"'), 0, "a person applies the changes"),
        ("config_version = 5\n", 0, "nothing to do: no inventory source"),
    ],
)
def test_e43_what_changes_during_a_pull_counts(
    auto: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
    change: str, code: int, says_so: str,
) -> None:  # fmt: skip
    """E.43 #19: a slow pull ends on a peer, or after a person chose to apply by hand.

    Args:
        auto: Install root.
        capsys: Captures output.
        monkeypatch: Changes the configuration during the pull.
        change: The configuration then.
        code: The exit status.
        says_so: Part of the output.

    Returns:
        None

    Raises:
        None
    """
    pull = inventory_sync.pull_now

    def slow(*args: Any) -> Any:
        """Pull, and change the configuration before it is over.

        Args:
            *args: As ``pull_now`` has them.

        Returns:
            Any: The bundle.

        Raises:
            PullError: If the pull failed.
        """
        bundle = pull(*args)
        configure(auto, change.format(bundle=auto / "bundle.json"))
        return bundle

    says(auto, 7, (1,))
    monkeypatch.setattr(inventory_sync, "pull_now", slow)
    done, out, _ = run(capsys, "sync", "--unattended")
    assert (done, says_so in out) == (code, True)
    assert states(capsys) == ["enabled"] * 6


def test_e43_a_wrong_setting_and_a_crash_are_not_silent(
    auto: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #14: whatever ends the hourly run, the health check warns and says why.

    Args:
        auto: Install root.
        capsys: Captures output.
        monkeypatch: Makes a step crash.

    Returns:
        None

    Raises:
        None
    """
    state, good = auto / "var/lib/vakr", (auto / "etc/vakr/config.toml").read_text()
    configure(auto, good.replace('["192.0.2.0/24"]', "[]"))
    assert check_source().summary.startswith("nothing is pulled from hirdir: inventory.source.app")
    assert run(capsys, "sync", "--unattended")[0] == 1
    assert "list the networks" in (read_record(state).error or "")
    found = check_source()
    assert (found.status, "list the networks" in found.summary) == (Status.WARNING, True)
    configure(auto, good)
    assert check_source().status is Status.WARNING  # until a pull works

    def crash(*_: object) -> None:
        """Fail as a mistake in vakr does.

        Args:
            *_: Ignored.

        Returns:
            None

        Raises:
            KeyError: Always.
        """
        raise KeyError("x")

    for step, words in (
        ("pull_now", "the last pull from hirdir failed: an error in vakr (KeyError)"),
        ("apply_kept", "nothing: the apply failed: an error in vakr (KeyError)"),
    ):
        assert run(capsys, "sync", "--unattended")[0] == 0
        assert check_source().status is Status.OK
        with monkeypatch.context() as patched:
            patched.setattr(inventory_sync, step, crash)
            with pytest.raises(KeyError):
                main(["inventory", "sync", "--unattended"])
        assert words in check_source().summary


def test_e43_a_small_plan_needs_no_person_and_the_share_holds_by_hand(
    auto: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #14: without a terminal, only a plan over the share is refused.

    Args:
        auto: Install root.
        capsys: Captures output.
        monkeypatch: Takes the terminal away.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr("sys.stdin", None)
    says(auto, 6, (1,))
    run(capsys, "pull")
    assert run(capsys, "apply")[0] == 0
    configure(auto, AUTO.format(bundle=auto / "bundle.json") + "auto_stop_percent = 40\n")
    says(auto, 6, (1, 2, 3))
    run(capsys, "pull")
    assert run(capsys, "apply")[0] == 0  # 2 of 5
    assert states(capsys).count("disabled") == 3


def test_e43_plan_works_where_the_account_cannot_write(
    auto: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43: which bundle was planned can't be remembered then, and that stops nothing.

    Args:
        auto: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    folder = auto / "var/lib/vakr/inventory"
    folder.chmod(0o500)
    try:
        code, out, err = run(capsys, "plan")
    finally:
        folder.chmod(0o750)
    assert (code, "hirdir" in out, err) == (0, True, "")


@pytest.mark.parametrize(
    ("timer", "run_state", "result", "status", "auto_on", "says_so"),
    [
        ("active", "inactive", "success", "0", True, None),
        ("inactive", "inactive", "success", "0", True, "vakr-inventory.timer is off"),
        ("inactive", "failed", "timeout", "15", False, None),  # off on purpose
        ("active", "failed", "exit-code", "1", True, None),  # the record says why
        ("active", "failed", "exit-code", "4", True, None),
        ("active", "failed", "oom-kill", "9", True, "the hourly run failed (oom-kill)"),
        ("active", "failed", "timeout", "15", False, "the hourly run failed (timeout)"),
    ],
)
def test_e43_the_health_check_asks_systemd_what_the_run_cannot_say(
    monkeypatch: pytest.MonkeyPatch, timer: str, run_state: str, result: str, status: str,
    auto_on: bool, says_so: str | None,
) -> None:  # fmt: skip
    """E.43 #14: a timer that is off with ``auto``, and a run that systemd ended.

    Args:
        monkeypatch: Answers for systemd.
        timer: The timer's state.
        run_state: The service's state.
        result: Why the service's last run ended.
        status: Its exit status.
        auto_on: ``inventory.source.apply`` is ``auto``.
        says_so: Part of the warning.

    Returns:
        None

    Raises:
        None
    """
    units = {INVENTORY_TIMER: Unit(timer, "enabled", "success", "0"),
             INVENTORY_SERVICE: Unit(run_state, "static", result, status)}  # fmt: skip
    monkeypatch.setattr(source_check, "ask_systemd", lambda _: units)
    said = timer_problem(auto=auto_on)
    assert (said is None) if says_so is None else (says_so in (said or ""))
    monkeypatch.setattr(source_check, "ask_systemd", lambda _: None)
    assert timer_problem(auto=True) is None


def test_e43_the_health_check_shows_a_timer_that_is_off(
    auto: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #14: as a warning, where everything else is well.

    Args:
        auto: Install root.
        monkeypatch: Answers for systemd.

    Returns:
        None

    Raises:
        None
    """
    assert auto.exists()
    off = Unit("inactive", "disabled", "success", "0")
    monkeypatch.setattr(
        source_check, "ask_systemd", lambda _: {INVENTORY_TIMER: off, INVENTORY_SERVICE: off}
    )
    found = check_source()
    assert (found.status, "enable --now vakr-inventory.timer" in found.summary) == (
        Status.WARNING, True)  # fmt: skip


def test_e43_one_apply_at_a_time_until_it_is_remembered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #14: the lock is held while the plan is written, and while the node notes it.

    Args:
        tmp_path: A state directory.
        monkeypatch: Looks at the lock at both moments.

    Returns:
        None

    Raises:
        None
    """
    held = []

    def look(step: Callable[..., Any]) -> Callable[..., Any]:
        """Wrap a step, and try to take the lock as another command would.

        Args:
            step: The step.

        Returns:
            Callable[..., Any]: The step, which notes whether the lock was held.

        Raises:
            None
        """

        def wrapped(*args: Any) -> Any:
            """Try the lock, then do the step.

            Args:
                *args: The step's.

            Returns:
                Any: The step's.

            Raises:
                None
            """
            with (tmp_path / files.FOLDER / files.APPLY_LOCK_FILE).open("ab") as other:
                try:
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    held.append(False)
                except BlockingIOError:
                    held.append(True)
            return step(*args)

        return wrapped

    for name in ("apply_bundle", "applied"):
        monkeypatch.setattr(apply_kept, name, look(getattr(apply_kept, name)))
    bundle, clock = pulled(doc(devices=[device(1, "r1", "192.0.2.1")])), ManualClock(NOW)
    asked = (memory_uow_factory(), bundle, Terms(), "cli:netops", clock, lambda _: None)
    apply_kept.apply_kept(tmp_path, *asked)
    assert held == [True, True]
    (tmp_path / "file").write_text("")
    with pytest.raises(ValueError, match="this node can't remember an apply"):
        apply_kept.apply_kept(tmp_path / "file", *asked)
