"""Current values of a cross-device interface list (12.5, E.59 #7, E.66, E.87).

``list_rows`` returns the reader of one request. It reads the newest samples of many ports in
one read and builds rows with ``interface_page.PortPage``, so the global list says
exactly what the device screen says about an interface. An order by traffic or by use reads
the rates alone. The ports of a device that the collector of the answer does not read come
from the one that does: one more read for each such collector, and none without a choice.

Dependencies:
    vakr.query.port_samples, interface_page, list_ports: The reads, the states, the rows.
    vakr.query.interface_reads: What a list asks of a reader.

Safety:
    Bounded per device (E.29); a telemetry problem leaves every value "—"
    with the reason and is reported once in the view's ``telemetry``.

Example:
    >>> _reading(None).value, _reading("no telemetry database yet").value
    ('ok', 'unavailable')
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from functools import partial

from vakr.domain.catalog import Collector
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.state import CurrentInterfaceState
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.query import PortRates
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_order import OK
from vakr.query.interface_page import PageRead, PortPage
from vakr.query.interface_reads import RowReader
from vakr.query.list_ports import MixedPorts, ReadPorts
from vakr.query.port_samples import SeenPorts
from vakr.query.read_by import NOBODY, ReadBy
from vakr.query.settings import QuerySettings
from vakr.query.views import Reading

_NO_COLLECTOR = "no collector has been registered yet"


class _Reader:
    """The ``RowReader`` of one request: the current values of each port from one collector."""

    def __init__(
        self, telemetry: Callable[[], TelemetryBackend] | None, by: ReadBy,
        now: datetime, settings: QuerySettings, seen: SeenPorts,
    ) -> None:  # fmt: skip
        """Bind the request; see ``list_rows``.

        Args:
            telemetry: Opens a telemetry view, or ``None``.
            by: The collector of the answer, and the devices that another one reads.
            now: Reference time (UTC).
            settings: Bounds.
            seen: What the request, or the answer that it is part of, has read already.

        Returns:
            None

        Raises:
            None
        """
        self._telemetry, self._by, self._now = telemetry, by, now
        self._settings, self._seen = settings, seen
        self._states: dict[CollectorId | None, dict[InterfaceId, CurrentInterfaceState]] = {}

    def __call__(
        self, index: CatalogIndex, interfaces: Sequence[Interface]
    ) -> tuple[ReadPorts | MixedPorts, Reading]:
        """Read the current values of some interfaces.

        Args:
            index: The inventory.
            interfaces: The interfaces, in output order.

        Returns:
            tuple: What was read of them, and ``ok`` or why values are missing.

        Raises:
            None
        """
        groups = self._by.groups(interfaces)
        read = [self._read(index, collector, mine) for collector, mine in groups]
        if len(read) == 1:
            return read[0]
        trouble = next((r for _, r in read if r.value != OK.value), OK)
        parts = [(ports, mine) for (ports, _), (_, mine) in zip(read, groups, strict=True)]
        return MixedPorts(parts), trouble

    def _read(
        self, index: CatalogIndex, collector: Collector | None, interfaces: Sequence[Interface]
    ) -> tuple[ReadPorts, Reading]:
        """Read the current values of the interfaces of one collector.

        Args:
            index: The inventory.
            collector: The collector; ``None`` when nobody reads them.
            interfaces: The interfaces, in output order.

        Returns:
            tuple: What was read of them, and ``ok`` or why values are missing.

        Raises:
            None
        """
        states = self._states.setdefault(collector.id if collector else None, {})
        telemetry = None
        if collector is not None:
            most = self._settings.limits.max_device_interfaces
            found, telemetry = self._seen.read(
                self._telemetry, interfaces, collector.id, self._now, most
            )
            states.update(found)
        elif self._by.usual is None:
            telemetry = _NO_COLLECTOR
        problem = NOBODY if collector is None and telemetry is None else telemetry
        page = PageRead(self._telemetry, collector, self._now, self._settings, problem,
                        index.collectors)  # fmt: skip
        # '' and None are two things: nobody reads these, or the collector of the view does.
        other = None if collector == self._by.usual else collector.position if collector else ""
        ports = ReadPorts(index, states, partial(PortPage, page, interfaces, index.devices, states),
                          other)  # fmt: skip
        return ports, _reading(telemetry)

    def rates(
        self, interfaces: Sequence[Interface]
    ) -> tuple[Mapping[InterfaceId, PortRates], Reading]:
        """Read the rates of the newest samples of some interfaces (E.66).

        Args:
            interfaces: The interfaces.

        Returns:
            tuple: The rates by ID, and ``ok`` or why some are missing.

        Raises:
            None
        """
        if self._by.usual is None:
            return {}, _reading(_NO_COLLECTOR)
        most, trouble = self._settings.limits.max_device_interfaces, None
        found: dict[InterfaceId, PortRates] = {}
        groups = self._by.groups(interfaces)
        for collector, mine in groups:
            if collector is None:
                continue
            rates, problem = self._seen.rates(self._telemetry, mine, collector.id, self._now, most)
            trouble = trouble or problem
            if len(groups) == 1:
                return rates, _reading(problem)
            # What was read before may hold a port from a collector that no longer counts.
            found |= {i.id: rates[i.id] for i in mine if i.id in rates}
        return found, _reading(trouble)


def _reading(problem: str | None) -> Reading:
    """Say whether current values could be read.

    Args:
        problem: Why some are missing, if they are.

    Returns:
        Reading: ``ok``, or the reason.

    Raises:
        None
    """
    return OK if problem is None else Reading(f"unavailable: {problem}", "unavailable", problem)


def list_rows(
    telemetry: Callable[[], TelemetryBackend] | None,
    by: ReadBy,
    now: datetime,
    settings: QuerySettings,
    seen: SeenPorts | None = None,
) -> RowReader:
    """Return a reader of list rows with current values, for one request.

    Args:
        telemetry: Opens a telemetry view, or ``None``.
        by: The collector of the answer, and the devices that another one reads.
        now: Reference time (UTC).
        settings: Bounds.
        seen: What one answer has read already, so that its lists read each port once.

    Returns:
        RowReader: Builds rows for given interfaces, plus the telemetry reading.

    Raises:
        None
    """
    # A request that reads again keeps what it has (E.59 #7), and the lists of one answer
    # share it (E.61 #13).
    known = SeenPorts() if seen is None else seen
    return _Reader(telemetry, by, now, settings, known)
