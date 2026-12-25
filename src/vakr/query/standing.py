"""Every device judged once, for all the sections of a custom page (ADR-041, E.61 #13).

A page can hold 24 sections, and each may ask which devices are in trouble, which kind they
are, or how their latency stands against usual. ``Standing`` holds one judgement, made
from the one read of every device's newest results (E.60 #18), and works the rest out once,
when the first section asks.

Dependencies:
    vakr.query.delays, delay_views: Latency against usual, judged on three polls (E.60 #3).
    vakr.query.device_order, device_scope: The order, and what was read.

Safety:
    Bounded by the inventory (E.29). Trouble with telemetry is told as such.

Example:
    >>> Standing.__name__
    'Standing'
"""

from collections.abc import Callable, Mapping, Sequence
from functools import cached_property

from vakr.domain.ids import CollectorId, DeviceId
from vakr.query.delay_views import DelayCollector, DelayRow
from vakr.query.delays import DelayQueries, giving
from vakr.query.device_kinds import kind_of
from vakr.query.device_order import ordered
from vakr.query.device_scope import Judged
from vakr.query.listing import DeviceSort
from vakr.query.site_boards import board_of
from vakr.query.site_views import SiteSummary
from vakr.query.views import DeviceRow, HealthView


class Standing:
    """The devices of one answer, and what its sections ask of them, each thing once."""

    def __init__(
        self, judged: Judged, delays: DelayQueries, types: Callable[[], Mapping[DeviceId, str]],
        finish: Callable[[Sequence[DeviceRow]], tuple[DeviceRow, ...]],
    ) -> None:  # fmt: skip
        """Bind the judgement of one answer.

        Args:
            judged: Every device that is not retired, with what was read.
            delays: Compares latency with usual.
            types: Reads the type of each recognized model.
            finish: Adds to shown rows what is read for them alone: hardware, and since when.

        Returns:
            None

        Raises:
            None
        """
        self._judged, self._compare, self._types, self.finish = judged, delays, types, finish
        self._delays: dict[CollectorId | None, dict[DeviceId, DelayRow]] = {}
        self.health: HealthView = judged.view.health
        self.truncated: bool = judged.inv.truncated

    @cached_property
    def rows(self) -> tuple[DeviceRow, ...]:
        """The devices, the worst first, then by our order (7.7, E.60 #23).

        Args:
            None

        Returns:
            tuple[DeviceRow, ...]: Every device that is not retired.

        Raises:
            None
        """
        judged = self._judged
        return tuple(ordered(judged.rows, DeviceSort.STATUS, judged.inv.last_changes))

    @cached_property
    def collectors(self) -> tuple[DelayCollector, ...]:
        """The collectors in position order, and which of them give data (E.60 #7).

        Args:
            None

        Returns:
            tuple[DelayCollector, ...]: One for each collector.

        Raises:
            None
        """
        return giving(self._judged)

    @cached_property
    def kinds(self) -> Mapping[DeviceId, str]:
        """The type of each recognized model (E.47).

        Args:
            None

        Returns:
            Mapping[DeviceId, str]: By device; one without a recognized model is absent.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        return self._types()

    def board(self, rows: Sequence[DeviceRow]) -> tuple[SiteSummary, ...]:
        """Group some devices by their site, as ``/site-summaries`` has all of them (E.63 #31).

        Args:
            rows: Devices of ``rows``.

        Returns:
            tuple[SiteSummary, ...]: The sites that have one of them.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        inv, seen = self._judged.inv, self.kinds
        kinds = {d.id: kind_of(d, seen) for d in inv.devices}
        return board_of(inv, rows, kinds, self.finish)

    def delays(self, collector: CollectorId | None = None) -> Mapping[DeviceId, DelayRow]:
        """Return the latency of every device against its usual, as ``/latency`` has it.

        Args:
            collector: What this collector sees alone; ``None`` for all of them.

        Returns:
            Mapping[DeviceId, DelayRow]: By device.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        if collector not in self._delays:
            found = self._compare.compare(self._judged, self._judged.rows, collector)
            self._delays[collector] = {row.device_id: row for row in found}
        return self._delays[collector]
