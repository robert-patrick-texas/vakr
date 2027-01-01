"""What every section of one answer of a custom page reads, each thing once (ADR-041, E.61 #13).

One ``PageBasis`` serves one answer. It judges every device once, reads the inventory once,
picks and sorts the ports of each choice once, and reads each port once, whatever the number of
sections.

Dependencies:
    vakr.query.overview, page_ports, standing: Services, and what is worked out once.

Safety:
    Read-only and bounded (E.29).

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> PageBasis(OverviewQueries(memory_uow_factory(), None), None, None).standing.collectors
    ()
"""

from collections.abc import Sequence
from functools import cached_property

from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.device_terms import DeviceTerm
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.inventory import Device
from vakr.query.catalog_index import CatalogIndex
from vakr.query.overview import OverviewQueries
from vakr.query.page_devices import Selector
from vakr.query.page_ports import PagePorts
from vakr.query.standing import Standing
from vakr.query.views import DeviceRow


class PageBasis:
    """The inventory, the judged devices and the collectors of one answer."""

    def __init__(
        self,
        overview: OverviewQueries,
        device: Device | None,
        collector_id: CollectorId | None,
        about: PageAbout = PageAbout.SET,
        *,
        asked: CollectorId | None = None,
    ) -> None:
        """Bind the basis to one answer.

        Args:
            overview: The shared overview services.
            device: The device that a page for any device is open for.
            collector_id: The collector of the page: its name stands on it.
            about: What the page is about.
            asked: The collector that a person asked for; ``None`` when nobody did. Each device
                then has the figures of the collector that reads it (E.87 #6).

        Returns:
            None

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        self.catalog = overview.catalog.for_one_answer()
        self.device = device
        self.about = about
        self.collector_id, self.asked = collector_id, asked
        self.index: CatalogIndex = self.catalog.inventory()
        self.ports = PagePorts(self.index)
        self._overview = overview
        self._finished: dict[DeviceId, DeviceRow] = {}
        self._selectors: dict[tuple[DeviceTerm, ...], Selector] = {}

    def selector(self, terms: tuple[DeviceTerm, ...]) -> Selector:
        """Return the devices that some terms cover; sections with the same terms share it.

        Args:
            terms: A section's terms.

        Returns:
            Selector: The devices.

        Raises:
            StorageError: If the kinds are needed and cannot be read.
        """
        if terms not in self._selectors:
            self._selectors[terms] = Selector(self.index, terms, lambda: self.standing.kinds)
        return self._selectors[terms]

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
