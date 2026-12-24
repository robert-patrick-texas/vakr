"""Whether devices answer, read from the ping and SNMP results in memory (E.56, MPOS-007).

Dependencies:
    vakr.adapters.memory.change_rules, telemetry_store: What a result says, and the store.
    vakr.ports.telemetry.change_marks: The rules and the results.

Safety:
    Read-only; each call copies the store's values before filtering.

Example:
    >>> from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
    >>> MemoryReachQuery(MemoryTelemetryStore()).__class__.__name__
    'MemoryReachQuery'
"""

from collections.abc import Collection, Sequence
from uuid import UUID

from vakr.adapters.memory.change_rules import answered
from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
from vakr.domain.enums import ObservationType
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.observations import observation_subject, observation_type
from vakr.domain.quality import Quality
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.change_marks import LossMark, ReachRun, check_subjects, collapse


class MemoryReachQuery:
    """The reads of ``ChangeQuery`` that say whether a device answers."""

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

    def _results(
        self, kind: ObservationType, collector: UUID, devices: Sequence[DeviceId],
        window: TimeWindow,
    ) -> dict[DeviceId, list[tuple[int, bool, bool]]]:  # fmt: skip
        """Return each device's answers and losses, oldest first.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, list[tuple[int, bool, bool]]]: Of each result its time, whether
            the device answered, and whether it was in maintenance.

        Raises:
            ValidationError: For another kind or too many subjects.
        """
        check_subjects(devices, kind)
        out: dict[DeviceId, list[tuple[int, bool, bool]]] = {}
        for o in self._select(kind, collector, devices, window):
            if (said := answered(o)) is not None:
                planned = Quality.MAINTENANCE in o.quality
                out.setdefault(o.device_id, []).append((to_epoch_us(o.timestamp), said, planned))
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
        return frozenset(d for d, results in found.items()
                         if any(not ok and not planned for _, ok, planned in results))  # fmt: skip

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
            last = max((at for at, ok, _ in results if ok), default=None)
            lost = (at for at, ok, _ in results if not ok and (last is None or at > last))
            out[device] = LossMark(last, min(lost, default=None))
        return out
