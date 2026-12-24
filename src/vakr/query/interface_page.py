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
from vakr.domain.enums import AdminState, InterestClass, InterfaceLifecycle
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.state import CurrentInterfaceState
from vakr.domain.timestamps import from_epoch_us
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.detail_views import InterfaceRow
from vakr.query.interface_links import LinkRule, LinkSeen, link_view, sample_traffic
from vakr.query.interface_rows import PING_STATE, interface_row, pinged
from vakr.query.interface_status import NOTHING, read_marks, shown_down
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
    """

    telemetry: Callable[[], TelemetryBackend] | None
    collector: Collector | None
    now: datetime
    settings: QuerySettings = field(default_factory=QuerySettings)
    problem: str | None = None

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
    rules = {i.id: LinkRule(read.now, read.settings.freshness,
                            _interval(devices.get(i.device_id), read.settings),
                            read.settings.stale_after) for i in interfaces}  # fmt: skip
    quiet = [i.id for i in interfaces if not rules[i.id].fresh(_sampled(samples.get(i.id)))]
    marks, problem = NOTHING, read.problem
    if problem is None:
        marks, problem = read_marks(read.telemetry, read.collector.id if read.collector else None,
                                    interfaces, quiet, read.now)  # fmt: skip
    rows = []
    for i in interfaces:
        device, sample = devices.get(i.device_id), samples.get(i.id)
        traffic = marks.traffic_us.get(i.id)
        answered = marks.answered_us.get(i.device_id)
        seen = LinkSeen(sample, marks.status.get(i.id),
                        None if answered is None else from_epoch_us(answered),
                        sample_traffic(sample) if traffic is None else from_epoch_us(traffic),
                        )  # fmt: skip
        link = link_view(i, seen, rules[i.id], blocked(i, device, problem))
        down = shown_down(i, marks.status, sample)
        rows.append(interface_row(i, sample, read.position, down, ping=pinged(device),
                                  freshness=read.settings.freshness, link=link))  # fmt: skip
    return rows


def _sampled(sample: CurrentInterfaceState | None) -> datetime | None:
    """Return when a port was last sampled.

    Args:
        sample: Its newest sample, if any.

    Returns:
        datetime | None: The time.

    Raises:
        None
    """
    return None if sample is None else sample.observed_at


def _interval(device: Device | None, settings: QuerySettings) -> float:
    """Return the poll interval that a device's readings are judged by (E.3).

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
