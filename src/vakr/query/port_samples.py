"""The newest samples of the ports that one answer shows, each read once (E.59 #7, E.61 #25).

An order that looks at current values reads the ports of the whole network, and a custom
page has many lists of the same ports. ``SeenPorts`` reads all that a list lacks at once,
and keeps it for the rest of the answer. The time of many reads, one for each device, grew
with the square of the network.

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

from collections.abc import Callable, Sequence
from datetime import datetime

from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.state import CurrentInterfaceState
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.detail import read_interface_states

type OpenBackend = Callable[[], TelemetryBackend] | None
type Samples = dict[InterfaceId, CurrentInterfaceState]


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
        self._trouble: dict[tuple[CollectorId, DeviceId], str] = {}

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
