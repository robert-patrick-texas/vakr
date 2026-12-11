"""A clean stop while storage refuses writes loses nothing it spooled (SVC-T03, STORE-014).

The resilience run of 2026-12-03 reported one slot of S3 as silent loss: a
clean restart while the telemetry database refused writes. The cause was the
harness's clock read, not the collector (E.36 decision 8). These tests follow
the path that run seemed to break, without timing luck.

- A gated ICMP prober holds a poll in flight. The service is asked to stop,
  and the poll ends only once the scheduler drains. Every telemetry write is
  refused, as a held write lock refuses it after the busy timeout.
- Every record the first run made durable in the spool is noted: the poll,
  its ICMP result, the health reports, and the stop's "unavailable" report.
  Each must be stored by the next run, once storage accepts writes again
  (SVC-003, STORE-014, SPOOL-T04, STORE-009). A refused batch that the stop
  treats as stored would leave one of them out.
- The spool pump must append a record it took from the outbox in the same
  loop turn as its stop (STORE-004). ``drain`` sees only what is still queued.
- A stop while the ingester retries refused writes ends the retries: at most
  one write in flight and the stop's last attempt follow (E.36 decision 10).
- The ingester and telemetry upkeep learn of a stop at its start. While the
  scheduler drains, no write cycle and no upkeep pass starts; the stop's last
  write still stores everything spooled (E.36 decision 11).

Dependencies:
    tests.integration.collector.collector_lab: The install and lab inventory.
    vakr.app.collector: Build, service, and the spool pump.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_stop_in_flight.py
"""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from tests.integration.collector.collector_lab import LabInventory, lab_device, make_root
from tests.integration.collector.collector_lab import wait_until as wait_for_condition
from tests.unit.app.collector.col_fakes import CID, make_device, make_target
from tests.unit.collectors.icmp.icmp_results import make_result
from vakr.adapters.sqlite.telemetry import TELEMETRY_FILE, SqliteTelemetry, SqliteTelemetryStore
from vakr.app.collector import inventory as inventory_seam
from vakr.app.collector.build import build_parts
from vakr.app.collector.pipeline import SpoolPump
from vakr.app.collector.service import CollectorService
from vakr.app.collector.timings import ServiceTimings
from vakr.domain.enums import CollectorState, PollExecution, ReachabilityStrategy
from vakr.domain.errors import StorageError
from vakr.domain.ids import BatchId
from vakr.domain.observations import IcmpObservation, Observation, observation_type
from vakr.domain.paging import MAX_PAGE_LIMIT, PageRequest
from vakr.domain.polls import CollectorHealthObservation, DevicePoll
from vakr.domain.series import TimeWindow
from vakr.ingest import Spool, SpoolSettings
from vakr.ingest.ingester import WRITE_ATTEMPTS
from vakr.ingest.requests import AppendReceipt
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.ports.icmp import IcmpCounters, ProbeRequest, ProbeResult
from vakr.ports.telemetry import WriteResult
from vakr.scheduler.admission import Miss, MissReason
from vakr.scheduler.outbox import Outbox
from vakr.scheduler.plan import Slot
from vakr.scheduler.records import missed_result

TIMINGS = ServiceTimings(
    checkpoint_interval_s=0.5, health_interval_s=1.0, change_poll_s=0.1,
    discovery_spread_s=0.0, poll_interval_override_s=2,
)  # fmt: skip
REPLIES: list[int | str] = [500, 600]  # two answered probes, as the lab configuration sends


class GatedProber:
    """An ICMP prober whose answers wait until the test opens the gate.

    Attributes:
        started: Set when a probe cycle begins, so a poll is in flight.
        gate: Set by the test to let the cycles answer.
    """

    def __init__(self) -> None:
        """Create the closed gate.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.started, self.gate = asyncio.Event(), asyncio.Event()

    async def probe(self, request: ProbeRequest) -> ProbeResult:
        """Answer one cycle once the gate opens.

        Args:
            request: The request.

        Returns:
            ProbeResult: Two replies.

        Raises:
            None
        """
        self.started.set()
        await self.gate.wait()
        return make_result(REPLIES, target=request.target)

    def counters(self) -> IcmpCounters:
        """Return empty counters.

        Args:
            None

        Returns:
            IcmpCounters: All zero.

        Raises:
            None
        """
        return IcmpCounters()

    async def aclose(self) -> None:
        """Close nothing; the service closes its prober at the end of a stop.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """


class RefusingWriter:
    """A telemetry writer that refuses every batch, as a held write lock does.

    Attributes:
        refused: Batches refused.
    """

    def __init__(self) -> None:
        """Start with nothing refused.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.refused = 0

    def write_batch(self, batch_id: BatchId, observations: tuple[Observation, ...]) -> WriteResult:
        """Refuse the batch.

        Args:
            batch_id: The batch.
            observations: Its observations.

        Returns:
            WriteResult: Never.

        Raises:
            StorageError: Always.
        """
        del batch_id, observations
        self.refused += 1
        raise StorageError("the database is busy (SQLITE_BUSY); retry shortly", retryable=True)


def note_appends(spool: Spool, monkeypatch: pytest.MonkeyPatch, spooled: list[Observation]) -> None:
    """Note every observation the spool makes durable, in order.

    Args:
        spool: The service's spool.
        monkeypatch: Wraps its ``append``.
        spooled: Receives the observations once their append returns (fsynced).

    Returns:
        None

    Raises:
        None
    """
    append = spool.append

    async def noting(
        observations: Sequence[Observation], *, batch_id: BatchId | None = None
    ) -> AppendReceipt:
        """Append, then note what became durable.

        Args:
            observations: As ``Spool.append``.
            batch_id: As ``Spool.append``.

        Returns:
            AppendReceipt: As ``Spool.append``.

        Raises:
            SpoolError: As ``Spool.append``.
        """
        receipt = await append(observations, batch_id=batch_id)
        spooled.extend(observations)
        return receipt

    monkeypatch.setattr(spool, "append", noting)


def subject(observation: Observation) -> UUID:
    """Return the subject ``read_raw`` files an observation under.

    Args:
        observation: A record an ICMP-only collector run makes.

    Returns:
        UUID: The collector for health reports, else the device.

    Raises:
        AssertionError: For a kind an ICMP-only run should not make.
    """
    if isinstance(observation, CollectorHealthObservation):
        return observation.collector_id
    if isinstance(observation, DevicePoll | IcmpObservation):
        return observation.device_id
    raise AssertionError(f"unexpected {type(observation).__name__} from an ICMP-only run")


def stored(paths: InstallPaths, wanted: Sequence[Observation]) -> list[Observation]:
    """Read back, from the telemetry store, every stored record of the kinds and subjects wanted.

    Args:
        paths: The install.
        wanted: Records whose kinds, subjects, and times set what is read.

    Returns:
        list[Observation]: The stored records.

    Raises:
        StorageError: If the store cannot be read.
    """
    times = [o.timestamp for o in wanted]
    window = TimeWindow(min(times), max(times) + timedelta(seconds=1))
    groups = {(observation_type(o), subject(o)) for o in wanted}
    found: list[Observation] = []
    store = SqliteTelemetryStore(paths.state_dir / TELEMETRY_FILE)
    try:
        query = SqliteTelemetry(store).query
        for kind, who in groups:
            cursor: str | None = None
            while True:
                page = query.read_raw(kind, who, window, PageRequest(MAX_PAGE_LIMIT, cursor))
                found.extend(page.items)
                if (cursor := page.next_cursor) is None:
                    break
    finally:
        store.close()
    return found


def unstored(paths: InstallPaths, wanted: Sequence[Observation]) -> list[Observation]:
    """Return the records of ``wanted`` that the store does not hold.

    Args:
        paths: The install.
        wanted: Records the spool made durable.

    Returns:
        list[Observation]: Those missing.

    Raises:
        StorageError: If the store cannot be read.
    """
    ids = {o.observation_id for o in stored(paths, wanted)}
    return [o for o in wanted if o.observation_id not in ids]


def in_flight_at(records: Sequence[Observation], moment: datetime) -> list[DevicePoll]:
    """Return the poll records that started before ``moment`` and completed after it.

    Args:
        records: Records of any kind.
        moment: The stop request.

    Returns:
        list[DevicePoll]: Those polls.

    Raises:
        None
    """
    return [p for p in records if isinstance(p, DevicePoll) and p.started_at and p.completed_at
            and p.started_at < moment < p.completed_at]  # fmt: skip


async def stop_with_a_poll_in_flight(
    paths: InstallPaths, writer: RefusingWriter, monkeypatch: pytest.MonkeyPatch,
    spooled: list[Observation],
) -> datetime:  # fmt: skip
    """Run until a poll is in flight, ask to stop, and let the poll end while the scheduler drains.

    Args:
        paths: The install.
        writer: Replaces the telemetry writer, so no write succeeds.
        monkeypatch: Notes the spool's appends.
        spooled: Receives every record the run made durable in the spool.

    Returns:
        datetime: When the stop was requested.

    Raises:
        None
    """
    gate = GatedProber()
    parts = await build_parts(paths)
    # Fakes in place of the socket prober and the SQLite writer: same protocols.
    parts.prober = gate  # ty: ignore[invalid-assignment]
    parts.telemetry.writer = writer  # ty: ignore[invalid-assignment]
    note_appends(parts.spool, monkeypatch, spooled)
    service = CollectorService(parts, TIMINGS)
    task = asyncio.create_task(service.run())
    await asyncio.wait_for(gate.started.wait(), 10)
    asked = datetime.now(UTC)
    service.request_stop()

    async def draining() -> bool:
        """Tell whether the scheduler stopped admitting and waits for its polls.

        Args:
            None

        Returns:
            bool: The state.

        Raises:
            None
        """
        return service.scheduler.snapshot().draining

    assert await wait_for_condition(draining, 5, step_s=0.01)
    gate.gate.set()
    assert await asyncio.wait_for(task, 30) == 0
    return asked


async def restart_until_stored(paths: InstallPaths, spooled: Sequence[Observation]) -> bool:
    """Start again with storage writable, and stop once every spooled record is stored.

    Args:
        paths: The install.
        spooled: What the first run made durable in the spool.

    Returns:
        bool: Whether all of it was stored within 15 s.

    Raises:
        None
    """
    parts = await build_parts(paths)
    prober = GatedProber()
    prober.gate.set()
    parts.prober = prober  # ty: ignore[invalid-assignment]
    service = CollectorService(parts, TIMINGS)
    task = asyncio.create_task(service.run())

    async def all_stored() -> bool:
        """Tell whether the store holds every spooled record.

        Args:
            None

        Returns:
            bool: The state.

        Raises:
            None
        """
        return not await asyncio.to_thread(unstored, paths, spooled)

    found = await wait_for_condition(all_stored, 15)
    service.request_stop()
    assert await asyncio.wait_for(task, 30) == 0
    return found


async def stop_while_retrying(
    paths: InstallPaths, writer: RefusingWriter, monkeypatch: pytest.MonkeyPatch
) -> int:
    """Run until a telemetry write is refused, then stop while the ingester retries.

    Args:
        paths: The install.
        writer: Replaces the telemetry writer, so no write succeeds.
        monkeypatch: Notes when the service tells the ingester to stop.

    Returns:
        int: Writes refused before the ingester was told to stop.

    Raises:
        None
    """
    parts = await build_parts(paths)
    prober = GatedProber()
    prober.gate.set()
    parts.prober = prober  # ty: ignore[invalid-assignment]
    parts.telemetry.writer = writer  # ty: ignore[invalid-assignment]
    service = CollectorService(parts, TIMINGS)
    stop, told = service.ingester.stop, []

    async def noting_stop() -> None:
        """Note the refusals so far, then stop the ingester.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        told.append(writer.refused)
        await stop()

    async def refused() -> bool:
        """Tell whether the ingester has had a write refused, so it now backs off.

        Args:
            None

        Returns:
            bool: The state.

        Raises:
            None
        """
        return writer.refused > 0

    monkeypatch.setattr(service.ingester, "stop", noting_stop)
    task = asyncio.create_task(service.run())
    assert await wait_for_condition(refused, 10, step_s=0.01)
    service.request_stop()
    assert await asyncio.wait_for(task, 30) == 0
    return told[0]


def test_a_clean_stop_while_storage_refuses_writes_ends_the_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SVC-T03, SVC-003: once told to stop, the ingester makes at most two more write attempts.

    One may already be in flight; the other is the stop's last attempt (16.4
    step 7). Before E.36 decision 10 the stop made every attempt left in the
    cycle, and each waits out the busy timeout during an outage.

    Args:
        tmp_path: Test directory.
        monkeypatch: Sets the lab inventory; notes the ingester's stop.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161)
    device = lab_device("rtr-retry-001", 1, reachability=ReachabilityStrategy.ICMP_ONLY)
    inventory = LabInventory([device])
    monkeypatch.setattr(inventory_seam, "INVENTORY_FACTORY", lambda _ctx: inventory)
    writer = RefusingWriter()
    told = asyncio.run(stop_while_retrying(paths, writer, monkeypatch))
    assert told >= 1
    assert 1 <= writer.refused - told <= 2


def test_a_clean_stop_while_storage_refuses_writes_loses_nothing_it_spooled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SVC-T03, STORE-014, SPOOL-T04: the poll in flight and every spooled record are stored later.

    Args:
        tmp_path: Test directory.
        monkeypatch: Sets the lab inventory; notes the first run's spool appends.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161)
    device = lab_device("rtr-gated-001", 1, reachability=ReachabilityStrategy.ICMP_ONLY)
    inventory = LabInventory([device])
    monkeypatch.setattr(inventory_seam, "INVENTORY_FACTORY", lambda _ctx: inventory)
    writer, spooled = RefusingWriter(), []
    asked = asyncio.run(stop_with_a_poll_in_flight(paths, writer, monkeypatch, spooled))
    assert len(in_flight_at(spooled, asked)) == 1  # the poll in flight reached the spool
    health = [o for o in spooled if isinstance(o, CollectorHealthObservation)]
    assert health[-1].state is CollectorState.UNAVAILABLE  # the stop's own last report
    assert len(unstored(paths, spooled)) == len(spooled)  # nothing reached the store yet
    assert asyncio.run(restart_until_stored(paths, spooled)), unstored(paths, spooled)
    assert writer.refused >= 1  # the stop's last write was tried and refused
    kept = stored(paths, spooled)
    poll = in_flight_at(kept, asked)
    assert len(poll) == 1
    assert poll[0].execution is PollExecution.COMPLETE
    slots = [p.scheduled_at for p in kept if isinstance(p, DevicePoll)]
    assert len(slots) == len(set(slots))  # one record per slot (SVC-T04, STORE-009)


async def stop_and_note_starts(
    paths: InstallPaths, monkeypatch: pytest.MonkeyPatch, spooled: list[Observation]
) -> tuple[list[tuple[bool, int]], list[tuple[bool, str]]]:
    """Stop with a poll in flight, hold the drain, and note each write cycle and upkeep pass.

    Args:
        paths: The install.
        monkeypatch: Wraps the ingester's cycle and upkeep's pass; notes spool appends.
        spooled: Receives every record the run made durable in the spool.

    Returns:
        tuple: For each cycle, whether the stop had begun and its attempts; for
        each upkeep pass, whether the stop had begun and its kind.

    Raises:
        None
    """
    gate = GatedProber()
    parts = await build_parts(paths)
    parts.prober = gate  # ty: ignore[invalid-assignment]
    note_appends(parts.spool, monkeypatch, spooled)
    # Upkeep passes come due every 0.2 s, so a pass would start while the drain is held.
    timings = replace(TIMINGS, maintenance_interval_s=0.2, retention_interval_s=0.2)
    service = CollectorService(parts, timings)
    cycles: list[tuple[bool, int]] = []
    passes: list[tuple[bool, str]] = []
    cycle, run_pass = service.ingester.cycle, service.upkeep._pass

    async def noting_cycle(attempts: int = WRITE_ATTEMPTS) -> int:
        """Note the cycle, then run it.

        Args:
            attempts: As ``Ingester.cycle``.

        Returns:
            int: As ``Ingester.cycle``.

        Raises:
            SpoolClosedError: As ``Ingester.cycle``.
        """
        cycles.append((service.loops_stop.is_set(), attempts))
        return await cycle(attempts)

    async def noting_pass(kind: str) -> None:
        """Note the pass, then run it.

        Args:
            kind: As ``TelemetryUpkeep._pass``.

        Returns:
            None

        Raises:
            None
        """
        passes.append((service.loops_stop.is_set(), kind))
        await run_pass(kind)

    async def running() -> bool:
        """Tell whether a write cycle and an upkeep pass ran, so both loops are at work.

        Args:
            None

        Returns:
            bool: The state.

        Raises:
            None
        """
        return bool(cycles and passes)

    async def draining() -> bool:
        """Tell whether the scheduler stopped admitting and waits for its polls.

        Args:
            None

        Returns:
            bool: The state.

        Raises:
            None
        """
        return service.scheduler.snapshot().draining

    monkeypatch.setattr(service.ingester, "cycle", noting_cycle)
    monkeypatch.setattr(service.upkeep, "_pass", noting_pass)
    task = asyncio.create_task(service.run())
    await asyncio.wait_for(gate.started.wait(), 10)
    assert await wait_for_condition(running, 10)
    service.request_stop()
    assert await wait_for_condition(draining, 5, step_s=0.01)
    await asyncio.sleep(1.5)  # over one ingest interval (1 s), within the 2 s grace
    gate.gate.set()
    assert await asyncio.wait_for(task, 30) == 0
    return cycles, passes


def test_svc_t08_a_stop_starts_no_write_cycle_or_upkeep_pass_and_still_writes_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SVC-T08, SVC-003, STORE-010, STORE-014: nothing new starts in a stop; the last write stays.

    The ingester and upkeep used to learn of a stop only after the drain.
    While the scheduler drained, the ingester could start a write cycle, with
    its retries and backoff, and upkeep a new pass (E.36 decision 11).

    Args:
        tmp_path: Test directory.
        monkeypatch: Sets the lab inventory; notes cycles, passes, and appends.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161)
    device = lab_device("rtr-drain-001", 1, reachability=ReachabilityStrategy.ICMP_ONLY)
    inventory = LabInventory([device])
    monkeypatch.setattr(inventory_seam, "INVENTORY_FACTORY", lambda _ctx: inventory)
    spooled: list[Observation] = []
    cycles, passes = asyncio.run(stop_and_note_starts(paths, monkeypatch, spooled))
    assert [attempts for stopping, attempts in cycles if stopping] == [1]  # only the last write
    assert [kind for stopping, kind in passes if stopping] == []
    assert unstored(paths, spooled) == []  # the last write stored everything spooled


def test_a_record_taken_as_the_pump_stops_still_reaches_the_spool(tmp_path: Path) -> None:
    """SVC-T03, STORE-004: the pump appends a record that arrives in the same turn as its stop.

    The scheduler's last record and the stop can wake the pump together. Its
    wait then returns with the record already out of the outbox, where
    ``drain`` cannot see it, so ``run`` must append it before it returns.

    Args:
        tmp_path: Spool root.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> tuple[int, int]:
        """Hand one record to a waiting pump and stop it in the same loop turn.

        Args:
            None

        Returns:
            tuple[int, int]: Observations the spool made durable, and what ``drain`` added.

        Raises:
            None
        """
        settings = SpoolSettings.defaults(tmp_path).with_values(fsync_interval_s=0.01)
        spool, outbox = Spool(settings, CID), Outbox(10, SystemClock())
        await spool.open()
        pump = SpoolPump(outbox, spool)
        task = asyncio.create_task(pump.run())
        for _ in range(5):  # the pump and its getter now wait on the empty outbox
            await asyncio.sleep(0)
        miss = Miss(Slot(make_target(make_device(1)), 0), MissReason.DRAINING)
        await outbox.put(missed_result(miss, CID, datetime.now(UTC)))  # no wait: there is room
        pump.stop()
        await task
        drained = await pump.drain()
        await spool.close()
        return spool.appended, drained

    assert asyncio.run(scenario()) == (1, 0)
