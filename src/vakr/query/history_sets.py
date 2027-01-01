"""History of several subjects in one request: graphs, pings, and volume (DASH-001, E.60).

A page with a graph for each site would ask once for each of them. These reads
take up to 12 interfaces or 24 devices, and can put every series on one time grid
(``history_grid``), so that a page can draw pings above traffic and compare
them step by step. Each subject is read as its own graph is, so an answer here and
the page of one device say the same.

Dependencies:
    vakr.query.history_grid, history_requests: The grid and the bounds.
    vakr.query.history: The graph of one subject (``OneGraph``).

Safety:
    Read-only and synchronous. Bounded by the subjects, the points and the span of
    a request (E.52, E.60).

Example:
    >>> SetHistory.__name__
    'SetHistory'
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Protocol, cast

from vakr.domain.checks import require_int
from vakr.domain.errors import StorageError, ValidationError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.volumes import VolumeBackend, VolumeQuery
from vakr.query.history_context import read_subject, telemetry_trouble, window_view
from vakr.query.history_grid import grid_request
from vakr.query.history_limits import DEVICES_PER_REQUEST, GRAPHS_PER_REQUEST, VOLUME_MAX_SPAN
from vakr.query.history_requests import GraphKind, GraphRequest, batch_request
from vakr.query.history_views import GraphBatchView, GraphView
from vakr.query.latency_views import LatencyBatchView, LatencyView
from vakr.query.poll_intervals import IntervalReader, shared_intervals
from vakr.query.settings import QuerySettings
from vakr.query.volume_views import VolumeBatchView
from vakr.query.volumes import VOLUME_NOTE, volume_views


class OneGraph(Protocol):
    """The graphs of one subject (``HistoryQueries``)."""

    def interface_graph(
        self, interface_id: InterfaceId, kind: GraphKind = ...,
        request: GraphRequest | None = None, intervals: IntervalReader = ...,
    ) -> GraphView | None:  # fmt: skip
        """Return an interface's graph.

        Args:
            interface_id: The interface.
            kind: Which graph.
            request: Range, source, collector, and point cap.
            intervals: Reads the poll intervals; the graphs of one answer share it.

        Returns:
            GraphView | None: ``None`` when the interface does not exist.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        ...

    def device_latency(
        self, device_id: DeviceId, request: GraphRequest | None = None
    ) -> LatencyView | None:
        """Return a device's reachability graph.

        Args:
            device_id: The device.
            request: Range, source, collector, and point cap.

        Returns:
            LatencyView | None: ``None`` when the device does not exist.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        ...


class SetHistory:
    """History reads that name several subjects."""

    def __init__(
        self, one: OneGraph, metadata: MetadataUnitOfWorkFactory,
        telemetry: Callable[[], TelemetryBackend] | None, settings: QuerySettings, clock: Clock,
    ) -> None:  # fmt: skip
        """Bind the service.

        Args:
            one: Reads the graph of one subject.
            metadata: Opens a metadata unit of work; only reads are made.
            telemetry: Opens a telemetry view; ``None`` when no store exists yet.
            settings: Defaults and bounds.
            clock: Time source.

        Returns:
            None

        Raises:
            None
        """
        self._one, self._metadata, self._telemetry = one, metadata, telemetry
        self._settings, self._clock = settings, clock

    def _horizon(self) -> datetime | None:
        """Return where native results begin, for the step of a grid.

        Args:
            None

        Returns:
            datetime | None: ``None`` when nothing expired yet, or telemetry cannot be
            read: each graph then says so itself.

        Raises:
            None
        """
        try:
            return self._telemetry().retention.native_horizon() if self._telemetry else None
        except StorageError:
            return None

    def _volume_port(self) -> VolumeQuery:
        """Open the store's counts of volume.

        Args:
            None

        Returns:
            VolumeQuery: The port.

        Raises:
            StorageError: If there is no telemetry store yet.
        """
        if self._telemetry is None:
            raise StorageError("no telemetry database yet", retryable=False)
        return cast(VolumeBackend, self._telemetry()).volumes

    def graphs(
        self, ids: Sequence[InterfaceId], kind: GraphKind, request: GraphRequest, *,
        grid: bool = False,
    ) -> GraphBatchView:  # fmt: skip
        """Return the graphs of several interfaces, each as ``interface_graph`` does (DASH-001).

        Args:
            ids: The interfaces, 1 to ``GRAPHS_PER_REQUEST``; a repeated one is read once.
            kind: Which graph.
            request: Range, source, collector, and point cap of every graph; the cap
                is cut to a card's 120 points (``batch_request``), or a grid's 300.
            grid: Put every series on the shared time grid (E.60).

        Returns:
            GraphBatchView: The graphs in the order asked, and the interfaces that do not exist.

        Raises:
            ValidationError: If there are no IDs or too many, or the range is out of
                bounds or longer than 7 days.
            StorageError: If the metadata store cannot be read.
        """
        unique, now, shown = list(dict.fromkeys(ids)), self._clock.now_utc(), None
        if grid:
            require_int(len(unique), "interface", minimum=1, maximum=GRAPHS_PER_REQUEST)
            request, shown = grid_request(request, now, self._horizon())
        else:
            request = batch_request(request, len(unique), now)
        every = shared_intervals()  # the ports of one device have the same ones
        views = [(i, self._one.interface_graph(i, kind, request, every)) for i in unique]
        return GraphBatchView(tuple(v for _, v in views if v is not None),
                              tuple(i for i, v in views if v is None), shown)  # fmt: skip

    def reachability(self, ids: Sequence[DeviceId], request: GraphRequest) -> LatencyBatchView:
        """Return the reachability graphs of several devices on one time grid (E.60 #10).

        Args:
            ids: The devices, 1 to ``DEVICES_PER_REQUEST``; a repeated one is read once.
            request: Range, source, collector, and point cap (at most 300).

        Returns:
            LatencyBatchView: The graphs in the order asked, and the devices that do not exist.

        Raises:
            ValidationError: If there are no IDs or too many, or the range is out of
                bounds or longer than 7 days.
            StorageError: If the metadata store cannot be read.
        """
        unique = list(dict.fromkeys(ids))
        require_int(len(unique), "device", minimum=1, maximum=DEVICES_PER_REQUEST)
        fixed, grid = grid_request(request, self._clock.now_utc(), self._horizon())
        views = [(i, self._one.device_latency(i, fixed)) for i in unique]
        return LatencyBatchView(grid, tuple(v for _, v in views if v is not None),
                                tuple(i for i, v in views if v is None))  # fmt: skip

    def volumes(self, ids: Sequence[InterfaceId], request: GraphRequest) -> VolumeBatchView:
        """Return the octets of several interfaces over a window (E.60 #13).

        Args:
            ids: The interfaces, 1 to ``GRAPHS_PER_REQUEST``; a repeated one is read once.
            request: Range and collector; the local (else every) position by default.

        Returns:
            VolumeBatchView: One entry for each interface that exists, in the order asked.

        Raises:
            ValidationError: If there are no IDs or too many, or the range is out of
                bounds or longer than 90 days.
            StorageError: If the metadata store cannot be read.
        """
        unique, now = list(dict.fromkeys(ids)), self._clock.now_utc()
        require_int(len(unique), "interface", minimum=1, maximum=GRAPHS_PER_REQUEST)
        window, preset = request.range.resolve(now)
        if window.duration > VOLUME_MAX_SPAN:
            raise ValidationError("a volume covers at most 90 days", field="range")
        with self._metadata() as uow:
            read = [(i, read_subject(uow, interface_id=i, device_id=None)) for i in unique]
        found = {i: s for i, s in read if s is not None}
        base = VolumeBatchView(
            window_view(window, preset, self._settings, None),
            (),
            tuple(i for i, s in read if s is None),
            True,
            None,
            now,
            (VOLUME_NOTE,),
        )
        try:
            views = volume_views(self._volume_port(), found, window, request.collector_id,
                                 self._settings.local_collector)  # fmt: skip
        except StorageError as exc:
            return replace(base, available=False, reason=telemetry_trouble(exc))
        return replace(base, interfaces=views)
