"""``DelayQueries``: delay now against usual, for a set of devices (E.60, MPOS-008).

One request answers for every device that the filters of the device list
take, or for up to 100 devices by ID, and for each collector apart. The usual
figures are stored, so the answer needs one read of them for each collector.
The lowest and the highest of 24 hours, and the path of the last 5 hours, are
read for the devices of the page alone.

Dependencies:
    vakr.query.device_scope: Every device judged once.
    vakr.query.delay_rows, delay_order: The rows and their order.

Safety:
    Read-only, synchronous and bounded: at most the devices of one list (E.29), one
    page of rows, and the shadows that the setting allows. Trouble with telemetry is
    told as such, never as a device that is down (invariant 2).

Example:
    >>> DelayQueries.__name__
    'DelayQueries'
"""

import itertools
from collections.abc import Callable, Collection, Sequence
from typing import Protocol

from vakr.domain.display import Moves
from vakr.domain.enums import CollectorState
from vakr.domain.ids import CollectorId, DeviceId
from vakr.logic.natural import natural_key
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.delay_order import SORTS, for_sites, shadowed
from vakr.query.delay_reads import UsualReads
from vakr.query.delay_rows import DOWN_ROW, delay_row, fresh_ping
from vakr.query.delay_views import (
    DelayCollector,
    DelayCounts,
    DelayPosition,
    DelayRequest,
    DelayRow,
    DelayView,
)
from vakr.query.device_scope import DeviceScope, Judged, Selection
from vakr.query.listing import DeviceListRequest
from vakr.query.views import DeviceRow


class Select(Protocol):
    """Judges the devices that a scope and a request take (``OverviewQueries.select``)."""

    def __call__(self, scope: DeviceScope | None, request: DeviceListRequest, *,
                 only: Collection[DeviceId] | None = None) -> Selection:  # fmt: skip
        """Return the devices, judged once.

        Args:
            scope: The grouping filter, if any.
            request: Search and state filters.
            only: Judge just these devices.

        Returns:
            Selection: The devices and what was read.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        ...


def _any(rows: Sequence[DelayRow], test: Callable[[DelayPosition], bool]) -> int:
    """Count the devices of which one collector's view passes a test.

    Args:
        rows: The devices.
        test: The test.

    Returns:
        int: The devices.

    Raises:
        None
    """
    return sum(1 for r in rows if any(test(p) for p in r.positions))


def _lossy(p: DelayPosition) -> bool:
    """Tell whether a device answered and lost a probe.

    Args:
        p: One collector's view.

    Returns:
        bool: True for a loss that stands out; a device without any answer is counted apart.

    Raises:
        None
    """
    return p.stands_out and bool(p.loss_percent) and p.status.row != DOWN_ROW


def counts(rows: Sequence[DelayRow]) -> DelayCounts:
    """Count what the devices show.

    Args:
        rows: Every device that the filters took.

    Returns:
        DelayCounts: The counts.

    Raises:
        None
    """
    return DelayCounts(
        devices=len(rows),
        stands_out=_any(rows, lambda p: p.stands_out),
        no_answer=_any(rows, lambda p: p.status.row == DOWN_ROW),
        loss=_any(rows, _lossy),
        far=_any(rows, lambda p: p.far is not None),
        shaky=_any(rows, lambda p: p.shaky),
        no_reading=len(rows) - _any(rows, lambda p: p.loss_percent is not None),
        usual_unknown=len(rows) - _any(rows, lambda p: p.usual_delay_ms is not None),
    )


def giving(judged: Judged) -> tuple[DelayCollector, ...]:
    """Say which collectors give data now (E.60 #7).

    Args:
        judged: Every device, judged at every position.

    Returns:
        tuple[DelayCollector, ...]: Every collector, in natural position order.

    Raises:
        None
    """
    fresh: set[CollectorId] = set()
    state: dict[CollectorId, CollectorState] = {}
    for s in itertools.chain.from_iterable(judged.seen.values()):
        if s.collector is not None:
            state[s.collector.id] = s.judgement.collector
            if fresh_ping(s.judgement) is not None:
                fresh.add(s.collector.id)
    ordered = sorted(judged.inv.collectors, key=lambda c: natural_key(c.position))
    return tuple(
        DelayCollector(c.id, c.position, c.id in fresh,
                       None if c.id in fresh else _silent(state.get(c.id)))
        for c in ordered
    )  # fmt: skip


def _silent(state: CollectorState | None) -> str:
    """Say why a collector gives no data.

    Args:
        state: Its condition; ``None`` when there is no device to judge.

    Returns:
        str: Operator words.

    Raises:
        None
    """
    if state is None or state is CollectorState.HEALTHY:
        return "no fresh ping result"
    return f"collector {state.value}"


class DelayQueries:
    """Delay now against usual, over the ports."""

    def __init__(
        self, select: Select, metadata: MetadataUnitOfWorkFactory,
        telemetry: Callable[[], TelemetryBackend] | None,
    ) -> None:  # fmt: skip
        """Bind the service.

        Args:
            select: Judges the devices of a scope.
            metadata: Opens a metadata unit of work; only reads are made.
            telemetry: Opens a telemetry view; ``None`` when no store exists yet.

        Returns:
            None

        Raises:
            None
        """
        self._select, self._metadata, self._telemetry = select, metadata, telemetry

    def compare(
        self, judged: Judged, picked: Sequence[DeviceRow], collector: CollectorId | None = None
    ) -> list[DelayRow]:
        """Compare the latency of judged devices with their usual, by the one rule (E.60 #3).

        Args:
            judged: What was read of every device.
            picked: The devices to compare.
            collector: What this collector sees alone; ``None`` for all of them.

        Returns:
            list[DelayRow]: One for each device, in the same order, without the 24 hours and
            the path, which only shown rows get.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        with self._metadata() as uow:
            moves = uow.display.get().moves
        reads = UsualReads(self._telemetry, judged.view.generated_at)
        return self._rows(reads, judged, picked, collector, moves)

    def _rows(
        self, reads: UsualReads, judged: Judged, picked: Sequence[DeviceRow],
        collector: CollectorId | None, moves: Moves,
    ) -> list[DelayRow]:  # fmt: skip
        """Compare devices, with the reads of one answer.

        Args:
            reads: The answer's reads; they keep what the shown rows need later.
            judged: What was read of every device.
            picked: The devices to compare.
            collector: What this collector sees alone; ``None`` for all of them.
            moves: The admin's setting: which moves count.

        Returns:
            list[DelayRow]: One for each device, in the same order.

        Raises:
            None
        """
        devices = {d.id: d for d in judged.inv.devices}
        asked = [c.id for c in judged.inv.collectors if collector in (None, c.id)]
        known = reads.compared(asked, {r.device_id: judged.seen[r.device_id] for r in picked})
        return [
            delay_row(r, devices[r.device_id], judged.seen[r.device_id], known, moves, collector)
            for r in picked
        ]

    def view(self, scope: DeviceScope | None, request: DelayRequest) -> DelayView:
        """Return delay now against usual for a set of devices.

        Args:
            scope: The grouping filter, if any.
            request: The other filters, the order, and the page.

        Returns:
            DelayView: One page, with counts over every device that the filters took.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        listed = request.listed
        chosen = self._select(scope, listed, only=request.devices)
        judged = chosen.judged
        with self._metadata() as uow:
            setting = uow.display.get()
        reads = UsualReads(self._telemetry, judged.view.generated_at)
        rows = self._rows(reads, judged, chosen.rows, listed.collector, setting.moves)
        shown = [
            r for r in rows if not request.stands_out or any(p.stands_out for p in r.positions)
        ]
        shown = sorted(for_sites(shown, request.per_site), key=SORTS[request.sort])
        page = shown[listed.offset : listed.offset + listed.limit]
        gone = (request.devices or frozenset()) - {r.device_id for r in rows}
        return DelayView(
            reads.finished(page, shadowed(shown, setting.shadows.most)),
            len(shown),
            listed.offset,
            listed.limit,
            counts(rows),
            giving(judged),
            setting.moves,
            setting.shadows,
            tuple(sorted(gone, key=str)),
            judged.snap.available,
            judged.snap.detail,
            judged.inv.truncated,
            judged.view.generated_at,
        )
