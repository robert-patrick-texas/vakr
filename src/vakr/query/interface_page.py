"""Build the interface rows of one page: samples, status records, and the link's word (E.56).

A device's page, the lists and the dashboards all show the same row, so they
all build it here. The caller has read the newest samples; this module reads
what else a page needs, once for the page and not once for each row: each
port's newest status record, the last traffic of the ports that are not up,
and when their devices last answered SNMP.

Dependencies:
    vakr.query.interface_rows, interface_links, interface_status: The row, the word, the reads.

Safety:
    Read-only and bounded by the page. Telemetry that can't be read leaves each
    port "Unknown" with the reason, never "Down" (invariant 2).

Example:
    >>> PageRead(None, None, datetime(2026, 1, 1)).position
    'any collector'
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.domain.enums import AdminState, Freshness, InterestClass, InterfaceLifecycle
from vakr.domain.errors import StorageError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.state import CurrentInterfaceState, FreshnessRule
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.query.detail_views import InterfaceRow, LinkView
from vakr.query.header_health import collector_trouble
from vakr.query.interface_links import LinkRule, LinkSeen, link_view, sample_traffic
from vakr.query.interface_rows import PING_STATE, interface_row, pinged
from vakr.query.interface_status import NOTHING, read_marks, read_traffic, shown_down
from vakr.query.read_by import NOBODY
from vakr.query.settings import QuerySettings


@dataclass(frozen=True, slots=True)
class PageRead:
    """Where a page's values come from.

    Attributes:
        telemetry: Opens a telemetry view, or ``None`` without a store.
        collector: The position whose values it shows, if any.
        now: Reference time (UTC).
        settings: Defaults and bounds.
        problem: Why telemetry can't be read, if it can't.
        collectors: Every collector: any of them may have seen a port's last traffic.
    """

    telemetry: Callable[[], TelemetryBackend] | None
    collector: Collector | None
    now: datetime
    settings: QuerySettings = field(default_factory=QuerySettings)
    problem: str | None = None
    collectors: Sequence[Collector] = ()

    @property
    def position(self) -> str:
        """Name the position, for the "no sample" reason.

        Args:
            None

        Returns:
            str: Its label, or ``any collector``.

        Raises:
            None
        """
        return self.collector.position if self.collector else "any collector"


def blocked(interface: Interface, device: Device | None, problem: str | None) -> str | None:
    """Say why vakr can't know the state of a port, whatever is stored of it.

    Args:
        interface: The port.
        device: Its device, if known.
        problem: Why telemetry can't be read, if it can't.

    Returns:
        str | None: The reason; ``None`` when its readings count.

    Raises:
        None
    """
    if interface.lifecycle is InterfaceLifecycle.RETIRED:
        return "retired: not polled"
    if interface.interest is InterestClass.IGNORED:
        return "ignored: not polled"
    if pinged(device):
        return PING_STATE
    if device is not None and device.admin_state in (AdminState.DISABLED, AdminState.RETIRED):
        return f"the device is {device.admin_state.value}: not polled"
    return problem


class PortPage:
    """What one read holds of some ports: the state of each now, and its row when asked for.

    An order looks at the states of thousands of ports and shows the rows of a hundred.

    Attributes:
        links: The state of each port, by ID.
    """

    def __init__(
        self, read: PageRead, interfaces: Sequence[Interface], devices: Mapping[DeviceId, Device],
        samples: Mapping[InterfaceId, CurrentInterfaceState],
    ) -> None:  # fmt: skip
        """Read what the ports need beside their samples, once for all of them.

        Args:
            read: Where the values come from.
            interfaces: The ports.
            devices: Their devices, by ID.
            samples: Their newest samples from the shown position.

        Returns:
            None

        Raises:
            None
        """
        self._read, self._devices, self._samples = read, devices, samples
        freshness, stale_after = read.settings.freshness, read.settings.stale_after
        marks, trouble, problem = NOTHING, None, read.problem
        if problem is None:
            marks, problem = read_marks(
                read.telemetry, read.collector.id if read.collector else None, interfaces, read.now
            )
        if problem is None:
            trouble = _trouble(read)
        quiet = [] if problem else [i.id for i in interfaces if _quiet(
            samples.get(i.id), marks.status.get(i.id), freshness)]  # fmt: skip
        traffic = read_traffic(read.telemetry, [c.id for c in read.collectors], quiet,
                               read.now - stale_after, read.now)  # fmt: skip
        self._marks = marks
        self.links: dict[InterfaceId, LinkView] = {}
        for i in interfaces:
            device, sample = devices.get(i.device_id), samples.get(i.id)
            answered = marks.answered_us.get(i.device_id)
            known = [at for at in (traffic.get(i.id), sample_traffic(sample)) if at is not None]
            seen = LinkSeen(sample, marks.status.get(i.id),
                            None if answered is None else from_epoch_us(answered),
                            max(known, default=None), trouble)  # fmt: skip
            interval = marks.interval_s.get(i.device_id) or _interval(device, read.settings)
            rule = LinkRule(read.now, freshness, interval, stale_after)
            self.links[i.id] = link_view(i, seen, rule, blocked(i, device, problem))

    def row(self, interface: Interface) -> InterfaceRow:
        """Build the row of one port.

        Args:
            interface: One of the ports that were read.

        Returns:
            InterfaceRow: Its row.

        Raises:
            KeyError: If the port was not read.
        """
        sample, read = self._samples.get(interface.id), self._read
        return interface_row(
            interface, sample, read.position, shown_down(interface, self._marks.status, sample),
            ping=pinged(self._devices.get(interface.device_id)),
            freshness=read.settings.freshness, link=self.links[interface.id],
            why=NOBODY if read.problem == NOBODY else None,
        )  # fmt: skip


def page_rows(
    read: PageRead, interfaces: Sequence[Interface], devices: Mapping[DeviceId, Device],
    samples: Mapping[InterfaceId, CurrentInterfaceState],
) -> list[InterfaceRow]:  # fmt: skip
    """Build the rows of one page, in the order given.

    Args:
        read: Where the values come from.
        interfaces: The interfaces of the page.
        devices: Their devices, by ID.
        samples: Their newest samples from the shown position.

    Returns:
        list[InterfaceRow]: One row for each interface.

    Raises:
        None
    """
    page = PortPage(read, interfaces, devices, samples)
    return [page.row(i) for i in interfaces]


def _trouble(read: PageRead) -> str | None:
    """Say what keeps the shown collector from giving readings, if anything does.

    Args:
        read: Where the values come from.

    Returns:
        str | None: The trouble in operator words.

    Raises:
        None
    """
    if read.telemetry is None or read.collector is None:
        return None
    try:
        report = read.telemetry().collector_health.latest(read.collector.id)
    except StorageError:
        return None  # the marks were read a moment ago; the next view says what is wrong
    return collector_trouble(read.collector, report, read.now, read.settings)


def _quiet(
    sample: CurrentInterfaceState | None, mark: StatusMark | None, freshness: FreshnessRule
) -> bool:
    """Tell whether a port's last traffic must be looked for: it is not up, or nobody knows.

    Args:
        sample: Its newest sample, if any.
        mark: Its newest status record, if any.
        freshness: The freshness rule.

    Returns:
        bool: ``True`` without a fresh sample, and for a port that went down after its last
        one, which may have been idle by then.

    Raises:
        None
    """
    if not _fresh(sample, freshness) or sample is None:
        return True
    return mark is not None and not mark.up_up and mark.ts_us > to_epoch_us(sample.observed_at)


def _fresh(sample: CurrentInterfaceState | None, freshness: FreshnessRule) -> bool:
    """Tell whether a port has a fresh sample (E.3).

    Args:
        sample: Its newest sample, if any.
        freshness: The freshness rule.

    Returns:
        bool: ``False`` without one.

    Raises:
        None
    """
    if sample is None:
        return False
    return freshness.judge(sample.age, sample.effective_interval_s) is Freshness.FRESH


def _interval(device: Device | None, settings: QuerySettings) -> float:
    """Return the poll interval of a device whose polls are not stored (E.3).

    Args:
        device: The device, if known.
        settings: The default interval.

    Returns:
        float: Seconds.

    Raises:
        None
    """
    own = device.poll_interval_s if device is not None else None
    return float(own or settings.default_interval_s)
