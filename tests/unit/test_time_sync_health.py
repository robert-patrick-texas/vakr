"""SVC-007: ``vakr doctor`` and ``vakr check health`` report the host's time sync (E.52).

``timedatectl`` answers whether the kernel's clock is synchronized. Each
answer, and each way of getting none, gives one fixed line; the question
has a time limit, and nothing but a clock out of step warns.

Dependencies:
    pytest; vakr.health; vakr.cli.main.

Example:
    $ uv run pytest tests/unit/test_time_sync_health.py
"""

from collections.abc import Sequence

import pytest

from vakr.cli.main import main
from vakr.health import registry, time_check
from vakr.health.model import Status
from vakr.lifecycle.update.process import RunResult


def _answer(monkeypatch: pytest.MonkeyPatch, result: RunResult, asked: list[float]) -> None:
    """Make ``timedatectl`` give one answer.

    Args:
        monkeypatch: Replaces the command runner.
        result: What it says.
        asked: Receives the time limit of each question.

    Returns:
        None

    Raises:
        None
    """

    def run(argv: Sequence[str], *, timeout: float, **_: object) -> RunResult:
        """Answer for timedatectl.

        Args:
            argv: The question.
            timeout: Its time limit.
            **_: Other options.

        Returns:
            RunResult: The answer.

        Raises:
            None
        """
        assert tuple(argv) == ("/usr/bin/timedatectl", "show", "--property=NTPSynchronized")
        asked.append(timeout)
        return result

    monkeypatch.setattr(time_check, "run_command", run)


@pytest.mark.parametrize(
    ("result", "status", "summary"),
    [
        (RunResult(0, "NTPSynchronized=yes\n"), Status.OK, "the clock is synchronized"),
        (RunResult(0, "NTPSynchronized=no\n"), Status.WARNING,
         "the clock is not synchronized, so poll times may be wrong; see `timedatectl status`"),
        (RunResult(127), Status.OK, "not known: this host has no timedatectl"),
        (RunResult(124), Status.OK, "not known: timedatectl did not answer within 2 s"),
        (RunResult(1, "", "System has not been booted with systemd"), Status.OK,
         "not known: timedatectl gave no answer"),
        (RunResult(0, "NTPSynchronized=maybe\n"), Status.OK,
         "not known: timedatectl gave no answer"),
    ],
)  # fmt: skip
def test_svc007_each_answer_gives_one_line(
    monkeypatch: pytest.MonkeyPatch, result: RunResult, status: Status, summary: str
) -> None:
    """SVC-007, E.52: synchronized, not, and no answer, each within the time limit.

    Args:
        monkeypatch: Replaces the command runner.
        result: What timedatectl says.
        status: The status expected.
        summary: The line expected; never the command's own words.

    Returns:
        None

    Raises:
        None
    """
    asked: list[float] = []
    _answer(monkeypatch, result, asked)
    assert time_check.check_time_sync() == (time_check.CheckResult("time_sync", status, summary))
    assert asked == [2.0]


def test_svc007_doctor_shows_the_time_sync_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """SVC-007: ``vakr doctor`` prints it among the shared checks, and a warning counts.

    Args:
        monkeypatch: Replaces the command runner and the other checks.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    _answer(monkeypatch, RunResult(0, "NTPSynchronized=no\n"), [])
    assert time_check.check_time_sync in registry.CHECKS
    monkeypatch.setattr(registry, "CHECKS", (time_check.check_time_sync,))
    assert main(["doctor"]) == 1
    assert capsys.readouterr().out.startswith("[WARNING ] time_sync: the clock is not synchronized")
