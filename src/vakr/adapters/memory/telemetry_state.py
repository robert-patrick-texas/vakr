"""In-memory ``CurrentStateQuery`` (STATE-001..004, DB-005).

State is computed on demand from stored observations, which is exactly the
"rebuildable from observations" property STATE-002 asks of optimised
projections elsewhere.

Dependencies:
    vakr.adapters.memory.telemetry_store, paging: Storage and keyset paging.
    vakr.domain.projections: Which observation is current, and age/freshness.

Safety:
    Per-collector evidence is never merged (STATE-004).

Example:
    >>> from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
    >>> MemoryCurrentStateQuery(MemoryTelemetryStore()).__class__.__name__
    'MemoryCurrentStateQuery'
"""

import itertools
from collections.abc import Collection, Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.observations import (
    DevicePoll,
    IcmpObservation,
    InterfaceObservation,
    Observation,
    SnmpDeviceObservation,
)
from vakr.domain.paging import Page, PageRequest, paginate
from vakr.domain.projections import (
    build_device_state,
    build_interface_state,
    is_evidence,
    latest,
    latest_evidence,
)
from vakr.domain.state import CurrentDeviceState, CurrentInterfaceState
from vakr.domain.timestamps import require_utc
from vakr.ports.telemetry.query import PortRates


class MemoryCurrentStateQuery:
    """``CurrentStateQuery`` over a ``MemoryTelemetryStore``."""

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

    def _of[T: Observation](self, kind: type[T], collector_id: UUID) -> list[T]:
        """Return stored observations of one class from one collector.

        Args:
            kind: Observation class.
            collector_id: The collector.

        Returns:
            list[T]: The observations, unordered.

        Raises:
            None
        """
        return [
            o for o in list(self._store.observations.values())
            if isinstance(o, kind) and o.collector_id == collector_id
        ]  # fmt: skip

    def device_state(
        self, device_id: DeviceId, collector_id: CollectorId, *, now: datetime
    ) -> CurrentDeviceState | None:
        """Return a device's state from one collector.

        Args:
            device_id: The device.
            collector_id: The collector.
            now: Reference time (UTC).

        Returns:
            CurrentDeviceState | None: The state, or ``None`` without evidence.

        Raises:
            ValidationError: If ``now`` is not UTC.
        """
        require_utc(now, "now")
        icmp = latest_evidence(
            o for o in self._of(IcmpObservation, collector_id) if o.device_id == device_id
        )
        snmp = latest_evidence(
            o for o in self._of(SnmpDeviceObservation, collector_id) if o.device_id == device_id
        )
        poll = latest(o for o in self._of(DevicePoll, collector_id) if o.device_id == device_id)
        return build_device_state(device_id, collector_id, icmp=icmp, snmp=snmp, poll=poll, now=now)

    def interface_state(
        self, interface_id: InterfaceId, collector_id: CollectorId, *, now: datetime
    ) -> CurrentInterfaceState | None:
        """Return an interface's state from one collector.

        Args:
            interface_id: The interface.
            collector_id: The collector.
            now: Reference time (UTC).

        Returns:
            CurrentInterfaceState | None: The state, or ``None`` without a sample.

        Raises:
            ValidationError: If ``now`` is not UTC.
        """
        require_utc(now, "now")
        samples = self._of(InterfaceObservation, collector_id)
        sample = latest_evidence(o for o in samples if o.interface_id == interface_id)
        if sample is None:
            return None
        poll = next(
            (p for p in self._of(DevicePoll, collector_id) if p.poll_id == sample.poll_id), None
        )
        interval = poll.effective_interval_s if poll is not None else None
        return build_interface_state(sample, effective_interval_s=interval, now=now)

    def all_device_states(
        self, collector_id: CollectorId, *, now: datetime, limit: int
    ) -> tuple[CurrentDeviceState, ...]:
        """Return the state of every device with one from one collector, by device ID.

        Args:
            collector_id: The collector.
            now: Reference time (UTC).
            limit: Most devices.

        Returns:
            tuple[CurrentDeviceState, ...]: The states.

        Raises:
            ValidationError: If ``now`` is not UTC.
        """
        require_utc(now, "now")
        found: dict[type[Observation], dict[UUID, list[Any]]] = {}
        for kind in (IcmpObservation, SnmpDeviceObservation, DevicePoll):
            groups = found[kind] = {}
            for o in self._of(kind, collector_id):
                groups.setdefault(o.device_id, []).append(o)
        ids = sorted(found[IcmpObservation].keys() | found[SnmpDeviceObservation].keys(), key=str)
        states = (
            build_device_state(DeviceId(i), collector_id, now=now,
                               icmp=latest_evidence(found[IcmpObservation].get(i, ())),
                               snmp=latest_evidence(found[SnmpDeviceObservation].get(i, ())),
                               poll=latest(found[DevicePoll].get(i, ())))
            for i in ids
        )  # fmt: skip
        return tuple(itertools.islice((s for s in states if s is not None), max(limit, 0)))

    def device_states(
        self, collector_id: CollectorId, page: PageRequest, *, now: datetime
    ) -> Page[CurrentDeviceState]:
        """List device states from one collector, by device ID.

        Args:
            collector_id: The collector.
            page: Limit and cursor.
            now: Reference time (UTC).

        Returns:
            Page[CurrentDeviceState]: The page.

        Raises:
            ValidationError: If the cursor is invalid or ``now`` is not UTC.
        """
        require_utc(now, "now")
        evidence = [
            *self._of(IcmpObservation, collector_id),
            *self._of(SnmpDeviceObservation, collector_id),
        ]
        ids = {o.device_id for o in evidence if is_evidence(o)}
        ids_page = paginate(ids, lambda i: (str(i),), page)
        states = [self.device_state(DeviceId(i), collector_id, now=now) for i in ids_page.items]
        return Page(tuple(s for s in states if s is not None), ids_page.next_cursor, ids_page.total)

    def interface_states(
        self, device_id: DeviceId, collector_id: CollectorId, page: PageRequest, *, now: datetime
    ) -> Page[CurrentInterfaceState]:
        """List a device's interface states from one collector, by interface ID.

        Args:
            device_id: The device.
            collector_id: The collector.
            page: Limit and cursor.
            now: Reference time (UTC).

        Returns:
            Page[CurrentInterfaceState]: The page.

        Raises:
            ValidationError: If the cursor is invalid or ``now`` is not UTC.
        """
        require_utc(now, "now")
        samples = [
            o for o in self._of(InterfaceObservation, collector_id) if o.device_id == device_id
        ]
        ids = {o.interface_id for o in samples if is_evidence(o)}
        ids_page = paginate(ids, lambda i: (str(i),), page)
        states = [
            self.interface_state(InterfaceId(i), collector_id, now=now) for i in ids_page.items
        ]
        return Page(tuple(s for s in states if s is not None), ids_page.next_cursor, ids_page.total)

    def interface_states_of(
        self, ports: Mapping[DeviceId, Collection[InterfaceId]], collector_id: CollectorId, *,
        now: datetime, most: int,
    ) -> dict[InterfaceId, CurrentInterfaceState]:  # fmt: skip
        """Return the states of some interfaces of many devices; see the port.

        Args:
            ports: The interfaces, by device.
            collector_id: The collector.
            now: Reference time (UTC).
            most: Most interfaces of one device that count.

        Returns:
            dict[InterfaceId, CurrentInterfaceState]: By interface.

        Raises:
            ValidationError: If ``now`` is not UTC.
        """
        require_utc(now, "now")
        every = {p.poll_id: p.effective_interval_s for p in self._of(DevicePoll, collector_id)}
        return {
            i: build_interface_state(o, effective_interval_s=every.get(o.poll_id), now=now)
            for i, o in self._newest(ports, collector_id, most).items()
        }

    def interface_rates_of(
        self, ports: Mapping[DeviceId, Collection[InterfaceId]], collector_id: CollectorId, *,
        most: int,
    ) -> dict[InterfaceId, PortRates]:  # fmt: skip
        """Return the rates of the newest samples of some interfaces; see the port.

        Args:
            ports: The interfaces, by device.
            collector_id: The collector.
            most: Most interfaces of one device that count.

        Returns:
            dict[InterfaceId, PortRates]: By interface.

        Raises:
            None
        """
        newest = self._newest(ports, collector_id, most)
        return {i: (o.in_bps, o.out_bps) for i, o in newest.items()}

    def _newest(
        self, ports: Mapping[DeviceId, Collection[InterfaceId]], collector_id: CollectorId,
        most: int,
    ) -> dict[InterfaceId, InterfaceObservation]:  # fmt: skip
        """Return the newest sample of some interfaces of many devices.

        Args:
            ports: The interfaces, by device.
            collector_id: The collector.
            most: Most interfaces of one device that count.

        Returns:
            dict[InterfaceId, InterfaceObservation]: By interface.

        Raises:
            None
        """
        found: dict[DeviceId, dict[InterfaceId, list[InterfaceObservation]]] = {}
        for o in self._of(InterfaceObservation, collector_id):
            if o.device_id in ports and is_evidence(o):
                found.setdefault(o.device_id, {}).setdefault(o.interface_id, []).append(o)
        return {
            i: o for device, mine in found.items()
            for i in sorted(mine, key=str)[: max(most, 0)]
            if i in ports[device] and (o := latest(mine[i])) is not None
        }  # fmt: skip
