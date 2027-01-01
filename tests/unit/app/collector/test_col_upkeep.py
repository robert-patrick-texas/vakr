"""Re-planning, telemetry upkeep, and capacity reads (6.2, E.21, RATE-008, RATE-009).

Dependencies:
    tests.contract.contract_samples: Device and interface records.
    vakr.app.collector: Replanner, upkeep, capacity.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_upkeep.py
"""

import asyncio
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from tests.contract import contract_samples as samples
from tests.integration.collector.collector_lab import LabInventory
from tests.unit.app.collector.col_fakes import CID, T0, make_device
from tests.unit.scheduler.sched_fakes import IDS, ScriptedSteps, settings
from tests.unit.scheduler.sched_simloop import new_clock
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.app.collector.baselines import BaselineStore
from vakr.app.collector.capacity import load_capacity
from vakr.app.collector.discovery import DiscoveryRunner
from vakr.app.collector.maintenance import NoRollups, TelemetryUpkeep
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.replan import Replanner
from vakr.app.collector.replan_reads import build_targets, read_inventory
from vakr.app.collector.timings import ServiceTimings
from vakr.collectors.snmp import InterfacePlan, PollPlan
from vakr.domain.enums import AdminState
from vakr.domain.errors import NotFoundError, StorageError
from vakr.domain.ids import DeviceId
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.inventory import Device
from vakr.logic.capacity import CapacityInputs
from vakr.ports.clock import SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.scheduler.driver import Scheduler
from vakr.scheduler.steps import PollSteps
from vakr.scheduler.targets import PollDefaults


def metadata(tmp_path: Path) -> tuple[SqliteMetadataStore, MetadataUnitOfWorkFactory]:
    """Open a fresh, migrated metadata database.

    Args:
        tmp_path: Test directory.

    Returns:
        tuple: The store and its unit-of-work factory.

    Raises:
        None
    """
    path = tmp_path / METADATA_FILE
    metadata_migrations(path).migrate()
    store = SqliteMetadataStore(path)
    return store, sqlite_uow_factory(store)


def test_capacity_comes_from_interface_records(tmp_path: Path) -> None:
    """RATE-009, RATE-T10: the override and the speeds are read per interface; a circuit is not.

    Args:
        tmp_path: Test directory.

    Returns:
        None

    Raises:
        None
    """
    store, uow = metadata(tmp_path)
    device = samples.device()
    note = InterfaceAnnotation(port_bps=80_000_000, down_bps=50_000_000, up_bps=20_000_000,
                               capacity_override_bps=100_000_000)  # fmt: skip
    record = samples.interface(device.id, if_speed=10**9, if_high_speed=1000, annotation=note)
    with uow() as tx:
        tx.devices.add(device)
        tx.interfaces.add(record)
        tx.commit()
    found = load_capacity(uow, device.id)
    store.close()
    inputs = found[record.id]
    assert inputs == CapacityInputs(100_000_000, 1000, 10**9)


def test_build_targets_skips_disabled_and_applies_the_test_override() -> None:
    """9.2, E.18: disabled devices are not polled; the override exists only in code.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    devices = [make_device(1), make_device(2, own_admin_state=AdminState.DISABLED)]
    (only,) = build_targets(devices, PollDefaults(), CID, None)
    assert only.effective_interval_s == 60
    fast = build_targets(devices, PollDefaults(), CID, 2)
    assert [(t.configured_interval_s, t.effective_interval_s) for t in fast] == [(2, 2)]


class FlakyInventory(LabInventory):
    """A lab inventory whose database can be made unavailable."""

    def __init__(self, devices: list[Device]) -> None:
        """Hold the devices.

        Args:
            devices: The inventory.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(devices)
        self.down = False

    def change_counter(self) -> int:
        """Return the counter, or fail like an unavailable database.

        Args:
            None

        Returns:
            int: The counter.

        Raises:
            StorageError: While ``down``.
        """
        if self.down:
            raise StorageError("metadata database is locked", retryable=True)
        return super().change_counter()


def test_watcher_replans_on_change_and_rides_out_inventory_trouble(tmp_path: Path) -> None:
    """6.2: the change counter drives re-plans; an unavailable database keeps the last plan.

    Args:
        tmp_path: Test directory.

    Returns:
        None

    Raises:
        None
    """
    store, uow = metadata(tmp_path)
    a, b = make_device(1), make_device(2)
    inventory = FlakyInventory([a])
    inventory.plans[a.id] = PollPlan((InterfacePlan(1),))

    async def scenario() -> Replanner:
        """Watch while inventory changes and fails.

        Args:
            None

        Returns:
            Replanner: The watcher after the run.

        Raises:
            None
        """
        clock = SystemClock()
        steps = ScriptedSteps(new_clock())
        scheduler = Scheduler(clock, settings(), IDS, PollSteps(steps, steps))
        plans, timings = PlanBook(), ServiceTimings()
        discovery = DiscoveryRunner(inventory, None, plans, clock, timings, "lab")  # ty: ignore[invalid-argument-type]
        replanner = Replanner(inventory, scheduler, discovery, plans, BaselineStore(), uow,
                              clock, None)  # fmt: skip
        stop = asyncio.Event()
        task = asyncio.create_task(replanner.watch(stop, 0.05))
        await asyncio.sleep(0.2)
        assert scheduler.snapshot().devices == 1
        assert plans.has(a.id)
        inventory.items, inventory.counter = (a, b), 1
        await asyncio.sleep(0.2)
        assert scheduler.snapshot().devices == 2
        assert not plans.has(b.id)
        inventory.down = True
        await asyncio.sleep(0.2)
        assert scheduler.snapshot().devices == 2  # polling continues on the last plan
        inventory.down = False
        replanner.request()
        await asyncio.sleep(0.2)
        await replanner.refresh_capacity(a.id)
        stop.set()
        await task
        return replanner

    replanner = asyncio.run(scenario())
    store.close()
    assert replanner.replans >= 3


class FakeTelemetry:
    """Records upkeep calls; can fail like an unavailable database."""

    def __init__(self) -> None:
        """Start with no calls.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.moves: list[datetime] = []
        self.fail = False
        self.retention = self

    def maintain(self, now: datetime) -> Any:
        """Record a staging move.

        Args:
            now: Reference time.

        Returns:
            Any: Nothing useful.

        Raises:
            StorageError: When ``fail`` is set.
        """
        if self.fail:
            raise StorageError("database is locked", retryable=True)
        self.moves.append(now)

    def apply(self, now: datetime) -> str:
        """Record a retention pass.

        Args:
            now: Reference time.

        Returns:
            str: A report stand-in.

        Raises:
            None
        """
        return f"retention at {now:%H:%M}"


def test_upkeep_moves_staging_and_runs_retention_and_survives_failures() -> None:
    """E.21: first passes at start, then on their cadences; a failure is logged, not fatal.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    telemetry = FakeTelemetry()
    timings = ServiceTimings(maintenance_interval_s=0.1, retention_interval_s=0.15)

    async def scenario() -> TelemetryUpkeep:
        """Run upkeep briefly, failing part of the time.

        Args:
            None

        Returns:
            TelemetryUpkeep: The upkeep after the run.

        Raises:
            None
        """
        upkeep = TelemetryUpkeep(telemetry, SystemClock(), timings, NoRollups())  # ty: ignore[invalid-argument-type]
        task = asyncio.create_task(upkeep.run())
        await asyncio.sleep(0.25)
        telemetry.fail = True
        await asyncio.sleep(0.25)
        upkeep.stop()
        await task
        return upkeep

    upkeep = asyncio.run(scenario())
    assert upkeep.passes["move"] >= 2
    assert upkeep.passes["retention"] >= 2
    assert upkeep.failures["move"] >= 1
    assert NoRollups().run(T0) == 0


class HeldTelemetry(FakeTelemetry):
    """Upkeep's store, whose staging move waits until the test releases it.

    The held move stands for a pass waiting out the busy timeout while a
    stop arrives.

    Attributes:
        entered: Set when the move starts.
        release: Set by the test to let the move finish.
        applied: Retention passes run.
    """

    def __init__(self) -> None:
        """Start with nothing run.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        super().__init__()
        self.entered, self.release = threading.Event(), threading.Event()
        self.applied: list[datetime] = []

    def maintain(self, now: datetime) -> Any:
        """Hold the move until released, then record it.

        Args:
            now: Reference time.

        Returns:
            Any: Nothing useful.

        Raises:
            None
        """
        self.entered.set()
        self.release.wait(10)
        return super().maintain(now)

    def apply(self, now: datetime) -> str:
        """Record a retention pass.

        Args:
            now: Reference time.

        Returns:
            str: A report stand-in.

        Raises:
            None
        """
        self.applied.append(now)
        return super().apply(now)


class CountingHook:
    """A rollup or projection hook that counts its runs.

    Attributes:
        runs: Times run.
    """

    def __init__(self) -> None:
        """Start at zero.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.runs = 0

    def run(self, now: datetime) -> int:  # noqa: ARG002 - hook shape
        """Count a run.

        Args:
            now: Reference time.

        Returns:
            int: 0 buckets.

        Raises:
            None
        """
        self.runs += 1
        return 0


def test_svc003_a_stop_starts_no_further_upkeep_pass() -> None:
    """SVC-003, SVC-T03, E.27: the pass in progress finishes; the due passes after it never start.

    At a start every pass is due at once. During a storage outage each one
    waits out the busy timeout, so running them all would hold up the stop.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    telemetry, rollups, projection = HeldTelemetry(), CountingHook(), CountingHook()

    async def scenario() -> TelemetryUpkeep:
        """Ask to stop while the first pass, the staging move, is in progress.

        Args:
            None

        Returns:
            TelemetryUpkeep: The upkeep after the run.

        Raises:
            None
        """
        upkeep = TelemetryUpkeep(telemetry, SystemClock(), ServiceTimings(), rollups, projection)  # ty: ignore[invalid-argument-type]
        task = asyncio.create_task(upkeep.run())
        await asyncio.to_thread(telemetry.entered.wait, 10)
        upkeep.stop()
        telemetry.release.set()
        await asyncio.wait_for(task, 10)
        return upkeep

    upkeep = asyncio.run(scenario())
    assert len(telemetry.moves) == 1  # the pass in progress finished
    assert upkeep.passes == {"move": 1, "projection": 0, "retention": 0}
    assert (projection.runs, rollups.runs, telemetry.applied) == (0, 0, [])


class VanishingInventory(LabInventory):
    """A lab inventory in which one device disappears between the two reads."""

    def poll_plan(self, device_id: DeviceId) -> PollPlan | None:
        """Answer like inventory after the device's removal.

        Args:
            device_id: The device.

        Returns:
            PollPlan | None: The plan of the remaining devices.

        Raises:
            NotFoundError: For the second device.
        """
        if device_id == self.items[1].id:
            raise NotFoundError("device", device_id)
        return super().poll_plan(device_id)


def test_a_device_removed_between_reads_is_left_out() -> None:
    """``poll_plan`` raising NotFoundError skips that device; it is not a collector fault.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    a, b = make_device(1), make_device(2)
    inventory = VanishingInventory([a, b])
    counter, devices, plans = read_inventory(inventory)
    assert counter == 0
    assert devices == (a,)
    assert plans == {a.id: None}
