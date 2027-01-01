"""What each collector sees of a device, and which of them a row shows (STATE-004, MPOS-007).

A collector that a person set to Off has no part in a device's state, so it
has no judgement here. The list of positions still names it, as Off
(MPOS-009, Appendix E.86).

Dependencies:
    vakr.query.evidence, labels, text, views: Judgement, words, formats, models.
    vakr.query.reads_from: The one rule for who reads a device by SNMP.
    vakr.domain: The collectors, and the choice for each.

Safety:
    Pure. While a collector that reads SNMP has a fresh reading, a row takes its
    figures from it and not from one that only pings: the port figures would
    come and go with each ping of the other one.

Example:
    >>> OFF_VIEW.label
    'Off'
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import Freshness, StatusBucket, StatusColor
from vakr.domain.inventory import Device
from vakr.domain.source import POLLED
from vakr.inventory.collectors import off_everywhere
from vakr.logic.natural import natural_key
from vakr.logic.status_table import ROW_SEVERITY
from vakr.query.evidence import Judgement
from vakr.query.labels import status_view
from vakr.query.read_by import NOBODY
from vakr.query.reads_from import reads_from
from vakr.query.text import age_text
from vakr.query.views import PositionView, Reading, StatusView, missing

OFF_VIEW = StatusView(StatusBucket.OFFLINE, StatusColor.GRAY, "○", "Off", None, ROW_SEVERITY[1])
"""What stands in the list of positions for a collector that is Off: no verdict, so no row."""
WAITS_VIEW = StatusView(StatusBucket.OFFLINE, StatusColor.GRAY, "○", "Waits for its first report",
                        None, ROW_SEVERITY[1])  # fmt: skip
"""The same for a collector that was added before its node ran (MPOS-013)."""


@dataclass(frozen=True, slots=True)
class Seen:
    """One collector's judgement of a device, with the collector record.

    Attributes:
        collector: The collector, or ``None`` when no collector is registered.
        judgement: Its evidence and status.
        mode: What a person chose for it: On or Ping only. One that is Off is not here.
    """

    collector: Collector | None
    judgement: Judgement
    mode: CollectorMode = CollectorMode.ON


def in_position_order(seen: list[Seen]) -> list[Seen]:
    """Sort judgements by natural position order (``east`` before ``west2``).

    Args:
        seen: Judgements.

    Returns:
        list[Seen]: Sorted copy.

    Raises:
        None
    """
    return sorted(seen, key=lambda s: natural_key(s.collector.position if s.collector else ""))


def nobody(device: Device, collectors: Sequence[Collector]) -> str:
    """Say why no collector has a part in the state of a device.

    Args:
        device: The device.
        collectors: The collectors in use.

    Returns:
        str: Operator words.

    Raises:
        None
    """
    if not collectors:
        return "no collector registered"
    return "Off at every collector" if off_everywhere(device, collectors) \
        else "its collector has not reported yet"  # fmt: skip


def shown(seen: list[Seen]) -> Seen:
    """Pick the position whose details a row shows: the newest evidence.

    Args:
        seen: Every position's judgement, at least one, in position order.

    Returns:
        Seen: Newest ``observed_at``; ties and no evidence go to the first position. One that
        only pings counts where no other has fresh evidence (E.86 #5).

    Raises:
        None
    """
    dated = [(s.judgement.state.observed_at, s) for s in seen if s.judgement.state is not None]
    if not dated:
        return seen[0]
    reading = [pair for pair in dated if pair[1].mode is CollectorMode.ON]
    if any(s.judgement.freshness is not Freshness.STALE for _, s in reading):
        dated = reading
    # max() keeps the first of equal keys, so ties go to the earlier position.
    return max(dated, key=lambda pair: pair[0])[1]


def read_ports_of(
    device: Device, collectors: Sequence[Collector], best: Seen
) -> tuple[Collector | None, str | None]:
    """Say whose samples the ports of a device's page show (E.86 #5).

    Args:
        device: The device.
        collectors: Every collector, in position order.
        best: The position whose details the row shows.

    Returns:
        tuple[Collector | None, str | None]: That collector. Where it only pings, the one that
        is set to On, because its last samples and its trouble explain the ports. And why no
        collector reads them, if none does.

    Raises:
        None
    """
    if best.mode is not CollectorMode.PING:
        return best.collector, None
    reader = reads_from(device, collectors, None)
    found = next((c for c in collectors if c.id == reader), None)
    return (found, None) if found else (best.collector, NOBODY)


def position_views(
    device: Device, collectors: Iterable[Collector], seen: Iterable[Seen]
) -> tuple[PositionView, ...]:
    """Return every collector's verdict on a device, and the collectors that have none.

    Args:
        device: The device, which has the choice for each collector.
        collectors: Every collector.
        seen: The judgement of each one that is not Off, and does not wait for its first report.

    Returns:
        tuple[PositionView, ...]: In position order.

    Raises:
        None
    """
    views = [_view(device, s.collector, s.judgement) for s in seen if s.collector is not None]
    judged = {v.collector_id for v in views}
    if others := [c for c in collectors if c.id not in judged]:
        views += [_view(device, c, None) for c in others]
        views.sort(key=lambda v: natural_key(v.position))
    return tuple(views)


def _view(device: Device, collector: Collector, judgement: Judgement | None) -> PositionView:
    """Return one position's line.

    Args:
        device: The device.
        collector: The collector.
        judgement: What it sees; ``None`` for one that is Off, or waits for its first report. A
            last reading says nothing any more, so the line has no age.

    Returns:
        PositionView: The line.

    Raises:
        None
    """
    choice = device.choice_at(collector.id)
    mode, since = (CollectorMode.ON, None) if choice is None else (choice.mode, choice.since)
    nothing = OFF_VIEW if mode is CollectorMode.OFF else WAITS_VIEW
    status = nothing if judgement is None else status_view(judgement.status)
    if judgement is None:
        off = "Off: its readings do not count"
        age = missing(off if mode is CollectorMode.OFF else "it has not reported yet")
    elif judgement.state is None:
        age = missing("no observation from this position")
    else:
        seconds = judgement.state.age.total_seconds()
        age = Reading(age_text(seconds), seconds)
    return PositionView(collector.id, collector.position, status, age, mode, since)


def polled_by(device: Device, positions: Sequence[PositionView]) -> tuple[tuple[str, Reading], ...]:
    """Name the collectors that poll a device, where a person set another one to Off (E.86 #4).

    Args:
        device: The device.
        positions: Every collector's line.

    Returns:
        tuple[tuple[str, Reading], ...]: The fact ``Polled by``, such as ``east``. Nothing where
        no collector is Off, because then all of them poll, nor where none polls: that is so for
        a disabled and a retired device.

    Raises:
        None
    """
    polling = [p.position for p in positions if p.mode is not CollectorMode.OFF]
    if device.admin_state not in POLLED or not polling or len(polling) == len(positions):
        return ()
    who = " and ".join(polling)
    return (("Polled by", Reading(who, who)),)


def position_text(position: PositionView, aged: str) -> str:
    """Write one collector's line for a terminal.

    Args:
        position: The line.
        aged: How the age of its reading follows, such as ``", {}"``.

    Returns:
        str: ``Off``, ``Ping only, ✔ OK, 20 s`` or ``✔ OK, 20 s``.

    Raises:
        None
    """
    if position.mode is CollectorMode.OFF or position.status is WAITS_VIEW:
        return position.status.label
    alone = "Ping only, " if position.mode is CollectorMode.PING else ""
    status = position.status
    return f"{alone}{status.icon} {status.label}{aged.format(position.age.text)}"
