"""Which collector's figures a person sees of a device: the one rule (ADR-042, E.83).

With two collectors a device may be read by one of them alone. Every graph,
list, ranking and page then shows the figures of the collector that reads
it, on both nodes. They all ask this rule, so no two pages disagree.

Dependencies:
    vakr.domain: The device with its choices, and the collectors.

Safety:
    Pure. It uses what a person chose, never what was seen last: the other
    node hears of a choice up to a minute late and polls on until then.

Example:
    >>> reads_from.__name__
    'reads_from'
"""

from collections.abc import Sequence

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device

_BY_SNMP = frozenset({CollectorMode.ON})
_BY_PING = frozenset({CollectorMode.ON, CollectorMode.PING})


def own_collector(collectors: Sequence[Collector], local: str) -> CollectorId | None:
    """Return the ID of this node's own collector.

    Args:
        collectors: Every collector.
        local: Its name (``QuerySettings.local_collector``); empty when it is not known.

    Returns:
        CollectorId | None: The ID; ``None`` when no collector has the name, and never another
        collector's ID in its place.

    Raises:
        None
    """
    return next((c.id for c in collectors if c.name == local), None)


def reads_from(
    device: Device,
    collectors: Sequence[Collector],
    own: CollectorId | None,
    asked: CollectorId | None = None,
    *,
    ping: bool = False,
) -> CollectorId | None:
    """Return the collector whose figures of a device count.

    It is the one that the person asked for. Else it is this node's own, where that one reads
    the device. Else it is the first one that does. A collector that is not expected to poll
    (``Collector.enabled``) is passed over there: it would give no figures.

    Args:
        device: The device.
        collectors: Every collector, in position order (``catalog_index.read_collectors``).
        own: This node's own collector (``own_collector``); ``None`` when it is not known.
        asked: The collector that the person asked for, whatever was chosen for it: what it
            read before stays readable.
        ping: The figures are those of a ping, so a collector that only pings counts too.

    Returns:
        CollectorId | None: The collector; ``None`` when none reads the device.

    Raises:
        None
    """
    if asked is not None:
        return asked
    reading = _BY_PING if ping else _BY_SNMP
    if own is not None and device.mode_at(own) in reading:
        return own
    return next((c.id for c in collectors if c.enabled and device.mode_at(c.id) in reading), None)
