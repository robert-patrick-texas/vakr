"""Gaps while the collector runs and its results are not stored (MVP-ACC-10, E.95).

A collector that runs while the store takes nothing sends no health report that anyone can
read, as one that stopped. The gaps report must not call the one the other.

Dependencies:
    pytest; tests.unit.query.acceptance_testkit; vakr.query.acceptance_*; a real spool.

Example:
    $ uv run pytest tests/unit/query/test_acceptance_waiting.py
"""

from datetime import timedelta
from pathlib import Path

import pytest

from tests.unit.ingest.spool_testkit import COLLECTOR, interface_samples, run, spool_settings
from tests.unit.query.acceptance_testkit import MINUTE, NOT_ATTEMPTED, OK, T0, Fleet, SlotPlan
from vakr.cli.acceptance_stores import _spool_reader
from vakr.domain.errors import StorageError
from vakr.domain.ids import WorkerId, new_id
from vakr.domain.timestamps import to_epoch_us
from vakr.ingest.inspect import waiting_us
from vakr.ingest.spool import Spool
from vakr.ports.clock import ManualClock
from vakr.query.acceptance_evidence import SpoolEvidence
from vakr.query.acceptance_request import AcceptanceRequest
from vakr.query.acceptance_views import AcceptanceReport, CollectorGaps, Verdict

NOW = T0 + timedelta(hours=6, minutes=5)
SIX_HOURS = AcceptanceRequest(timedelta(hours=6))


def _us(minute: float) -> int:
    """Return a minute of the window as epoch microseconds.

    Args:
        minute: Minutes after ``T0``.

    Returns:
        int: The time.

    Raises:
        None
    """
    return to_epoch_us(T0 + minute * MINUTE)


def _section(report: AcceptanceReport) -> tuple[CollectorGaps, set[tuple[str, int, int]]]:
    """Return the only collector's section, and its rows as ``(cause, slots, start minute)``.

    Args:
        report: The report.

    Returns:
        tuple[CollectorGaps, set[tuple[str, int, int]]]: Both.

    Raises:
        None
    """
    (section,) = report.collectors
    assert isinstance(section, CollectorGaps)
    return section, {(r.cause, r.slots, int((r.start - T0) / MINUTE)) for r in section.rows}


def _silent_from(minute: int) -> Fleet:
    """Build a device and a collector of which nothing is stored from a minute on.

    Args:
        minute: The first minute without a poll and a health report.

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    f = Fleet(rollups=False)
    f.run(f.device("core1"), T0, minute)
    f.health(T0, minute, worker=new_id(WorkerId))
    return f


def test_mvp_acc10_polls_that_wait_in_the_spool_are_no_stop_and_no_pass() -> None:
    """MVP-ACC-10, E.95: with the store locked, the report says storage and is incomplete.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = _silent_from(340)
    f.waiting = (_us(340), _us(365))
    report = f.queries(NOW).gaps(SIX_HOURS)
    section, rows = _section(report)
    assert rows == {("storage", 20, 340)}
    assert (section.unexplained, report.verdict) == (0, Verdict.INCOMPLETE)
    evidence = next(c for c in section.checks if c.name == "evidence")
    assert "20 polls may still wait in the spool" in evidence.detail


def test_mvp_acc10_what_waits_counts_whatever_the_node_calls_its_collector() -> None:
    """MVP-ACC-10, E.95: the spool folder has the collector's ID, and its name may have changed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = _silent_from(340)
    f.waiting = (_us(340), _us(365))
    assert f.queries(NOW, local="new-name").gaps(SIX_HOURS).verdict is Verdict.INCOMPLETE


def test_mvp_acc10_a_slow_poll_as_the_lock_began_waits_too() -> None:
    """MVP-ACC-10, E.95: a poll may start 30 s late and run 90 s, so its record comes later.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = _silent_from(340)
    f.waiting = (_us(341.5), _us(365))  # the slot of minute 340 wrote 90 s later
    assert _section(f.queries(NOW).gaps(SIX_HOURS))[1] == {("storage", 20, 340)}


def test_mvp_acc10_a_stored_poll_whose_samples_wait_is_no_lost_sample() -> None:
    """MVP-ACC-10, E.95: a full batch may end inside a poll: its record is stored first.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = Fleet(rollups=False)
    device = f.device("core1")
    f.interface(device, "Gi1")
    split = SlotPlan(icmp=False, snmp=None, sampled=frozenset())
    f.run(device, T0, 341, lambda k: split if k == 340 else OK)
    f.health(T0, 340, worker=new_id(WorkerId))
    lost = f.queries(NOW).gaps(SIX_HOURS)
    assert lost.verdict is Verdict.FAIL  # with nothing in the spool, the samples are gone
    f.waiting = (_us(340.2), _us(365))
    section, rows = _section(f.queries(NOW).gaps(SIX_HOURS))
    assert rows == {("storage", 1, 340), ("storage", 19, 341)}
    assert section.verdict is Verdict.INCOMPLETE
    detail = next(c for c in section.checks if c.name == "evidence").detail
    assert "20 polls may still wait" in detail  # each poll once, not each of its subjects


@pytest.mark.parametrize("edge", ["start", "end"])
@pytest.mark.parametrize("restarted", [False, True])
def test_mvp_acc10_a_window_that_cuts_a_silence_says_what_a_longer_one_says(
    edge: str, restarted: bool
) -> None:
    """MVP-ACC-10, E.95: the worker on the other side of the edge counts.

    Args:
        edge: Which edge of the window lies in the silence.
        restarted: Whether another worker reports after it.

    Returns:
        None

    Raises:
        None
    """
    f = Fleet(rollups=False)
    device, first = f.device("core1"), new_id(WorkerId)
    second = new_id(WorkerId) if restarted else first
    begin, silent, again, end = (-60, -10, 20, 365) if edge == "start" else (0, 350, 361, 365)
    f.run(device, T0 + begin * MINUTE, silent - begin)
    f.health(T0 + begin * MINUTE, silent - begin, worker=first)
    f.run(device, T0 + again * MINUTE, end - again)
    f.health(T0 + again * MINUTE, end - again, worker=second)
    report = f.queries(NOW).gaps(SIX_HOURS)
    cause = "collector_stopped" if restarted else "unexplained"
    assert {c for c, _slots, _start in _section(report)[1]} == {cause}
    assert report.verdict is (Verdict.PASS if restarted else Verdict.FAIL)


def test_mvp_acc10_a_stop_after_the_last_record_that_waits_is_a_stop() -> None:
    """MVP-ACC-10, E.95: what waits explains the polls up to the newest record, and no more.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = _silent_from(320)
    f.waiting = (_us(320), _us(329.5))
    report = f.queries(NOW).gaps(SIX_HOURS)
    assert _section(report)[1] == {("storage", 10, 320), ("collector_stopped", 30, 330)}
    assert report.verdict is Verdict.INCOMPLETE


def test_mvp_acc10_a_collector_that_stopped_still_reads_as_stopped() -> None:
    """MVP-ACC-10: with nothing in the spool, silence is a stop, as before.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    report = _silent_from(340).queries(NOW).gaps(SIX_HOURS)
    assert _section(report)[1] == {("collector_stopped", 20, 340)}
    assert report.verdict is Verdict.PASS


@pytest.mark.parametrize(
    ("restarted", "recorded", "cause", "verdict"),
    [
        (False, False, "unexplained", Verdict.FAIL),
        (True, False, "collector_stopped", Verdict.PASS),
        (False, True, "collector_busy", Verdict.PASS),  # it stalled, and says so (SCHED-017)
    ],
    ids=["lost while it ran", "stopped", "stalled"],
)
def test_mvp_acc10_a_silence_of_one_worker_is_no_stop(
    restarted: bool, recorded: bool, cause: str, verdict: Verdict
) -> None:
    """MVP-ACC-10, E.95: the worker that reports after the silence says whether it ran.

    Args:
        restarted: Whether another worker reports after the silence.
        recorded: Whether the scheduler recorded the slots as not attempted.
        cause: The cause to name.
        verdict: The report's verdict.

    Returns:
        None

    Raises:
        None
    """
    f = Fleet(rollups=False)
    f.run(f.device("core1"), T0, 360,
          lambda k: (NOT_ATTEMPTED if recorded else None) if 200 <= k < 210 else OK)  # fmt: skip
    first = new_id(WorkerId)
    f.health(T0, 200, worker=first)
    f.health(T0 + 210 * MINUTE, 150, worker=new_id(WorkerId) if restarted else first)
    report = f.queries(NOW).gaps(SIX_HOURS)
    assert _section(report)[1] == {(cause, 10, 200)}
    assert report.verdict is verdict


def test_e95_the_reader_finds_what_waits_in_a_real_spool(tmp_path: Path) -> None:
    """E.95: the oldest and the newest record after the consumer offset, over several segments.

    Args:
        tmp_path: The spool root.

    Returns:
        None

    Raises:
        None
    """
    folder = tmp_path / str(COLLECTOR)
    settings = spool_settings(tmp_path, fsync_records=1)  # the clock stands still

    async def fill() -> None:
        """Append three batches, 10 minutes apart.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        for minute in (0, 10, 20):  # each start of the collector begins a segment
            spool = Spool(settings, COLLECTOR, clock=ManualClock(T0 + minute * MINUTE))
            await spool.open()
            await spool.append(interface_samples(2, start=T0))
            await spool.close()

    assert _spool_reader(tmp_path)(COLLECTOR) == SpoolEvidence()  # the partner's has no folder here
    run(fill())
    assert waiting_us(folder) == (_us(0), _us(20))
    assert _spool_reader(tmp_path)(COLLECTOR).waiting == (_us(0), _us(20))
    assert _spool_reader(None)(COLLECTOR) == SpoolEvidence()


@pytest.mark.parametrize("gone", [False, True], ids=["refused", "deleted meanwhile"])
def test_e95_a_segment_that_cannot_be_read_is_an_error_and_no_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gone: bool
) -> None:
    """E.95: a report that could not look does not say that nothing waits.

    Args:
        tmp_path: The spool root.
        monkeypatch: Makes the segment unreadable, for root too.
        gone: Whether the ingester deleted it after the list was read, which is no error.

    Returns:
        None

    Raises:
        None
    """
    folder = tmp_path / str(COLLECTOR)
    folder.mkdir()
    (folder / "seg-00000000000000000001.spool").write_bytes(b"\x00" * 100)
    opened = Path.open

    def refuse(path: Path, *args: object, **kwargs: object) -> object:
        """Refuse to open the segment.

        Args:
            path: The file.
            *args: As ``Path.open``.
            **kwargs: As ``Path.open``.

        Returns:
            object: Any other file.

        Raises:
            OSError: For the segment.
        """
        if path.suffix == ".spool":
            raise FileNotFoundError if gone else PermissionError
        return opened(path, *args, **kwargs)  # ty: ignore[no-matching-overload]

    monkeypatch.setattr(Path, "open", refuse)
    if gone:
        assert _spool_reader(tmp_path)(COLLECTOR).waiting is None
        return
    with pytest.raises(StorageError, match="cannot read the spool"):
        _spool_reader(tmp_path)(COLLECTOR)
