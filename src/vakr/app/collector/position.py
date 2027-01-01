"""This node's own collector takes the position that the configuration has now (MPOS-013, E.90).

A node that ran alone has a collector with the name of the host as its position. When it gets a
second one, a person gives it a position, such as ``east``. Its record takes that at the next start
of the collector, and the peer copies the record.

Two things can name a collector by its position. A section of a custom page that names the old one
gets the new one in the same change. ``inventory.toml`` is a person's: an entry that names the old
one finds no collector then, keeps the stored choice, and the next apply says so. Graphs, tokens and
choices go by the collector's ID or its name.

Dependencies:
    vakr.app.collector.identity: The collector of this node.
    vakr.inventory.reads: The collectors in use.
    vakr.ports.metadata: The records.

Safety:
    Blocking: call from a worker thread. One unit of work. For a primary alone: the metadata of a
    peer is a copy. A position that another collector has, and the word that custom pages use for
    every collector, are refused with a log line, and polling goes on.

Example:
    >>> follow_position.__name__
    'follow_position'
"""

import logging
from dataclasses import replace
from pathlib import Path

from vakr.app.collector.identity import resolve_identity
from vakr.config.node import NodeSettings
from vakr.domain.catalog import Collector
from vakr.domain.dashboard_sections import BOTH, Section
from vakr.domain.dashboards import MAX_DASHBOARDS, Dashboard
from vakr.domain.regions import fold_case
from vakr.inventory.reads import expected_collectors
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

_LOG = logging.getLogger(__name__)


def own_record(
    uow_factory: MetadataUnitOfWorkFactory, node: NodeSettings, state_dir: Path, name: str
) -> Collector:
    """Find or create this node's own collector, at the position that is configured now.

    Args:
        uow_factory: Units of work on the metadata database.
        node: The node's settings.
        state_dir: Where the identity file lives.
        name: ``scheduler.collector_name``, resolved.

    Returns:
        Collector: The record.

    Raises:
        IdentityConflictError, ValueError, OSError, StorageError: As ``resolve_identity``.
    """
    own = resolve_identity(uow_factory, state_dir, name, node.position or name)
    # The record of a peer is a copy of the primary's.
    return own if node.is_peer else follow_position(uow_factory, own, node.position)


def follow_position(
    uow_factory: MetadataUnitOfWorkFactory, own: Collector, position: str
) -> Collector:
    """Give this node's own collector the position that is configured now.

    Args:
        uow_factory: Units of work on the metadata database.
        own: The collector as it is stored.
        position: ``node.position``; empty when it is not set.

    Returns:
        Collector: The record as it is stored now.

    Raises:
        StorageError: If the metadata database is unavailable.
        ValidationError: If the position is not acceptable.
    """
    if not position or position == own.position:
        return own
    with uow_factory() as uow:
        own = uow.collectors.get(own.id) or own  # a person may have changed it since it was read
        if position == own.position or own.retired_at is not None:
            return own
        taken = [f"the position of {c.name}" for c in expected_collectors(uow)
                 if c.id != own.id and fold_case(c.position) == fold_case(position)]  # fmt: skip
        if fold_case(position) == BOTH:
            taken = ["the word of custom pages for every collector"]
        if taken:
            _LOG.warning("node.position is %s, which is %s; this collector stays at %s", position,
                         taken[0], own.position,
                         extra={"event_id": "collector.position_taken"})  # fmt: skip
            return own
        stored = uow.collectors.update(replace(own, position=position), writer=own.managed_by)
        _rename_in_pages(uow, own.position, position)
        uow.commit()
    _LOG.info("the position of this node's collector is %s now; it was %s", position, own.position,
              extra={"event_id": "collector.position_changed"})  # fmt: skip
    return stored


def _rename_in_pages(uow: MetadataUnitOfWork, old: str, new: str) -> None:
    """Name the new position in each section of a custom page that names the old one.

    Args:
        uow: The open unit of work.
        old: The position until now.
        new: The position from now on.

    Returns:
        None

    Raises:
        StorageError: If a page can't be read or written.
    """
    for page in uow.dashboards.list_all(limit=MAX_DASHBOARDS):
        if not isinstance(page, Dashboard):
            continue
        widgets = tuple(replace(w, collector=new) if isinstance(w, Section)
                        and fold_case(w.collector or "") == fold_case(old) else w
                        for w in page.widgets)  # fmt: skip
        if widgets != page.widgets:
            uow.dashboards.update(replace(page, widgets=widgets))
