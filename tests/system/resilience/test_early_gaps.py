"""Tests of ``early_gaps.py``, which runs the gaps report without its settle time (E.92).

The resilience test judges the product by ``vakr acceptance gaps``, so a wrapper that changed
nothing, or that hid a gap, would make that test pass for no reason. These tests run the real
report, with the real time replaced as the wrapper replaces it, over telemetry with a known gap.

Dependencies:
    pytest: The test runner.
    tests.unit.query.acceptance_testkit: Telemetry with a known answer slot by slot.

Example:
    $ uv run pytest tests/system/resilience/test_early_gaps.py
"""

from datetime import timedelta

import pytest

from tests.system.resilience import early_gaps
from tests.unit.query.acceptance_testkit import OK, T0, Fleet
from vakr.query import acceptance
from vakr.query.acceptance_limits import SETTLE
from vakr.query.acceptance_request import AcceptanceRequest
from vakr.query.acceptance_views import AcceptanceReport, CollectorGaps, Verdict

NOW = T0 + timedelta(hours=2)
LOST = (116, 117)
"""Slots of one minute without a record or a reason: they end two minutes before ``NOW``."""


def report_through(monkeypatch: pytest.MonkeyPatch, seconds: int | None) -> AcceptanceReport:
    """Return the gaps report at ``NOW``, run through the wrapper or as it is.

    Args:
        monkeypatch: Puts the report's own time back after the test.
        seconds: The settle time the wrapper gets; ``None`` runs the report without it.

    Returns:
        AcceptanceReport: The report.

    Raises:
        None
    """
    fleet = Fleet(rollups=False)
    fleet.run(fleet.device("rtr"), T0, 120, lambda slot: None if slot in LOST else OK)
    fleet.health(T0, 120)
    reports: list[AcceptanceReport] = []

    def command(argv: list[str]) -> int:
        """Stand in for ``vakr``: run the report over the fleet.

        Args:
            argv: The arguments the wrapper passed on.

        Returns:
            int: 0.

        Raises:
            None
        """
        assert argv == ["acceptance", "gaps"]
        reports.append(fleet.queries(NOW).gaps(AcceptanceRequest(timedelta(hours=1))))
        return 0

    monkeypatch.setattr(acceptance, "SETTLE", SETTLE)
    monkeypatch.setattr(early_gaps, "main", command)
    if seconds is None:
        command(["acceptance", "gaps"])
    else:
        assert early_gaps.run(seconds, ["acceptance", "gaps"]) == 0
    return reports[0]


def test_the_wrapper_ends_the_window_earlier_before_now_and_finds_the_newest_gap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MVP-ACC-10: a gap of two minutes ago fails the report at once, not after five minutes.

    Args:
        monkeypatch: See ``report_through``.

    Returns:
        None

    Raises:
        None
    """
    early = report_through(monkeypatch, 45)
    assert early.window_end == NOW - timedelta(seconds=45)
    (section,) = early.collectors
    assert isinstance(section, CollectorGaps)
    assert (early.verdict, section.unexplained) == (Verdict.FAIL, 1)


def test_without_the_wrapper_the_report_still_waits_five_minutes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.35: the product's own settle time stays, and the newest gap is not in its window yet.

    Args:
        monkeypatch: See ``report_through``.

    Returns:
        None

    Raises:
        None
    """
    late = report_through(monkeypatch, None)
    assert late.window_end == NOW - timedelta(minutes=5)
    assert late.verdict is Verdict.PASS


def test_the_wrapper_stops_when_the_report_has_no_such_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A report that keeps its five minutes would leave out the last scenario, so it never runs.

    Args:
        monkeypatch: Takes the time away, as a renamed constant would.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.delattr(acceptance, "SETTLE")
    with pytest.raises(SystemExit, match="no SETTLE"):
        early_gaps.run(45, ["acceptance", "gaps"])
