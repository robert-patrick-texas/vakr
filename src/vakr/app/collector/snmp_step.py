"""The scheduler's SNMP steps over the real SNMP collector (9.2, 9.5-9.7, SNMP-004..019).

``stage1`` reads ``sysUpTime.0`` and the exact status OIDs of the device's
working plan, judges uptime continuity against the device's previous
reading (E.5), and returns the ``SnmpDeviceObservation`` at once, so a
Stage 2 cut short by the deadline or shutdown never loses Stage 1's
evidence (9.2). Its ``up_up`` count is the number of interfaces Stage 2
will sample, so the scheduler runs Stage 2 only when there is something to
sample (ADR-005).

``stage2`` reads counters for exactly those interfaces, folds learned
capabilities into the working plan (SNMP-010), derives rates against each
interface's baseline (``vakr.app.collector.derive``), and returns the
``InterfaceObservation`` values. A sample the device sent with a value no
observation can hold is dropped on its own: the poll is marked
``MISSING_FIELDS``, a device-side flag (E.44 #21). A poll that drops a
sample is one device-side problem, logged and listed with its first reason,
unless the device is in maintenance (E.44 #13).

Each stage opens its own short session; Stage 2 starts at the request size
Stage 1 ended at (SNMP-017). A session that cannot open is collector
trouble: Stage 1 records it as ``UNKNOWN`` with ``COLLECTOR_DEGRADED``
(E.23), never as the device being down. A session that the target
guardrails refuse is that device's own problem (SEC-015, E.51): it is
listed as ``snmp_refused``, and the collector stays healthy.

Dependencies:
    vakr.collectors.snmp: Stage 1, Stage 2, observation builders.
    vakr.ports.snmp: The session factory port.
    vakr.app.collector: Plans, baselines, rate derivation, tally.

Safety:
    Credentials are resolved inside the adapter at session open (15.2).

Example:
    >>> CollectorSnmpStep.__name__
    'CollectorSnmpStep'
"""

from dataclasses import replace
from functools import partial

from vakr.app.collector.baselines import BaselineStore
from vakr.app.collector.derive import DeriveContext, RateSettings, derive_all
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.snmp_parts import (
    Stage1Detail,
    answer_status,
    collector_failure,
    snmp_target,
    split_eligible,
    stage1_plan,
    stage2_status,
)
from vakr.app.collector.status_tracker import StatusTracker
from vakr.app.collector.tally import FaultTally
from vakr.collectors.snmp import (
    SnmpPollResult,
    Stage2Result,
    UptimeReading,
    build_snmp_device_observation,
    run_stage1,
    run_stage2,
    uptime_continuity,
)
from vakr.collectors.snmp.config import SnmpConfig, SummaryLookup
from vakr.domain.enums import SnmpState, UptimeContinuity
from vakr.domain.quality import Quality
from vakr.domain.status_observations import InterfaceStatusObservation
from vakr.ports.clock import Clock
from vakr.ports.snmp import SnmpErrorKind, SnmpSessionError, SnmpSessionFactory
from vakr.scheduler.steps import PollContext, SnmpResult, StepRefusedError, StepStatus

UNKNOWN = UptimeContinuity.UNKNOWN
DROPPED = "snmp_stage2 sample_dropped"
"""The device-side kind of a dropped sample, in the log and the recent problems (E.44 #13)."""
REFUSED = "snmp_refused"
"""The device-side kind of a session the target guardrails refuse (SEC-015, E.51)."""


class CollectorSnmpStep:
    """``SnmpStep`` for the collector service.

    Attributes:
        config: Current ``[snmp]`` settings; replaced on reload.
        rates: Current ``[rates]`` limits; replaced on reload.
        credentials: Describes a credential without its secrets, for its port
            and context (E.51); ``None`` builds targets without them.
    """

    def __init__(
        self,
        factory: SnmpSessionFactory,
        config: SnmpConfig,
        plans: PlanBook,
        baselines: BaselineStore,
        clock: Clock,
        tally: FaultTally,
        boot_id: str,
    ) -> None:
        """Bind the step to its collaborators.

        Args:
            factory: Opens SNMP sessions.
            config: ``[snmp]`` settings.
            plans: Working poll plans.
            baselines: Rate baselines and uptime readings.
            clock: Timestamps.
            tally: Where collector-side failures are counted.
            boot_id: This kernel boot, for elapsed time across restarts.

        Returns:
            None

        Raises:
            None
        """
        self.config = config
        self.rates = RateSettings()
        self.credentials: SummaryLookup | None = None
        self._factory, self._plans, self._baselines = factory, plans, baselines
        self._clock, self._tally, self._boot_id = clock, tally, boot_id
        self.status = StatusTracker()

    async def stage1(self, ctx: PollContext, fallback: bool) -> SnmpResult:
        """Read uptime and exact interface status (9.5).

        Args:
            ctx: The poll.
            fallback: True for the single low-cost ``snmp_fallback`` request.

        Returns:
            SnmpResult: Status, Stage 2 count, detail for Stage 2, and the
            device observation.

        Raises:
            None
        """
        device, clock = ctx.target.device, self._clock
        plan = stage1_plan(self._plans.plan(device.id), fallback)
        settings = replace(self.config.settings, retries=0) if fallback else self.config.settings
        started_at, started = clock.now_utc(), clock.monotonic()
        try:
            target = await snmp_target(device, self.config, self.credentials)
            async with self._factory.open(target, settings) as session:
                target = session.target  # its version is the credential's (E.51)
                stage1 = await run_stage1(session, plan, clock)
                size = session.max_varbinds
        except SnmpSessionError as exc:
            if exc.error.kind is SnmpErrorKind.REFUSED:  # the device's own setting
                self._tally.device_fault(REFUSED, device.name)
            else:
                self._tally.fault("snmp_session", device.name)
            obs = collector_failure(
                ctx, exc.error, started_at, started, clock.monotonic() - started
            )
            return SnmpResult(
                StepStatus.NO_RESPONSE, observations=(obs,), quality=Quality.COLLECTOR_DEGRADED
            )
        result = SnmpPollResult(
            target.label,
            target.version,
            started_at,
            started,
            clock.monotonic() - started,
            stage1,
            Stage2Result(()) if stage1.answered else None,
            stage1.stats,
            stage1.quality,
        )
        eligible, unresolved = ((), 0) if fallback else split_eligible(plan, stage1)
        self._tally.unresolved_interfaces[device.id] = unresolved
        flags = Quality.MAINTENANCE if ctx.target.maintenance else Quality.NONE
        statuses = self.status.observe((ctx.poll_id, ctx.collector_id, device.id), plan, stage1,
                                       flags)  # fmt: skip
        detail = Stage1Detail(target, stage1, eligible, UNKNOWN, size)
        return self._judge(ctx, result, detail, unresolved, statuses)

    def _judge(
        self, ctx: PollContext, result: SnmpPollResult, detail: Stage1Detail, unresolved: int,
        statuses: tuple[InterfaceStatusObservation, ...] = (),
    ) -> SnmpResult:  # fmt: skip
        """Judge uptime continuity, build the device observation, and plan Stage 2.

        Args:
            ctx: The poll.
            result: Stage 1 as an SNMP poll result.
            detail: Stage 2's inputs; its continuity is filled in here.
            unresolved: Up/up interfaces skipped for lack of an identity.
            statuses: This Stage 1's interface status records (E.35), stored before ``obs``.

        Returns:
            SnmpResult: The Stage 1 outcome for the scheduler.

        Raises:
            None
        """
        device_id, stage1 = ctx.target.device.id, result.stage1
        ticks = stage1.sys_uptime_ticks
        reading = None if ticks is None else UptimeReading(ticks, stage1.sampled_at)
        continuity, flag, _ = uptime_continuity(self._baselines.uptime(device_id), reading)
        if reading is not None:
            self._baselines.set_uptime(device_id, reading)
        obs = build_snmp_device_observation(
            result,
            poll_id=ctx.poll_id,
            collector_id=ctx.collector_id,
            device_id=device_id,
            continuity=continuity,
            extra_quality=flag,
        )
        quality = stage1.quality | flag
        if unresolved:
            quality |= Quality.BASELINE_IDENTITY_UNRESOLVED
        if obs.state is SnmpState.UNKNOWN:
            self._tally.fault("snmp_transport", ctx.target.device.name)
            quality |= Quality.COLLECTOR_DEGRADED
        detail = replace(detail, continuity=continuity)
        # Status records go first, so they are stored no later than the SNMP observation that
        # replication attaches them to (E.35).
        observations = (*statuses, obs)
        return SnmpResult(answer_status(obs.state), len(detail.eligible), detail, observations,
                          quality)  # fmt: skip

    async def stage2(self, ctx: PollContext, stage1: SnmpResult) -> SnmpResult:
        """Read counters for the interfaces this poll's Stage 1 chose, and derive rates.

        Args:
            ctx: The poll.
            stage1: This poll's Stage 1 result.

        Returns:
            SnmpResult: Status and interface observations.

        Raises:
            TypeError: If ``stage1`` did not come from this step.
            SnmpSessionError: If the session cannot open (collector trouble).
            StepRefusedError: If the target guardrails refuse its address.
        """
        detail = stage1.detail
        if not isinstance(detail, Stage1Detail):
            raise TypeError("stage2 needs this step's own Stage 1 result")
        device = ctx.target.device
        settings = replace(self.config.settings, max_varbinds=detail.max_varbinds)
        try:
            async with self._factory.open(detail.target, settings) as session:
                found = await run_stage2(
                    session,
                    detail.eligible,
                    detail.stage1.by_index(),
                    self._clock,
                    settings.abandon_after,
                )
        except SnmpSessionError as exc:
            if exc.error.kind is not SnmpErrorKind.REFUSED:
                self._tally.fault("snmp_session", raised=True)  # step_error counts it once
                raise
            self._tally.device_fault(REFUSED, device.name)  # its name resolved elsewhere
            raise StepRefusedError(exc.error.message) from None
        self._plans.learn(device.id, found.changes)
        context = DeriveContext(
            ctx.poll_id,
            ctx.collector_id,
            device.id,
            float(ctx.target.effective_interval_s),
            detail.continuity,
            self._boot_id,
            self.rates,
        )
        capacity = partial(self._plans.capacity, device.id)
        observations, dropped = derive_all(found.samples, self._baselines, capacity, context)
        if dropped and not ctx.target.maintenance:  # in maintenance, what it sends is no problem
            self._tally.device_fault(DROPPED, device.name, dropped[0], ctx.poll_id)
        quality = found.quality | (Quality.MISSING_FIELDS if dropped else Quality.NONE)
        return SnmpResult(stage2_status(found), observations=observations, quality=quality)
