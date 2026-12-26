"""Read port for what changed: links, reachability, and polls that lost a probe (E.56).

The pages say since when a port or a device is down, and which ones went down
in the last day. No store keeps that as an event: it follows from the status
records of Stage 1 and from the ping and SNMP results. This port gives just
those facts, for a page of ports or for many devices in one call, so a view
never reads row by row. ``change_marks`` holds the results and the rules.

Dependencies:
    vakr.ports.telemetry: The base backend, and the marks.

Safety:
    Read-only, and bounded: at most ``MAX_SUBJECTS`` ports or devices per call,
    in one window.

Example:
    >>> "link_marks" in dir(ChangeQuery), "changes" in dir(ChangeBackend)
    (True, True)
"""

from collections.abc import Sequence
from typing import Protocol

from vakr.domain.enums import ObservationType
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.change_marks import LinkMarks, LossMark, PollLosses, ReachRun, StatusLog


class ChangeQuery(Protocol):
    """Bounded reads of what changed, for many subjects at once (E.56)."""

    def link_marks(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId],
        devices: Sequence[DeviceId], window: TimeWindow,
    ) -> LinkMarks:  # fmt: skip
        """Return the newest status record and SNMP answer for one page of ports.

        Args:
            collector_id: The collector.
            interfaces: The ports.
            devices: Their devices.
            window: Where to look.

        Returns:
            LinkMarks: What is stored; a subject without any is left out.

        Raises:
            ValidationError: For too many subjects.
            StorageError: If the store is unavailable.
        """
        ...

    def last_traffic(
        self, collectors: Sequence[CollectorId], interfaces: Sequence[InterfaceId],
        window: TimeWindow,
    ) -> dict[InterfaceId, int]:  # fmt: skip
        """Return when each port last carried traffic, as any of the collectors saw it.

        Name only ports that are not up: one that is up and idle is read back to the
        start of the window.

        Args:
            collectors: The collectors.
            interfaces: The ports.
            window: How far back to look.

        Returns:
            dict[InterfaceId, int]: The time of the newest sample with traffic, epoch
            microseconds; a port without one is left out, and so is a poll that was not made.

        Raises:
            ValidationError: For too many subjects.
            StorageError: If the store is unavailable.
        """
        ...

    def status_log(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId], window: TimeWindow
    ) -> dict[InterfaceId, StatusLog]:
        """Return the status records of many ports, each with the record before the window.

        Args:
            collector_id: The collector.
            interfaces: The ports.
            window: The window on the Stage 1 time.

        Returns:
            dict[InterfaceId, StatusLog]: Every port with a record in the window or before
            it: what one collector knew before counts beside another one's record.

        Raises:
            ValidationError: For too many subjects.
            StorageError: If the store is unavailable.
        """
        ...

    def lossy(
        self, kind: ObservationType, collector_id: CollectorId, devices: Sequence[DeviceId],
        window: TimeWindow,
    ) -> frozenset[DeviceId]:  # fmt: skip
        """Return the devices with at least one loss in the window that nobody planned.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            frozenset[DeviceId]: Those that lost a poll.

        Raises:
            ValidationError: For another kind or too many subjects.
            StorageError: If the store is unavailable.
        """
        ...

    def reach_runs(
        self, kind: ObservationType, collector_id: CollectorId, devices: Sequence[DeviceId],
        window: TimeWindow, gap_us: int,
    ) -> dict[DeviceId, tuple[ReachRun, ...]]:  # fmt: skip
        """Return each device's runs of answers and losses.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector_id: The collector.
            devices: The devices.
            window: The window.
            gap_us: The longest pause inside one run, in microseconds.

        Returns:
            dict[DeviceId, tuple[ReachRun, ...]]: Runs, oldest first; a device without a
            result is left out.

        Raises:
            ValidationError: For another kind or too many subjects.
            StorageError: If the store is unavailable.
        """
        ...

    def intervals(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, int]:
        """Return the longest effective poll interval of each device in the window.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window on the scheduled time.

        Returns:
            dict[DeviceId, int]: Seconds; a device without a poll record is left out.

        Raises:
            ValidationError: For too many subjects.
            StorageError: If the store is unavailable.
        """
        ...

    def losses(
        self, kind: ObservationType, collector_id: CollectorId, devices: Sequence[DeviceId],
        window: TimeWindow,
    ) -> dict[DeviceId, LossMark]:  # fmt: skip
        """Return when each device stopped answering.

        Args:
            kind: ``ICMP`` or ``SNMP_DEVICE``.
            collector_id: The collector.
            devices: Devices that are down now.
            window: How far back to look.

        Returns:
            dict[DeviceId, LossMark]: One mark for each device with a result in the window.

        Raises:
            ValidationError: For another kind or too many subjects.
            StorageError: If the store is unavailable.
        """
        ...

    def poll_losses(
        self, device_id: DeviceId, collector_id: CollectorId, window: TimeWindow
    ) -> PollLosses:
        """Count the ping polls of a window, whatever their flags of maintenance.

        Args:
            device_id: The device.
            collector_id: The collector.
            window: The window.

        Returns:
            PollLosses: The counts of the polls that are kept one by one.

        Raises:
            StorageError: If the store is unavailable.
        """
        ...


class ChangeBackend(TelemetryBackend, Protocol):
    """A telemetry backend that also says what changed."""

    @property
    def changes(self) -> ChangeQuery:
        """Reads of what changed.

        Args:
            None

        Returns:
            ChangeQuery: The port.

        Raises:
            None
        """
        ...
