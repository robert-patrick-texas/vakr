"""The collector's observation pull from the other position, every 30 s (MPOS-004, E.13, ADR-024).

The collector owns the telemetry writes (E.30 #12), so it pulls: at start
and then every ``PULL_INTERVAL_S``, in a worker thread, never on the event
loop. A peer pulls from ``node.primary_url``, a primary from
``node.peer_url``; a primary without one replicates nothing. The token
file and egress settings are read at each attempt, like the metadata pull.

Pacing (E.13): a pass stores at most ``PASS_BUDGET`` observations. While
the local spool holds more than ``BACKLOG_RECORDS`` unacknowledged
records, a pass stores at most half of what local ingestion stored since
the previous pass, so backfill never takes more than half the writer from
local ingestion and stops while local ingestion makes no progress.

A primary also takes the partner's discoveries, and the up and down of the
ports, for the devices that it does not read itself (``Handover``, MPOS-010).

On a primary, a partner collector is recorded in metadata the first time
its observations are pulled, so the views can name its position; a peer
receives the primary's collector with the metadata it pulls. A third one is refused, and nothing
of it is stored (MPOS-013): vakr has two positions.

Dependencies:
    vakr.replication: The puller.
    vakr.app.collector.replication_loop: The client of the other node.

Safety:
    A failed pull is node health, logged and recorded; polling and the
    device views are untouched (MPOS-006).

Example:
    >>> PULL_INTERVAL_S, PASS_BUDGET
    (30.0, 50000)
"""

import asyncio
import contextlib
import logging
from functools import partial
from typing import Any

from vakr.app.collector.handover import Handover
from vakr.app.collector.replication_loop import partner_client
from vakr.config.node import node_settings
from vakr.domain.catalog import Collector
from vakr.domain.enums import ManagedByKind
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.operations import OperationResult
from vakr.domain.ownership import ManagedBy
from vakr.domain.plurals import counted
from vakr.inventory.edits.collector_rules import CollectorRefusedError, require_room
from vakr.ports.metadata.unit_of_work import MetadataUnitOfWorkFactory
from vakr.replication import observation_status as rec
from vakr.replication.observation_pull import ObservationPuller, ObservationPullError
from vakr.replication.token_file import TokenFileError

_LOG = logging.getLogger(__name__)
PULL_INTERVAL_S = 30.0
PASS_BUDGET = 50_000
"""Observations one pass stores at most; a 30-minute partition at MVP scale is about 57,000."""
BACKLOG_RECORDS = 10_000
"""Unacknowledged local spool records above which backfill yields to local ingestion."""
PARTNER_OWNER = ManagedBy(ManagedByKind.API, "replication")


def register_partner(uow_factory: MetadataUnitOfWorkFactory, source: dict[str, Any],
                     own: CollectorId | None = None) -> None:  # fmt: skip
    """Record a partner collector in metadata, once (the primary only).

    Args:
        uow_factory: Metadata units of work.
        source: The collector as the partner described it.
        own: This node's own collector.

    Returns:
        None

    Raises:
        ValidationError: If its name is another collector's, if two are in use already, or if a
            label is unacceptable.
        StorageError: If the metadata database is unavailable.
    """
    with uow_factory() as uow:
        if uow.collectors.get(source["id"]) is not None:
            return
        name = source["name"] or f"partner-{str(source['id'])[:8]}"
        if uow.collectors.get_by_name(name) is not None:
            raise ValidationError(f"the partner's collector name {name!r} is taken here; if its "
                                  "node was built again, retire the old one: `vakr collector "
                                  f"retire {name}`")  # fmt: skip
        uow.collectors.add(Collector(source["id"], name, source["position"] or "peer",
                                     PARTNER_OWNER))  # fmt: skip
        try:
            require_room(uow, () if own is None else (own,), source["id"])
        except CollectorRefusedError as exc:
            raise ValidationError(
                f"the other node's collector {name} ({source['id']}) is new here: {exc}; or, if "
                "its node takes the place of one that is there, run `sudo vakr collector add` "
                "here with that one's name, and the `vakr setup` step that it prints on that node"
            ) from None
        uow.commit()


class _Pacer:
    """Turns local ingestion progress into the next pass's budget (E.13)."""

    def __init__(self) -> None:
        """Start with no progress seen.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._seen: int | None = None

    def budget(self, service: Any) -> int:
        """Return how many observations the next pass may store.

        Args:
            service: The running collector service.

        Returns:
            int: ``PASS_BUDGET``, or half of local progress while the spool is backlogged.

        Raises:
            None
        """
        status = service.ingester.status
        backlog = max(service.parts.spool.durable_seq - status.acked_seq, 0)
        progress = 0 if self._seen is None else max(status.inserted - self._seen, 0)
        self._seen = status.inserted
        return PASS_BUDGET if backlog <= BACKLOG_RECORDS else min(progress // 2, PASS_BUDGET)


def _handover(service: Any) -> Handover | None:
    """Return what takes the partner's walks and port status: on a primary alone.

    Args:
        service: The running collector service.

    Returns:
        Handover | None: ``None`` on a peer, which copies both with its metadata.

    Raises:
        None
    """
    parts = service.parts
    if node_settings(parts.config).is_peer:
        return None
    return Handover(parts.inventory, parts.uow_factory, parts.telemetry.changes,
                    parts.collector.id, service.clock,
                    lambda: service.replanner.unread)  # fmt: skip


async def take_walk(service: Any, device_id: DeviceId) -> OperationResult | None:
    """Take the partner's newest walk of one device now, and not at the next pull (MPOS-010).

    Discover now asks for it, once the partner has walked the device. It uses a ``Handover`` of its
    own, because the pull may be at work in another thread.

    Args:
        service: The running collector service.
        device_id: The device.

    Returns:
        OperationResult | None: The counts of what the walk changed here. ``None`` on a peer, and
        for a walk of another address than the device has now.

    Raises:
        Exception: As ``Handover.take`` and the partner's client: the caller says why.
    """

    def take() -> OperationResult | None:
        """Take the walk, and apply the newer status of its ports (blocking).

        Args:
            None

        Returns:
            OperationResult | None: As ``take_walk``.

        Raises:
            Exception: As ``take_walk``.
        """
        handover = _handover(service)
        if handover is None:
            return None
        result = handover.take(partner_client(service.parts), device_id)
        handover.flush()
        return result

    return await asyncio.to_thread(take)


def _pull(service: Any, pacer: _Pacer, handover: Handover | None) -> int:
    """Build the puller from current files and pull once (blocking).

    Args:
        service: The running collector service.
        pacer: The pacing state.
        handover: Takes walks and port status on a primary; ``None`` on a peer.

    Returns:
        int: Observations stored for the first time.

    Raises:
        ObservationPullError: When the pull failed (recorded).
    """
    parts = service.parts
    node, record = node_settings(parts.config), parts.paths.state_dir / rec.FILE
    writer = parts.telemetry.writer
    problem = None if hasattr(writer, "write_replicated") else "this telemetry backend cannot " \
        "store replicated observations"  # fmt: skip
    try:
        client = partner_client(parts)
    except (TokenFileError, OSError, ValueError) as exc:
        problem = problem or str(exc)
    if problem is not None:
        status = rec.read_status(record) or rec.blank()
        status.last_attempt_at = rec.stamp(service.clock.now_utc())
        raise ObservationPullError(rec.record_failure(record, status, problem))
    register = None if node.is_peer else partial(
        register_partner, parts.uow_factory, own=parts.collector.id)  # fmt: skip
    puller = ObservationPuller(client, writer, record, service.clock, parts.collector.id,
                               register, handover)  # fmt: skip
    try:
        return puller.pull_once(pacer.budget(service))
    finally:  # what a pull stored before it failed counts too
        if handover is not None:
            handover.flush()


async def observation_pull_loop(service: Any) -> None:
    """Pull the partner's observations until the collector stops; idle without a partner.

    Args:
        service: The running collector service (``parts``, ``clock``, ``loops_stop``).

    Returns:
        None

    Raises:
        None
    """
    stop: asyncio.Event = service.loops_stop
    if not node_settings(service.parts.config).partner_url:
        await stop.wait()
        return
    pacer, handover = _Pacer(), _handover(service)
    while not stop.is_set():
        try:
            # Before the first plan a primary can't tell which ports it does not read itself, and
            # the status of a port that the pull goes past would be lost (E.84 #6).
            planned = handover is None or service.replanner.replans > 0
            stored = await asyncio.to_thread(_pull, service, pacer, handover) if planned else 0
            if stored:
                _LOG.info("stored %s from the other position", counted(stored, "observation"),
                          extra={"event_id": "replication.observations"})  # fmt: skip
        except (ObservationPullError, OSError) as exc:
            # OSError too: a state file that cannot be written must not end replication.
            _LOG.warning("observation pull from the other position failed: %s", exc,
                         extra={"event_id": "replication.observations_failed"})  # fmt: skip
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), PULL_INTERVAL_S)
