"""What every section of one answer of a custom page reads, each thing once (ADR-041, E.61 #13).

One ``PageBasis`` serves one answer. It judges every device once, reads the inventory once,
and reads the ports of each device once, whatever the number of sections. It also says which
collectors give data now.

Dependencies:
    vakr.query.overview, page_devices, section_views: Services and views.

Safety:
    Read-only and bounded (E.29).

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> PageBasis(OverviewQueries(memory_uow_factory(), None), None, None).collectors
    ()
"""

from collections.abc import Sequence
from functools import cached_property

from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.inventory import Device
from vakr.query.catalog_index import CatalogIndex
from vakr.query.overview import OverviewQueries
from vakr.query.page_devices import Standing
from vakr.query.section_views import PageCollector
from vakr.query.views import DeviceRow

_WORKS = frozenset({"healthy", "degraded", "overloaded"})
"""The states in which a collector still polls (OBS-003); ``unavailable`` is the other one."""


class PageBasis:
    """The inventory, the judged devices and the collectors of one answer."""

    def __init__(
        self,
        overview: OverviewQueries,
        device: Device | None,
        collector_id: CollectorId | None,
        about: PageAbout = PageAbout.SET,
    ) -> None:
        """Bind the basis to one answer.

        Args:
            overview: The shared overview services.
            device: The device that a page for any device is open for.
            collector_id: The position whose current values the page shows.
            about: What the page is about.

        Returns:
            None

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        self.catalog = overview.catalog.for_one_answer()
        self.device = device
        self.about = about
        self.collector_id = collector_id
        self.index: CatalogIndex = overview.catalog.inventory()
        self._overview = overview
        self._finished: dict[DeviceId, DeviceRow] = {}

    @cached_property
    def standing(self) -> Standing:
        """Every device, judged once for the whole answer.

        Args:
            None

        Returns:
            Standing: The devices, the worst first.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        return self._overview.standing()

    def finished(self, rows: Sequence[DeviceRow]) -> tuple[DeviceRow, ...]:
        """Add to rows what is read for shown rows alone: hardware, and since when.

        Args:
            rows: Rows of ``standing`` that a section shows.

        Returns:
            tuple[DeviceRow, ...]: The rows, in the same order; each device is read once.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        new = [r for r in rows if r.device_id not in self._finished]
        if new:
            self._finished |= {r.device_id: r for r in self.standing.finish(new)}
        return tuple(self._finished[r.device_id] for r in rows)

    @cached_property
    def collectors(self) -> tuple[PageCollector, ...]:
        """The collectors in position order, and which of them give data (E.61 #15).

        Args:
            None

        Returns:
            tuple[PageCollector, ...]: One for each collector.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        out = []
        for c in self.standing.health.collectors:
            works = c.state.value in _WORKS
            why = None if works else (c.state.reason or f"collector {c.state.text}")
            out.append(PageCollector(c.collector_id, c.position, works, why))
        return tuple(out)
