"""The peer's metadata pull inside the collector, every 60 s (MPOS-003, E.13, ADR-024).

On a peer the collector owns the metadata writes that replication makes,
as it owns discovery's on a primary. ``metadata_pull_loop`` pulls at start
and then every ``PULL_INTERVAL_S``, in a worker thread, never on the event
loop. The token file and the egress settings are read at each attempt, so
installing or rotating the token needs no restart. On a primary the loop
only waits for the stop.

Dependencies:
    vakr.replication: The puller.
    vakr.cli.node_support: The client, with the token file and the shared outbound HTTPS settings
        (proxy, private CAs).
    vakr.query: The master time zone, in which a resync's backup is named.

Safety:
    A failed pull is logged as node health and the loop goes on; the peer
    keeps polling with its last-known metadata (MPOS-002).

Example:
    >>> PULL_INTERVAL_S
    60.0
"""

import asyncio
import contextlib
import logging
from functools import partial
from typing import Any

from vakr.app.collector.identity import retire_here
from vakr.app.collector.newest_build import after
from vakr.config.node import node_settings
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone
from vakr.replication import status
from vakr.replication.client import TIMEOUT_S, PartnerClient
from vakr.replication.metadata_pull import MetadataPuller, PullError, RetiredError
from vakr.replication.resync import Resync
from vakr.replication.token_file import TokenFileError

_LOG = logging.getLogger(__name__)
PULL_INTERVAL_S = 60.0


def partner_client(parts: Any, timeout_s: float = TIMEOUT_S) -> PartnerClient:
    """Build the client of the other node from the files as they are now (blocking).

    Both pulls, a check, and Discover now at the other node use it.

    Args:
        parts: The collector's parts, with its paths and its configuration.
        timeout_s: Socket timeout of each request; less where a person waits.

    Returns:
        PartnerClient: The client.

    Raises:
        TokenFileError, OSError, ValueError: If the token, the trust files or the URL are unusable.
    """
    from vakr.cli.node_support import partner_clients

    build = partner_clients(parts.paths, parts.config, timeout_s, parts.collector.id)
    return build(node_settings(parts.config).partner_url)


def _pull(service: Any) -> str:
    """Build the puller from current files and pull once (blocking).

    Args:
        service: The running collector service.

    Returns:
        str: ``applied`` or ``unchanged``.

    Raises:
        PullError: When the pull failed (recorded).
    """
    parts = service.parts
    record = parts.paths.state_dir / status.FILE
    try:
        client = partner_client(parts)
    except (TokenFileError, OSError, ValueError) as exc:
        # An unwritable record (a full disk) must not hide why the pull failed.
        with contextlib.suppress(OSError):
            status.record(record, "failed", service.clock.now_utc(), error=str(exc))
        raise PullError(str(exc)) from None
    puller = MetadataPuller(client, parts.uow_factory, record, service.clock, _resync(service))
    try:
        return puller.pull_once()
    except RetiredError:  # the copy that would say so does not come any more
        retire_here(parts.uow_factory, parts.collector.id, service.clock.now_utc())
        raise


def _resync(service: Any) -> Resync | None:
    """Return the resync a demotion left behind, or ``None`` (ADR-024, E.39).

    Args:
        service: The running collector service.

    Returns:
        Resync | None: Backs up ``metadata.db`` into ``backups/`` before replacing.

    Raises:
        None
    """
    from vakr.adapters.sqlite.metadata import METADATA_FILE, metadata_migrations

    state = service.parts.paths.state_dir
    if not Resync.pending(state):
        return None
    manager = metadata_migrations(state / METADATA_FILE)
    zone = display_zone(zone_from_config(service.parts.config))  # for the backup's file name
    return Resync(state, service.parts.uow_factory, lambda: manager.backup(state / "backups", zone),
                  service.clock.now_utc)  # fmt: skip


async def replication_loops(service: Any) -> None:
    """Run the metadata pull (a peer) and the observation pull (both roles) side by side.

    The observation pull writes to the telemetry, so it waits for the build at the start (E.69).

    Args:
        service: The running collector service.

    Returns:
        None

    Raises:
        None
    """
    from vakr.app.collector.observation_loop import observation_pull_loop

    pull = after(service.newest, service.loops_stop, partial(observation_pull_loop, service))
    await asyncio.gather(metadata_pull_loop(service), pull)


async def metadata_pull_loop(service: Any) -> None:
    """Pull the primary's metadata until the collector stops; idle on a primary.

    Args:
        service: The running collector service (``parts``, ``clock``, ``loops_stop``).

    Returns:
        None

    Raises:
        None
    """
    stop: asyncio.Event = service.loops_stop
    if not node_settings(service.parts.config).is_peer:
        await stop.wait()
        return
    while not stop.is_set():
        try:
            await asyncio.to_thread(_pull, service)
        except (PullError, OSError) as exc:  # a state-file write must not end the task
            _LOG.warning("metadata pull from the primary failed; keeping last-known metadata: %s",
                         exc, extra={"event_id": "replication.metadata_failed"})  # fmt: skip
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), PULL_INTERVAL_S)
