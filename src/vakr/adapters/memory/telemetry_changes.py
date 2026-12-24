"""In-memory ``ChangeQuery``: the reference semantics of what changed (E.56).

Each method scans the store's observations and applies the port's rules as
they are written there. The contract suite ``contract_changes`` holds the
SQLite adapter to exactly these answers.

Dependencies:
    vakr.adapters.memory.change_rules, telemetry_store: What a result says, and the store.
    vakr.ports.telemetry.change_marks: The rules and the results.

Safety:
    Read-only; each call copies the store's values before filtering.

Example:
    >>> from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
    >>> MemoryChangeQuery(MemoryTelemetryStore()).__class__.__name__
    'MemoryChangeQuery'
"""

from collections.abc import Collection, Sequence
from uuid import UUID

from vakr.adapters.memory.change_rules import ANSWERED, answered, status_mark
from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
from vakr.domain.enums import IcmpState, ObservationType
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.observations import (
    DevicePoll,
    IcmpObservation,
    InterfaceObservation,
    observation_subject,
    observation_type,
)
from vakr.domain.quality import Quality
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.change_marks import (
    LinkMarks,
    LossMark,
    PollLosses,
    ReachRun,
    StatusLog,
    check_subjects,
    collapse,
)


class MemoryChangeQuery:
    """``ChangeQuery`` over a ``MemoryTelemetryStore``."""

    def __init__(self, store: MemoryTelemetryStore) -> None:
        """Bind the query.

        Args:
            store: The store.

        Returns:
            None

        Raises:
            None
        """
        self._store = store

    def _select(
        self, kind: ObservationType, collector: UUID, subjects: Collection[UUID],
        window: TimeWindow | None,
    ) -> list:  # fmt: skip
        """Return the observations of many subjects, oldest first.

        Args:
            kind: Observation type.
            collector: The collector.
            subjects: The interfaces or devices.
            window: The window, or ``None`` for all that is kept.

        Returns:
            list: The observations.

        Raises:
            None
        """
        wanted = set(subjects)
        found = [
            o for o in list(self._store.observations.values())
            if observation_type(o) is kind and o.collector_id == collector
            and observation_subject(o) in wanted
            and (window is None or window.contains(o.timestamp))
        ]  # fmt: skip
        return sorted(found, key=lambda o: (o.timestamp, str(o.observation_id)))

    def link_marks(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId],
        devices: Sequence[DeviceId], window: TimeWindow, *,
        quiet: Sequence[InterfaceId] | None = None,
    ) -> LinkMarks:  # fmt: skip
        """Return the newest marks of a page of ports; see the port.

        Args:
            collector_id: The collector.
            interfaces: The ports.
            devices: Their devices.
            window: Where to look.
            quiet: The ports whose traffic to look for; every one when ``None``.

        Returns:
            LinkMarks: The marks.

        Raises:
            ValidationError: For too many subjects.
        """
        check_subjects(interfaces)
        check_subjects(devices)
        states = self._select(ObservationType.INTERFACE_STATUS, collector_id, interfaces, window)
        samples: list[InterfaceObservation] = self._select(
            ObservationType.INTERFACE, collector_id, interfaces if quiet is None else quiet, window
        )
        polls = self._select(ObservationType.SNMP_DEVICE, collector_id, devices, window)
        records: list[DevicePoll] = self._select(
            ObservationType.DEVICE_POLL, collector_id, devices, window
        )
        return LinkMarks(
            {o.interface_id: status_mark(o) for o in states},
            {o.interface_id: to_epoch_us(o.timestamp) for o in samples
             if (o.in_bps or 0) > 0 or (o.out_bps or 0) > 0},
            {o.device_id: to_epoch_us(o.timestamp) for o in polls
             if o.state in ANSWERED and not o.quality & Quality.NOT_ATTEMPTED},
            {o.device_id: o.effective_interval_s for o in records},
        )  # fmt: skip

    def status_log(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId], window: TimeWindow
    ) -> dict[InterfaceId, StatusLog]:
        """Return the status records of many ports; see the port.

        Args:
            collector_id: The collector.
            interfaces: The ports.
            window: The window.

        Returns:
            dict[InterfaceId, StatusLog]: Ports with a record in the window or before it.

        Raises:
            ValidationError: For too many subjects.
        """
        check_subjects(interfaces)
        out: dict[InterfaceId, StatusLog] = {}
        for o in self._select(ObservationType.INTERFACE_STATUS, collector_id, interfaces, None):
            before, marks = out.get(o.interface_id, StatusLog(None, ()))
            if o.timestamp < window.start:
                out[o.interface_id] = StatusLog(status_mark(o), marks)
            elif o.timestamp < window.end:
                out[o.interface_id] = StatusLog(before, (*marks, status_mark(o)))
        return out

    def _results(
        self, kind: ObservationType, collector: UUID, devices: Sequence[DeviceId],
        window: TimeWindow,
    ) -> dict[DeviceId, list[tuple[int, bool]]]:  # fmt: skip
        """Return each device's answers and losses, oldest first.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, list[tuple[int, bool]]]: Time and answer of each result.

        Raises:
            ValidationError: For another kind or too many subjects.
        """
        check_subjects(devices, kind)
        out: dict[DeviceId, list[tuple[int, bool]]] = {}
        for o in self._select(kind, collector, devices, window):
            if (said := answered(o)) is not None:
                out.setdefault(o.device_id, []).append((to_epoch_us(o.timestamp), said))
        return out

    def lossy(
        self, kind: ObservationType, collector_id: CollectorId, devices: Sequence[DeviceId],
        window: TimeWindow,
    ) -> frozenset[DeviceId]:  # fmt: skip
        """Return the devices that lost a poll; see the port.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            frozenset[DeviceId]: The devices.

        Raises:
            ValidationError: For another kind or too many subjects.
        """
        found = self._results(kind, collector_id, devices, window)
        return frozenset(d for d, results in found.items() if not all(ok for _, ok in results))

    def reach_runs(
        self, kind: ObservationType, collector_id: CollectorId, devices: Sequence[DeviceId],
        window: TimeWindow, gap_us: int,
    ) -> dict[DeviceId, tuple[ReachRun, ...]]:  # fmt: skip
        """Return each device's runs; see the port.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector_id: The collector.
            devices: The devices.
            window: The window.
            gap_us: The longest pause inside one run.

        Returns:
            dict[DeviceId, tuple[ReachRun, ...]]: The runs.

        Raises:
            ValidationError: For another kind or too many subjects.
        """
        found = self._results(kind, collector_id, devices, window)
        return {device: collapse(results, gap_us) for device, results in found.items()}

    def intervals(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, int]:
        """Return each device's longest effective interval; see the port.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, int]: Seconds.

        Raises:
            ValidationError: For too many subjects.
        """
        check_subjects(devices)
        out: dict[DeviceId, int] = {}
        for o in self._select(ObservationType.DEVICE_POLL, collector_id, devices, window):
            out[o.device_id] = max(out.get(o.device_id, 0), o.effective_interval_s)
        return out

    def losses(
        self, kind: ObservationType, collector_id: CollectorId, devices: Sequence[DeviceId],
        window: TimeWindow,
    ) -> dict[DeviceId, LossMark]:  # fmt: skip
        """Return when each device stopped answering; see the port.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector_id: The collector.
            devices: The devices.
            window: How far back to look.

        Returns:
            dict[DeviceId, LossMark]: One mark for each device with a result.

        Raises:
            ValidationError: For another kind or too many subjects.
        """
        out = {}
        for device, results in self._results(kind, collector_id, devices, window).items():
            last = max((at for at, ok in results if ok), default=None)
            lost = (at for at, ok in results if not ok and (last is None or at > last))
            out[device] = LossMark(last, min(lost, default=None))
        return out

    def poll_losses(
        self, device_id: DeviceId, collector_id: CollectorId, window: TimeWindow
    ) -> PollLosses:
        """Count the ping polls of a window; see the port.

        Args:
            device_id: The device.
            collector_id: The collector.
            window: The window.

        Returns:
            PollLosses: The counts.

        Raises:
            None
        """
        found: list[IcmpObservation] = [
            o for o in self._select(ObservationType.ICMP, collector_id, [device_id], window)
            if o.state is not IcmpState.UNKNOWN and not o.quality & Quality.NOT_ATTEMPTED
        ]  # fmt: skip
        return PollLosses(len(found), sum(1 for o in found if o.received < o.sent),
                          sum(1 for o in found if not o.received))  # fmt: skip
