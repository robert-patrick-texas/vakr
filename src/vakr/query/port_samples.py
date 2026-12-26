"""The newest samples of the ports that one answer shows, each read once (E.59 #7, E.61 #25).

An order that looks at current values reads the ports of the whole network, and a custom
page has many lists of the same ports. ``SeenPorts`` reads all that a list lacks at once,
and keeps it for the rest of the answer. The time of many reads, one for each device, grew
with the square of the network. An order by traffic or by use needs the two rates of a sample
alone, and reads no more of the ports that no list has read (E.66).

Dependencies:
    vakr.ports.telemetry: One read of the ports of many devices.
    vakr.query.detail: The read of one device, for a store in trouble.

Safety:
    Read-only and bounded by the ports in scope (E.29). Trouble with the store is told, never
    raised (invariant 2). It lives for one answer.

Example:
    >>> SeenPorts().read(None, (), None, None, 10)
    ({}, None)
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime

from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.state import CurrentInterfaceState
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.query import PortRates
from vakr.query.detail import read_interface_states

type OpenBackend = Callable[[], TelemetryBackend] | None
type Samples = dict[InterfaceId, CurrentInterfaceState]


def rates_in(sample: CurrentInterfaceState | None) -> PortRates:
    """Return the rates of a sample.

    Args:
        sample: The newest sample of a port, if any.

    Returns:
        PortRates: Inbound and outbound; both ``None`` without a sample, never 0.

    Raises:
        None
    """
    return (sample.observation.in_bps, sample.observation.out_bps) if sample else (None, None)


class SeenPorts:
    """The samples that one answer has read, from any position."""

    def __init__(self) -> None:
        """Start with none.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._samples: dict[tuple[CollectorId, InterfaceId], CurrentInterfaceState | None] = {}
        self._rates: dict[CollectorId, dict[InterfaceId, PortRates]] = {}
        self._trouble: dict[tuple[CollectorId, DeviceId], str] = {}

    def rates(
        self, open_backend: OpenBackend, interfaces: Sequence[Interface],
        collector_id: CollectorId, now: datetime, cap: int,
    ) -> tuple[Mapping[InterfaceId, PortRates], str | None]:  # fmt: skip
        """Return the rates of the newest samples of some ports: what ``read`` gives, for less.

        Args:
            open_backend: Opens a telemetry view; ``None`` when there is no store.
            interfaces: The ports.
            collector_id: The collector whose samples to read.
            now: Reference time (UTC).
            cap: Most samples of one device (E.29).

        Returns:
            tuple[Mapping[InterfaceId, PortRates], str | None]: The rates by port, with those of
            other ports that were read before, and why some cannot be read (or ``None``).

        Raises:
            None
        """
        troubled = self._trouble and any(
            (collector_id, i.device_id) in self._trouble for i in interfaces
        )
        if open_backend is not None and not troubled:
            known = self._rates.setdefault(collector_id, {})
            new: dict[DeviceId, list[InterfaceId]] = {}
            for i in interfaces:
                if i.id in known:
                    continue
                if (key := (collector_id, i.id)) in self._samples:
                    known[i.id] = rates_in(self._samples[key])
                else:
                    new.setdefault(i.device_id, []).append(i.id)
            try:
                if new:
                    found = open_backend().current.interface_rates_of(new, collector_id, most=cap)
                    known |= {i: found.get(i, (None, None)) for ids in new.values() for i in ids}
            except StorageError:
                pass  # whole samples then show how much of the store can be read, and why
            else:
                return known, None
        samples, why = self.read(open_backend, interfaces, collector_id, now, cap)
        return {i: rates_in(sample) for i, sample in samples.items()}, why

    def read(
        self, open_backend: OpenBackend, interfaces: Sequence[Interface],
        collector_id: CollectorId, now: datetime, cap: int,
    ) -> tuple[Samples, str | None]:  # fmt: skip
        """Return the newest samples of some ports, and read those that are still missing.

        Args:
            open_backend: Opens a telemetry view; ``None`` when there is no store.
            interfaces: The ports, in output order.
            collector_id: The collector whose samples to show.
            now: Reference time (UTC).
            cap: Most samples of one device (E.29).

        Returns:
            tuple[Samples, str | None]: The samples by port, as far as the first device whose
            ports cannot be read, and why they cannot (or ``None``).

        Raises:
            None
        """
        ports: dict[DeviceId, list[InterfaceId]] = {}
        for i in interfaces:
            ports.setdefault(i.device_id, []).append(i.id)
        new = {}
        for device, ids in ports.items():
            missing = [i for i in ids if (collector_id, i) not in self._samples]
            if missing and (collector_id, device) not in self._trouble:
                new[device] = missing
        if new:
            self._fetch(open_backend, new, collector_id, now, cap)
        found: Samples = {}
        for device, ids in ports.items():
            if (why := self._trouble.get((collector_id, device))) is not None:
                return found, why
            found.update({i: s for i in ids if (s := self._samples[collector_id, i]) is not None})
        return found, None

    def _fetch(
        self, open_backend: OpenBackend, ports: dict[DeviceId, list[InterfaceId]],
        collector_id: CollectorId, now: datetime, cap: int,
    ) -> None:  # fmt: skip
        """Read ports that no list of the answer has asked for.

        Args:
            open_backend: Opens a telemetry view; ``None`` when there is no store.
            ports: The ports, by device.
            collector_id: The collector.
            now: Reference time (UTC).
            cap: Most samples of one device.

        Returns:
            None

        Raises:
            None
        """
        if open_backend is not None:
            try:
                current = open_backend().current
                found = current.interface_states_of(ports, collector_id, now=now, most=cap)
            except StorageError:
                pass  # each device by itself then shows how much of the store can be read
            else:
                self._samples |= {(collector_id, i): found.get(i)
                                  for ids in ports.values() for i in ids}  # fmt: skip
                return
        for device, ids in ports.items():
            mine, why = read_interface_states(open_backend, device, collector_id, now, cap)
            if why is not None:
                self._trouble[collector_id, device] = why
                return
            self._samples |= {(collector_id, i): mine.get(i) for i in ids}
