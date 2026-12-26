"""Collector trouble in words: reasons, one summary event a minute, tracebacks once an hour (E.44).

OBS-002, OBS-006, OPS-001, SEC-003 (E.44 #10 to #17): the reasons for a collector's state
with counts; one ``collector.faults`` event a period whatever the number of
failing devices; one traceback for each kind an hour, through the redaction
filter; each change of state logged once; ``trouble.json`` written and read
back; ``vakr check health``'s collector line; every failed step named by
``vakr collector once``.

Dependencies:
    pytest; tests.unit.app.collector.col_fakes.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_trouble.py
"""

import asyncio
import dataclasses
import io
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.app.collector.col_fakes import T0, make_device, make_target, poll_ctx
from vakr.app.collector.health import collector_reasons
from vakr.app.collector.once import OnceResult
from vakr.app.collector.once_report import render_once
from vakr.app.collector.problems import (
    PROBLEM_HOURS,
    Problem,
    ProblemList,
    TroubleReport,
    read_trouble,
    write_trouble,
)
from vakr.app.collector.tally import FaultTally
from vakr.app.collector.timers import report_trouble
from vakr.app.collector.trouble import NAMES_SHOWN, FaultPeriod, log_summary
from vakr.cli import status_render
from vakr.credentials.redact import RedactingFilter
from vakr.domain.enums import CollectorState
from vakr.domain.ids import CollectorId, ObservationId, new_id
from vakr.domain.polls import CollectorHealthObservation
from vakr.health.collector_check import judge
from vakr.health.model import Status
from vakr.ingest import CapacityState, SpoolHealth
from vakr.ingest.fileops import FileOps
from vakr.query.views import CollectorHealthView, HealthView, Reading
from vakr.scheduler.health import SchedulerSnapshot
from vakr.scheduler.machine import Phase
from vakr.scheduler.runner import PollProgress, StepRecord, run_poll
from vakr.scheduler.stats import Counters
from vakr.scheduler.steps import (
    IcmpResult,
    PollContext,
    PollSteps,
    SnmpResult,
    StepStatus,
)
from vakr.service.logs import JournalFormatter

SPOOL = SpoolHealth.empty("c1", 0, 4096)
IDLE = SchedulerSnapshot(devices=3, workers=4, busy_workers=0, waiting=0)
CID = "0190a3c4-0000-7000-8000-0000000000c1"


def raised(exc: Exception) -> Exception:
    """Raise and catch an exception, so it carries a traceback as a step's would.

    Args:
        exc: The exception.

    Returns:
        Exception: The same exception, with its traceback.

    Raises:
        None
    """
    try:
        raise exc  # noqa: TRY301 - the point is to catch it
    except Exception as caught:  # noqa: BLE001 - the point is to catch it
        return caught


def test_obs006_reasons_name_each_condition_with_counts() -> None:
    """OBS-006, E.44 #10: each condition that is not healthy has one text, with its numbers.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert collector_reasons(IDLE, SPOOL, {}, 60) == ()
    busy = dataclasses.replace(IDLE, period=Counters(capacity=3), producers_blocked=2,
                               loop_lag_us=1_200_000, draining=True)  # fmt: skip
    full = dataclasses.replace(SPOOL, state=CapacityState.EXHAUSTED, used_pct=99.6,
                               storage_available=False)  # fmt: skip
    faults = {"snmp_transport": 10, "snmp_stage2 ValidationError": 1, "a": 1, "b": 1, "c": 1}
    assert collector_reasons(busy, full, faults, 60) == (
        "capacity missed 3 polls",
        "output queue full (2 waiting)",
        "event loop 1.2 s behind (limit 1 s)",
        "14 collector-side failures in the last 60 s (snmp_transport 10, a 1, b 1, c 1, other 1)",
        "spool exhausted (100% full); polling paused",
        "telemetry database refuses writes",
        "stopping",
    )
    errors = dataclasses.replace(IDLE, period=Counters(step_errors=2))
    critical = dataclasses.replace(SPOOL, state=CapacityState.CRITICAL, used_pct=91.0)
    assert collector_reasons(errors, critical, {}, 60) == (
        "2 step errors in the last 60 s", "spool critical (91% full)",
    )  # fmt: skip
    one = dataclasses.replace(IDLE, period=Counters(capacity=1, step_errors=1))  # E.73 #3
    assert collector_reasons(one, SPOOL, {}, 60) == (
        "capacity missed 1 poll", "1 step error in the last 60 s",
    )  # fmt: skip


def test_obs002_one_summary_event_names_at_most_five_of_1000_devices(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """OBS-002, E.44 #11, #13: 1,000 failing devices make one event, with five names.

    Args:
        caplog: Captured log records.

    Returns:
        None

    Raises:
        None
    """
    period = FaultPeriod()
    for i in range(1000):
        period.add("snmp_stage2 ValidationError", f"stack-{i}.example.net")
    with caplog.at_level(logging.INFO, logger="vakr.collector"):
        log_summary(period, 60)
        log_summary(FaultPeriod(), 60)  # a quiet period logs nothing
    events = [r for r in caplog.records if getattr(r, "event_id", "") == "collector.faults"]
    assert len(events) == 1
    text = events[0].getMessage()
    assert text.startswith(
        "1000 collector-side failures in the last 60 s "
        "(snmp_stage2 ValidationError 1000); devices: stack-0.example.net"
    )
    assert text.endswith("stack-4.example.net and 995 more")
    assert text.count("example.net") == NAMES_SHOWN
    assert len(text) < 300


def test_obs002_one_traceback_for_each_kind_an_hour(caplog: pytest.LogCaptureFixture) -> None:
    """OBS-002, E.44 #16: a kind's traceback is logged once an hour; another kind has its own.

    Args:
        caplog: Captured log records.

    Returns:
        None

    Raises:
        None
    """
    now = [0.0]
    tally = FaultTally(now_us=lambda: 0, monotonic=lambda: now[0])
    ctx = poll_ctx(make_target(make_device(1)))
    with caplog.at_level(logging.INFO, logger="vakr.collector"):
        for _ in range(1000):
            tally.step_error("snmp_stage2", ctx, raised(ValueError("bad value")))
        tally.step_error("snmp_stage1", ctx, raised(ValueError("bad value")))
        now[0] = 3599.0
        tally.step_error("snmp_stage2", ctx, raised(ValueError("bad value")))
        now[0] = 3600.0
        tally.step_error("snmp_stage2", ctx, raised(ValueError("bad value")))
    traces = [r.getMessage() for r in caplog.records
              if getattr(r, "event_id", "") == "collector.step_failed"]  # fmt: skip
    assert len(traces) == 3
    assert traces[0].startswith("snmp_stage2 ValueError on dev001; traceback")
    assert "Traceback" in traces[0]
    assert "ValueError: bad value" in traces[0]
    period = tally.take_period()
    assert period.counts == {"snmp_stage2 ValueError": 1002, "snmp_stage1 ValueError": 1}
    assert list(period.devices) == ["dev001"]
    assert tally.take_period().total == 0


def test_sec003_the_traceback_passes_the_redaction_filter() -> None:
    """SEC-003, E.44 #16: a secret in the exception's message never reaches the journal.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JournalFormatter())
    handler.addFilter(RedactingFilter(lambda: ["not-a-real-community"]))
    logger = logging.getLogger("vakr.collector")
    logger.addHandler(handler)
    try:
        tally = FaultTally(now_us=lambda: 0)
        exc = raised(RuntimeError("session failed for community not-a-real-community"))
        tally.step_error("snmp_stage1", poll_ctx(make_target(make_device(1))), exc)
    finally:
        logger.removeHandler(handler)
    out = stream.getvalue()
    assert "Traceback" in out
    assert "***" in out
    assert "not-a-real-community" not in out


def test_obs002_the_runner_tells_on_error_and_survives_a_broken_reporter() -> None:
    """OBS-002, E.44 #17: a failed step is named with its device; a reporter bug costs nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    seen: list[tuple[str, str, str]] = []

    class Broken:
        """ICMP and SNMP steps that raise, as a collector bug would."""

        async def icmp(self, ctx: PollContext) -> IcmpResult:
            """Raise.

            Args:
                ctx: The poll.

            Returns:
                IcmpResult: Never.

            Raises:
                OSError: Always.
            """
            raise OSError(f"no socket for {ctx.poll_id}")

        async def stage1(self, ctx: PollContext, fallback: bool) -> SnmpResult:
            """Raise.

            Args:
                ctx: The poll.
                fallback: Ignored.

            Returns:
                SnmpResult: Never.

            Raises:
                OSError: Always.
            """
            raise OSError(f"no socket for {ctx.poll_id} ({fallback})")

        async def stage2(self, ctx: PollContext, stage1: SnmpResult) -> SnmpResult:  # noqa: ARG002
            """Never reached: Stage 1 fails.

            Args:
                ctx: The poll.
                stage1: Its Stage 1.

            Returns:
                SnmpResult: Stage 1 again.

            Raises:
                None
            """
            return stage1

    def report(phase: str, ctx: PollContext, exc: Exception) -> None:
        """Note the failure, then fail as a buggy reporter would.

        Args:
            phase: The step.
            ctx: The poll.
            exc: What the step raised.

        Returns:
            None

        Raises:
            RuntimeError: Always.
        """
        seen.append((phase, ctx.target.device.name, type(exc).__name__))
        raise RuntimeError("a reporter bug")

    steps = PollSteps(Broken(), Broken(), report)
    progress = PollProgress()
    asyncio.run(run_poll(poll_ctx(make_target(make_device(2))), steps, progress, lambda: 0))
    assert seen[0] == ("icmp", "dev002", "OSError")
    assert next((s.phase, s.status, s.error) for s in progress.steps) == (
        Phase.ICMP, StepStatus.ERROR, "OSError",
    )  # fmt: skip


def test_obs002_collector_once_names_every_failed_step() -> None:
    """OBS-002, E.44 #17: ``vakr collector once`` prints each failed step, not only ICMP's.

    The ICMP line names the ICMP step's own error; no ``Failed:`` line repeats it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    progress = PollProgress()
    progress.steps += [
        StepRecord(Phase.ICMP, StepStatus.ERROR, 0, 1, "IcmpNotSentError"),
        StepRecord(Phase.STAGE1, StepStatus.ERROR, 1, 2, "ValidationError"),
    ]
    result = OnceResult(make_target(make_device(1)), None, progress, 0.1, "vakr-east")
    lines, _ = render_once(result, T0)
    failed = [line for line in lines if line.startswith("Failed:")]
    assert failed == [
        "Failed: snmp_stage1 step (ValidationError); collector-side, not a device fault",
    ]
    assert "ICMP: no probe was sent (IcmpNotSentError); collector-side, not a device fault" in lines


def test_obs002_problems_are_bounded_in_rows_and_hours(tmp_path: Path) -> None:
    """OBS-002, E.44 #15: newest first, one row per device and kind, rows and age bounded.

    Args:
        tmp_path: The spool directory.

    Returns:
        None

    Raises:
        None
    """
    rows = ProblemList(rows=3)
    for i in range(5):
        rows.add(i, f"dev{i}", "snmp_transport")
    rows.add(10, "dev3", "snmp_transport")
    assert [(p.device, p.count) for p in rows.latest(10)] == [
        ("dev3", 2), ("dev4", 1), ("dev2", 1),
    ]  # fmt: skip
    hour = 3_600_000_000
    assert rows.latest(10 + PROBLEM_HOURS * hour + 1) == []
    report = TroubleReport(CID, 5, "degraded", ("stopping",), (Problem(4, "dev1", "x", 2),))
    write_trouble(tmp_path, report, FileOps())
    assert read_trouble(tmp_path) == report
    (tmp_path / "trouble.json").write_text('{"collector_id": "not a uuid"}')
    assert read_trouble(tmp_path) is None


def test_ops001_check_health_collector_line() -> None:
    """OPS-001, OBS-006, E.44 #19: the collector line warns with its reasons; stale is OK.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    now = 1_000_000_000
    degraded = TroubleReport(CID, now, "degraded", ("event loop 1.2 s behind (limit 1 s)",))
    result = judge(degraded, now)
    assert result.status is Status.WARNING
    assert result.summary == "degraded: event loop 1.2 s behind (limit 1 s)"
    assert judge(dataclasses.replace(degraded, state="healthy", reasons=()), now).summary == \
        "healthy"  # fmt: skip
    assert judge(dataclasses.replace(degraded, state="unavailable"), now).status is Status.OK
    stale = judge(degraded, now + 181_000_000)
    assert (stale.status, stale.summary) == (Status.OK, "no report for 181 s")


def test_obs006_state_changes_are_logged_once_and_trouble_json_follows(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """OBS-006, E.44 #12: a change of state is logged once with its reasons; the file follows.

    Args:
        tmp_path: The spool directory.
        caplog: Captured log records.

    Returns:
        None

    Raises:
        None
    """
    tally = FaultTally(now_us=lambda: 0)
    spool = SimpleNamespace(directory=tmp_path, ops=FileOps())
    service: Any = SimpleNamespace(tally=tally, parts=SimpleNamespace(spool=spool),
                                   build=SimpleNamespace(since_us=None),
                                   health_interval_s=lambda: 60.0)  # fmt: skip
    cid = new_id(CollectorId)

    def tick(state: CollectorState, reasons: tuple[str, ...]) -> None:
        """Report one health period.

        Args:
            state: The period's state.
            reasons: Its reasons.

        Returns:
            None

        Raises:
            None
        """
        obs = CollectorHealthObservation(new_id(ObservationId), cid, T0, state, "0.0.0")
        asyncio.run(report_trouble(service, obs, tally.take_period(), reasons))

    with caplog.at_level(logging.INFO, logger="vakr.collector"):
        tick(CollectorState.HEALTHY, ())
        tick(CollectorState.DEGRADED, ("stopping",))
        tick(CollectorState.DEGRADED, ("telemetry database refuses writes",))
        tick(CollectorState.HEALTHY, ())
    states = [r.getMessage() for r in caplog.records
              if getattr(r, "event_id", "") == "collector.state"]  # fmt: skip
    assert states == ["collector is degraded: stopping", "collector is healthy"]
    report = read_trouble(tmp_path)
    assert report is not None
    assert (report.collector_id, report.state, report.reasons) == (str(cid), "healthy", ())


def test_obs006_vakr_status_points_to_the_reasons() -> None:
    """OBS-006, E.44 #19: a degraded collector's header line says where to read why.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ok, age = Reading("ok", "ok"), Reading("10 s", 10)

    def health(state: str) -> HealthView:
        """Build a health view with one collector.

        Args:
            state: The collector's state.

        Returns:
            HealthView: The view.

        Raises:
            None
        """
        collector = CollectorHealthView(
            new_id(CollectorId), "east", Reading(state, state), age, age
        )
        return HealthView(ok, ok, (collector,))

    lines = status_render._health(health("degraded"), "vakr-api socket")
    assert lines[1:] == ["why: sudo vakr check health, or the Health page", "data: vakr-api socket"]
    assert len(status_render._health(health("healthy"), "")) == 1


def test_obs002_a_device_side_problem_is_listed_and_logged_but_never_degrades(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """OBS-002, OBS-003, E.44 #13: a device's bad value is listed, and never collector trouble.

    Args:
        caplog: Captured log records.

    Returns:
        None

    Raises:
        None
    """
    tally = FaultTally(now_us=lambda: 7)
    tally.device_fault("snmp_stage2 counter_out_of_range", "stack-1.example.net")
    assert tally.take_period().total == 0  # the collector's state stays healthy
    assert [(p.device, p.what) for p in tally.problems.latest(7)] == [
        ("stack-1.example.net", "snmp_stage2 counter_out_of_range"),
    ]
    with caplog.at_level(logging.INFO, logger="vakr.collector"):
        log_summary(tally.take_device_period(), 60, "device")
    assert caplog.records[0].getMessage() == (
        "1 device-side failure in the last 60 s (snmp_stage2 counter_out_of_range 1); "
        "devices: stack-1.example.net"
    )
    assert tally.take_device_period().total == 0
