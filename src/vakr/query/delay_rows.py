"""One device's row in a latency plot, each collector apart (E.60, MPOS-008).

A reading counts as "now" while it is fresh (E.3) and its collector is well;
an old one is no delay now, and its time is still given. Far and shaky rest on
the last three polls, not on the newest one alone. A device in maintenance,
disabled or retired is never called far or shaky: a person knows.

Dependencies:
    vakr.logic.usual: The rules of far and shaky.
    vakr.query.device_rows: What each position saw.

Safety:
    Pure. A missing figure stays ``None`` (invariant 1), and a collector in trouble gives
    the reason "collector ...", never "no answer" (invariant 2).

Example:
    >>> words([], None, False)
    []
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vakr.domain.display import Moves
from vakr.domain.enums import CollectorState, Freshness, IcmpState
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.inventory import Device
from vakr.domain.observations import IcmpObservation
from vakr.logic.usual import Direction, Move, is_shaky, judged, move_of
from vakr.ports.telemetry.usual import Ping, UsualFigure
from vakr.query.delay_views import DelayPosition, DelayRow, FarView
from vakr.query.device_rows import Seen
from vakr.query.evidence import Judgement
from vakr.query.labels import status_view
from vakr.query.views import DeviceRow

type FigureKey = tuple[CollectorId, DeviceId]

QUIET_ROWS = frozenset({1, 2})
"""Rows of E.2 that a person set: disabled, retired, maintenance."""
DOWN_ROW, UNKNOWN_ROW = 4, 3
NOT_YET = "not known yet: fewer than 3 days of readings"
NOT_WORKED_OUT = "not known yet: the collector has not worked it out"


def fresh_ping(j: Judgement) -> IcmpObservation | None:
    """Return the ping result that says how a device is now.

    Args:
        j: One collector's judgement.

    Returns:
        IcmpObservation | None: ``None`` when it is old, missing, or from a collector in trouble.

    Raises:
        None
    """
    o = j.icmp
    if o is None or o.state is IcmpState.UNKNOWN or j.freshness is not Freshness.FRESH:
        return None
    return o if j.collector is CollectorState.HEALTHY else None


def words(said: list[str], move: Move | None, shaky: bool) -> list[str]:
    """Add the words for a move and for jitter to what is already said.

    Args:
        said: What stands out so far.
        move: How far the delay is from its usual.
        shaky: The jitter is far above its usual.

    Returns:
        list[str]: The words, the worst first.

    Raises:
        None
    """
    if move is not None:
        slow = move.direction is Direction.SLOWER
        said = [*said, "high latency" if slow else "faster than usual"]
    return [*said, "high jitter"] if shaky else said


def _reason(j: Judgement, loss: float | None, move: Move | None, shaky: bool) -> str | None:
    """Say in a few words what stands out, or why nothing is known.

    Args:
        j: The judgement.
        loss: Loss of the newest fresh poll.
        move: How far the delay is from its usual.
        shaky: The jitter is far above its usual.

    Returns:
        str | None: The words; ``None`` when the label of the status says it all.

    Raises:
        None
    """
    if j.status.row == DOWN_ROW:
        return "no answer"
    if j.status.row == UNKNOWN_ROW:
        return j.status.label.partition(" — ")[2] or None
    return ", ".join(words(["packet loss"] if loss else [], move, shaky)) or None


@dataclass(frozen=True, slots=True)
class Compared:
    """What the readings of now are compared with, and the polls that are judged.

    Attributes:
        figures: The stored usual figures.
        recent: The last polls that have a delay, the newest first; only of a device with a
            fresh ping and a usual figure.
    """

    figures: Mapping[FigureKey, UsualFigure]
    recent: Mapping[FigureKey, Sequence[Ping]]


def delay_position(seen: Seen, device: DeviceId, known: Compared, moves: Moves
                   ) -> DelayPosition | None:  # fmt: skip
    """Return one collector's view of a device.

    Args:
        seen: The collector and its judgement.
        device: The device.
        known: The usual figures and the last polls.
        moves: Which moves count.

    Returns:
        DelayPosition | None: ``None`` when no collector is registered.

    Raises:
        None
    """
    if seen.collector is None:
        return None
    j, key = seen.judgement, (seen.collector.id, device)
    now, quiet = fresh_ping(j), j.status.row in QUIET_ROWS
    figure, last = known.figures.get(key), known.recent.get(key, ()) if now else ()
    loss = now.loss_pct if now else None
    usual, usual_jitter = (figure.delay_us, figure.jitter_us) if figure else (None, None)
    delay = judged([p.delay_us for p in last], usual)
    jitter = judged([p.jitter_us for p in last if p.jitter_us is not None], usual_jitter)
    move = None if quiet else move_of(delay, usual, moves.least_us)
    shaky = not quiet and is_shaky(jitter, usual_jitter)
    lost = not quiet and (bool(loss) or j.status.row == DOWN_ROW)
    return DelayPosition(
        seen.collector.id,
        seen.collector.position,
        status_view(j.status),
        _reason(j, None if quiet else loss, move, shaky),
        lost or shaky or move is not None,
        j.state.icmp.timestamp if j.state is not None and j.state.icmp is not None else None,
        ms(now.median_rtt_us if now else None),
        loss,
        ms(now.jitter_us if now else None),
        ms(delay),
        ms(jitter),
        None,
        None,
        ms(usual),
        ms(usual_jitter),
        None if usual is not None else NOT_YET if figure else NOT_WORKED_OUT,
        figure.computed_at if figure else None,
        FarView(move.direction, move.large, move.by_us / 1000, move.times) if move else None,
        shaky,
        None,
    )


def ms(value_us: float | None) -> float | None:
    """Convert microseconds to milliseconds; a missing value stays missing.

    Args:
        value_us: Microseconds.

    Returns:
        float | None: Milliseconds.

    Raises:
        None
    """
    return None if value_us is None else value_us / 1000


def delay_row(
    row: DeviceRow, device: Device, seen: Sequence[Seen], known: Compared, moves: Moves,
    only: CollectorId | None,
) -> DelayRow:  # fmt: skip
    """Assemble one device's row.

    Args:
        row: Its row in the device list.
        device: The device.
        seen: Every position's judgement, in position order.
        known: The usual figures and the last polls.
        moves: Which moves count.
        only: Only this collector's view, if given.

    Returns:
        DelayRow: The row; low, high and path are added to a page of rows later.

    Raises:
        None
    """
    found = (
        delay_position(s, device.id, known, moves)
        for s in seen
        if s.collector is not None and only in (None, s.collector.id)
    )
    site, region = row.site.value, row.region.value
    return DelayRow(
        device.id,
        row.name,
        device.site_id,
        str(site) if site is not None else None,
        str(region) if region is not None else None,
        row.key_device,
        row.place,
        tuple(p for p in found if p is not None),
    )
