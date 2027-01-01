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

from collections.abc import Generator, Sequence
from contextlib import contextmanager
from datetime import tzinfo
from functools import partial

from vakr.app.collector.identity import identity_path, load_identity
from vakr.auth.replication_tokens import ReplicationTokenService
from vakr.cli.inventory_support import StorageUnavailableError
from vakr.cli.status_stores import NoDataYetError, StatusStores, open_status
from vakr.cli.times import zone_of
from vakr.config.loader import load_effective_config
from vakr.config.node import node_settings
from vakr.domain.catalog import Collector
from vakr.domain.collector_finder import find_collector
from vakr.domain.collector_retirement import name_before
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId
from vakr.domain.regions import fold_case
from vakr.inventory.collector_list import CollectorRow, CollectorStanding
from vakr.inventory.edits.collector_add import CollectorAdder
from vakr.inventory.edits.collectors import CollectorEditor
from vakr.inventory.settings import devices_in_file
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
def _opened(*, change: bool) -> Generator[tuple[StatusStores, tuple[CollectorId, ...]]]:
    """Open both databases, and read this node's own collector.

    Args:
        change: The command changes something. It then needs a right configuration, as every other
            change does: with a wrong one nobody can tell whether this node is a peer.

    Returns:
        Generator: The stores, which close after the block, and the collector's ID.

    Raises:
        ConfigError: If a change finds a mistake in the configuration.
        StorageUnavailableError: If the metadata database, or the identity file, can't be read.
    """
    paths = InstallPaths.from_environment()
    own = own_collectors(paths)
    try:
        config = load_effective_config(paths.config_dir) if change else None
        stores = open_status(paths, "vakr collector", config)
    except (NoDataYetError, MigrationError, StorageError) as exc:
        raise StorageUnavailableError(str(exc)) from None
    try:
        yield stores, own
    finally:
        stores.close()


@contextmanager
def collector_editor(*, change: bool = True) -> Generator[CollectorEditor]:
    """Build the editor of the collectors over this node's databases.

    Args:
        change: As ``_opened``; the list alone changes nothing.

    Returns:
        Generator[CollectorEditor]: The editor; the stores close after the block.

    Raises:
        ConfigError, StorageUnavailableError: As ``_opened``.
    """
    with _opened(change=change) as (stores, own):
        reported, config = partial(last_reports, stores.telemetry), stores.config
        folder = InstallPaths.from_environment().config_dir
        yield CollectorEditor(stores.metadata, SystemClock(), reported, lambda: own,
                              zone_of(config), node_settings(config).peer_url,
                              partial(devices_in_file, config, folder))  # fmt: skip


@contextmanager
def collector_adder() -> Generator[CollectorAdder]:
    """Build what adds a collector, over this node's databases.

    Args:
        None

    Returns:
        Generator[CollectorAdder]: The adder; the stores close after the block.

    Raises:
        ConfigError, StorageUnavailableError: As ``_opened``.
    """
    with _opened(change=True) as (stores, own):
        clock = SystemClock()
        tokens = ReplicationTokenService(stores.metadata, clock, zone_of(stores.config))
        yield CollectorAdder(stores.metadata, clock, partial(last_reports, stores.telemetry),
                             lambda: own, tokens)  # fmt: skip


def named(text: str, collectors: Sequence[Collector], *, retired: bool) -> Collector:
    """Find the collector that a person means, those of one kind first.

    One of the other kind is found too. The editor then says why it can't be changed so.

    Args:
        text: Its name, its position or its ID. A retired one may have the name that it had.
        collectors: Every collector.
        retired: Look among the retired ones first.

    Returns:
        Collector: The record.

    Raises:
        ValidationError: If none fits, or several do; the message lists them.
    """
    first, plain = [c for c in collectors if (c.retired_at is not None) == retired], fold_case(text)
    fits = any(plain in map(fold_case, (c.name, c.position, name_before(c), str(c.id)))
               for c in first)  # fmt: skip
    found = first if fits else collectors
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
        return f"silent since {when}" if row.since else "silent; its last report is not kept"
    if row.standing is CollectorStanding.LATE:
        return f"added {when}, has not reported yet"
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
