"""What a ranking reads beside the scan of its own collector (E.57 #15, E.87 #3).

The figures of the devices that another collector reads, and the packets dropped in the
window, beside the rows of a ranking by errors.

Dependencies:
    vakr.ports.telemetry: The figures and the counts of a few interfaces.
    vakr.query.read_by: Which collector read each of them.

Safety:
    Bounded by the rows of a ranking. Trouble with the store leaves the rows as they are, with
    a note: drops that could not be read are never 0.

Example:
    >>> with_drops(Kept(1), None, ReadBy(None), None, ())
    ((), ())
"""

from collections.abc import Callable, Mapping

from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.rankings import DropTotals, RankingScan
from vakr.query.catalog_index import CatalogIndex
from vakr.query.history_fetch import history_of
from vakr.query.kept import Kept
from vakr.query.ranking_rows import beside
from vakr.query.ranking_views import ErrorRow
from vakr.query.read_by import ReadBy


def with_others(
    telemetry: Callable[[], TelemetryBackend] | None, index: CatalogIndex, by: ReadBy,
    window: TimeWindow, scan: RankingScan,
) -> RankingScan:  # fmt: skip
    """Put the figures of the devices that another collector reads in place.

    Args:
        telemetry: Opens a telemetry view, or ``None``.
        index: The inventory.
        by: Who reads which device; some have another collector.
        window: The aligned window.
        scan: The scan of the ranking's own collector.

    Returns:
        RankingScan: One summary for each interface, from the collector that reads it.

    Raises:
        StorageError: If the store cannot be read.
    """
    away = by.groups([i for i in index.interfaces if i.device_id in by.others])
    gone = {i.id for _, mine in away for i in mine}
    items, cut = [s for s in scan.items if s.interface_id not in gone], scan.truncated
    for collector, mine in away:
        if collector is None or not mine or telemetry is None:
            continue
        found = history_of(telemetry()).window_summaries(
            collector.id, window, only={i.id for i in mine}
        )
        items += found.items
        cut = cut or found.truncated
    return RankingScan(tuple(items), cut)


def with_drops(
    kept: Kept[tuple, Mapping[InterfaceId, DropTotals]],
    telemetry: Callable[[], TelemetryBackend] | None, by: ReadBy, window: TimeWindow,
    rows: tuple[ErrorRow, ...],
) -> tuple[tuple[ErrorRow, ...], tuple[str, ...]]:  # fmt: skip
    """Put the packets dropped in the window beside the ranked errors.

    Args:
        kept: The counts of late.
        telemetry: Opens a telemetry view, or ``None``.
        by: Which collector read each device; each one is asked for its own rows.
        window: The aligned window.
        rows: The rows, in rank order; the order stays.

    Returns:
        tuple: The rows with their drops, and a note when drops could not be read.

    Raises:
        None
    """
    if not rows or telemetry is None:
        return rows, ()
    asked: dict[CollectorId, list[InterfaceId]] = {}
    for r in rows:
        collector = by.of(r.interface.device_id)
        if collector is not None:
            asked.setdefault(collector.id, []).append(r.interface.interface_id)
    found: dict[InterfaceId, DropTotals] = {}
    try:
        for collector_id, ids in asked.items():
            found |= kept.get(  # a read that fails is not kept
                (collector_id, window.start, window.end, tuple(ids)),
                lambda c=collector_id, mine=ids:
                    history_of(telemetry()).discard_totals(c, window, mine),
            )  # fmt: skip
    except StorageError as exc:
        return rows, (f"Dropped packets are unavailable: {exc}",)
    return tuple(beside(r, found.get(r.interface.interface_id, DropTotals())) for r in rows), ()
