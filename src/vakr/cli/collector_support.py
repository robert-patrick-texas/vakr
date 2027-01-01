"""What the ``vakr collector`` commands about records share, and this node's own collector.

Dependencies:
    vakr.cli.status_stores: Both databases.
    vakr.inventory.edits.collectors, collector_add: The changes.

Safety:
    Prints names, positions, IDs and times only.

Example:
    >>> own_collectors(InstallPaths.from_environment())  # doctest: +SKIP
    (UUID('0190a5d2-7b31-7c11-8c5e-2f6f0c9d1a22'),)
"""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import tzinfo
from functools import partial

from vakr.app.collector.identity import identity_path, load_identity
from vakr.auth.replication_tokens import ReplicationTokenService
from vakr.cli.inventory_support import StorageUnavailableError
from vakr.cli.status_stores import NoDataYetError, StatusStores, open_status
from vakr.cli.times import zone_of
from vakr.config.node import node_settings
from vakr.domain.catalog import Collector
from vakr.domain.collector_finder import find_collector
from vakr.domain.collector_retirement import name_before
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId
from vakr.inventory.collector_list import CollectorRow, CollectorStanding
from vakr.inventory.edits.collector_add import CollectorAdder
from vakr.inventory.edits.collectors import CollectorEditor
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.ports.migrations import MigrationError
from vakr.query.health_perf import last_reports
from vakr.query.text import shown


def own_collectors(paths: InstallPaths) -> tuple[CollectorId, ...]:
    """Return this node's own collector, from its identity file.

    Args:
        paths: Where the state is.

    Returns:
        tuple[CollectorId, ...]: Empty before the collector first ran.

    Raises:
        StorageUnavailableError: If the file can't be read.
    """
    try:
        own = load_identity(identity_path(paths.state_dir))
    except (OSError, ValueError) as exc:
        raise StorageUnavailableError(f"this node's collector is unknown: {exc}") from None
    return () if own is None else (own,)


@contextmanager
def _opened() -> Generator[tuple[StatusStores, tuple[CollectorId, ...]]]:
    """Open both databases, and read this node's own collector.

    Args:
        None

    Returns:
        Generator: The stores, which close after the block, and the collector's ID.

    Raises:
        StorageUnavailableError: If the metadata database, or the identity file, can't be read.
    """
    paths = InstallPaths.from_environment()
    own = own_collectors(paths)
    try:
        stores = open_status(paths, "vakr collector")
    except (NoDataYetError, MigrationError, StorageError) as exc:
        raise StorageUnavailableError(str(exc)) from None
    try:
        yield stores, own
    finally:
        stores.close()


@contextmanager
def collector_editor() -> Generator[CollectorEditor]:
    """Build the editor of the collectors over this node's databases.

    Args:
        None

    Returns:
        Generator[CollectorEditor]: The editor; the stores close after the block.

    Raises:
        StorageUnavailableError: As ``_opened``.
    """
    with _opened() as (stores, own):
        reported, config = partial(last_reports, stores.telemetry), stores.config
        yield CollectorEditor(stores.metadata, SystemClock(), reported, lambda: own,
                              zone_of(config), node_settings(config).peer_url)  # fmt: skip


@contextmanager
def collector_adder() -> Generator[CollectorAdder]:
    """Build what adds a collector, over this node's databases.

    Args:
        None

    Returns:
        Generator[CollectorAdder]: The adder; the stores close after the block.

    Raises:
        StorageUnavailableError: As ``_opened``.
    """
    with _opened() as (stores, own):
        clock = SystemClock()
        tokens = ReplicationTokenService(stores.metadata, clock, zone_of(stores.config))
        yield CollectorAdder(stores.metadata, clock, partial(last_reports, stores.telemetry),
                             lambda: own, tokens)  # fmt: skip


def named(text: str, rows: tuple[CollectorRow, ...], *, retired: bool) -> Collector:
    """Find the collector that a person means, among those in use or among the retired ones.

    Args:
        text: Its name, its position or its ID. A retired one may have the name that it had.
        rows: Every collector.
        retired: Look among the retired ones.

    Returns:
        Collector: The record.

    Raises:
        ValidationError: If none fits, or several do; the message lists them.
    """
    found = [r.collector for r in rows if (r.collector.retired_at is not None) == retired]
    before = [c for c in found if name_before(c) == text]
    return before[0] if len(before) == 1 else find_collector(text, found)


def standing_text(row: CollectorRow, zone: tzinfo) -> str:
    """Say what a collector does now.

    Args:
        row: The collector.
        zone: The master time zone.

    Returns:
        str: Such as ``silent since 2027-01-01 09:12:00 EST``.

    Raises:
        None
    """
    when = shown(row.since, zone)
    if row.standing is CollectorStanding.RETIRED:
        return f"retired since {when}{', still runs: stop it' if row.reports else ''}"
    if row.standing is CollectorStanding.SILENT:
        return f"silent since {when}"
    return {
        CollectorStanding.UNKNOWN: "unknown: no telemetry",
        CollectorStanding.WAITS: "waits for its first report",
    }.get(row.standing, "polls")


def row_json(row: CollectorRow) -> dict[str, object]:
    """Return one collector as JSON, as the API answers it.

    Args:
        row: The collector.

    Returns:
        dict[str, object]: The collector.

    Raises:
        None
    """
    from vakr.api.schemas_collectors import CollectorRecord  # pydantic loads only for --json

    return CollectorRecord.of(row).model_dump(mode="json")
