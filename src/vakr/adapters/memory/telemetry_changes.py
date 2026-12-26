"""In-memory ``ChangeQuery``: the reference semantics of what changed (E.56).

Each method scans the store's observations and applies the port's rules as
they are written there. The contract suite ``contract_changes`` holds the
SQLite adapter to exactly these answers.

Dependencies:
    vakr.adapters.memory.change_rules, telemetry_reach: What a result says; the reads of answers.
    vakr.ports.telemetry.change_marks: The rules and the results.

Safety:
    Read-only; each call copies the store's values before filtering.

Example:
    >>> from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
    >>> MemoryChangeQuery(MemoryTelemetryStore()).__class__.__name__
    'MemoryChangeQuery'
"""

from collections.abc import Sequence

from vakr.adapters.memory.change_rules import ANSWERED, status_mark
from vakr.adapters.memory.telemetry_reach import MemoryReachQuery
from vakr.domain.enums import IcmpState, ObservationType
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.observations import (
    DevicePoll,
    IcmpObservation,
    InterfaceObservation,
)
from vakr.domain.projections import is_evidence
from vakr.domain.quality import Quality
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.change_marks import LinkMarks, PollLosses, StatusLog, check_subjects


class MemoryChangeQuery(MemoryReachQuery):
    """``ChangeQuery`` over a ``MemoryTelemetryStore``."""

    def link_marks(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId],
        devices: Sequence[DeviceId], window: TimeWindow,
    ) -> LinkMarks:  # fmt: skip
        """Return the newest marks of a page of ports; see the port.

        Args:
            collector_id: The collector.
            interfaces: The ports.
            devices: Their devices.
            window: Where to look.

        Returns:
            LinkMarks: The marks.

        Raises:
            ValidationError: For too many subjects.
        """
        check_subjects(interfaces)
        check_subjects(devices)
        states = self._select(ObservationType.INTERFACE_STATUS, collector_id, interfaces, window)
        polls = self._select(ObservationType.SNMP_DEVICE, collector_id, devices, window)
        records: list[DevicePoll] = self._select(
            ObservationType.DEVICE_POLL, collector_id, devices, window
        )
        return LinkMarks(
            {o.interface_id: status_mark(o) for o in states},
            {o.device_id: to_epoch_us(o.timestamp) for o in polls
             if o.state in ANSWERED and not o.quality & Quality.NOT_ATTEMPTED},
            {o.device_id: o.effective_interval_s for o in records},
        )  # fmt: skip

    def last_traffic(
        self, collectors: Sequence[CollectorId], interfaces: Sequence[InterfaceId],
        window: TimeWindow,
    ) -> dict[InterfaceId, int]:  # fmt: skip
        """Return when each port last carried traffic; see the port.

        Args:
            collectors: The collectors.
            interfaces: The ports.
            window: How far back to look.

        Returns:
            dict[InterfaceId, int]: Epoch microseconds.

        Raises:
            ValidationError: For too many subjects.
        """
        check_subjects(interfaces)
        out: dict[InterfaceId, int] = {}
        for collector in collectors:
            samples: list[InterfaceObservation] = self._select(
                ObservationType.INTERFACE, collector, interfaces, window
            )
            for o in filter(is_evidence, samples):
                if (o.in_bps or 0) > 0 or (o.out_bps or 0) > 0:
                    at = to_epoch_us(o.timestamp)
                    out[o.interface_id] = max(out.get(o.interface_id, at), at)
        return out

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
