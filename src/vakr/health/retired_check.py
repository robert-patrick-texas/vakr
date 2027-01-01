"""Part of the ``collector`` health check: what the list of collectors knows (MPOS-012, MPOS-013).

- WARNING on the node whose own collector is retired and runs: it polls nothing.
- WARNING on the other node while a retired collector still sends health reports: a person must
  stop it. What it sends is stored (E.89).
- WARNING on the primary while a collector that was added more than a day ago never reported: no
  state and no report counts it, so nobody else would say so (E.90).

Dependencies:
    vakr.adapters.sqlite: Both databases.
    vakr.inventory.collector_list: How long a report says that a collector runs, and when one
        that never reported is late.
    vakr.query.health_perf: When a collector last reported.

Safety:
    Reads only. Without a retired collector and another one in use it reads the list of collectors
    and nothing else. A
    database that can't be read says nothing here: the checks of the databases name that.

Example:
    >>> retired_trouble.__name__
    'retired_trouble'
"""

from contextlib import closing
from datetime import datetime

from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetryStore,
    sqlite_telemetry_factory,
)
from vakr.app.collector.identity import identity_path, load_identity
from vakr.config.loader import load_effective_config
from vakr.config.node import node_settings
from vakr.domain.catalog import Collector
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId
from vakr.health.model import CheckResult, Status
from vakr.inventory.collector_list import is_late, still_reports
from vakr.inventory.reads import all_collectors
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.ports.migrations import MigrationError
from vakr.query.health_perf import last_reports
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone, shown


def retired_trouble(name: str, paths: InstallPaths, *, own_runs: bool = True) -> CheckResult | None:
    """Warn of a retired collector that still runs.

    Args:
        name: The check's name.
        paths: The install layout.
        own_runs: Whether this node's collector runs, as far as anybody knows (E.95).

    Returns:
        CheckResult | None: The warning; ``None`` when there is none to give.

    Raises:
        None
    """
    try:
        gone = [c for c in _collectors(paths) if c.retired_at is not None]
        own = load_identity(identity_path(paths.state_dir)) if gone else None
        mine = [c.name for c in gone if c.id == own]
        running = mine or _running(gone, paths)
        if mine and not own_runs:
            return None  # nobody wants it to run, and it does not
    except MigrationError, StorageError, OSError, ValueError:
        return None
    if mine:
        why = (f"this node's collector is retired ({mine[0]}), so it polls nothing; stop "
               "vakr-collector here, or run `vakr collector restore` on the primary")  # fmt: skip
        return CheckResult(name, Status.WARNING, why)
    if running:
        why = (f"{', '.join(running)} still reports; stop vakr-collector on its node, or run "
               "`vakr collector restore`")  # fmt: skip
        return CheckResult(name, Status.WARNING, why)
    return None


def own_is_retired(paths: InstallPaths) -> bool:
    """Say whether this node's own collector is retired, so that nobody wants it to run.

    Args:
        paths: The install layout.

    Returns:
        bool: ``False`` also when the database can't be read.

    Raises:
        None
    """
    try:
        own = load_identity(identity_path(paths.state_dir))
        return any(c.id == own and c.retired_at is not None for c in _collectors(paths))
    except MigrationError, StorageError, OSError, ValueError:
        return False


def late_trouble(name: str, paths: InstallPaths) -> CheckResult | None:
    """Warn on the primary of a collector that was added and never reported.

    Args:
        name: The check's name.
        paths: The install layout.

    Returns:
        CheckResult | None: The warning; ``None`` when there is none to give.

    Raises:
        None
    """
    now = SystemClock().now_utc()
    try:
        config = load_effective_config(paths.config_dir, strict=False)
        if node_settings(config).is_peer:
            return None
        own = load_identity(identity_path(paths.state_dir))
        new = [c for c in _collectors(paths)
               if c.retired_at is None and c.id != own and is_late(c, now)]  # fmt: skip
        last = _last(new, paths)
    except MigrationError, StorageError, OSError, ValueError:
        return None
    zone = display_zone(zone_from_config(config))
    late = [f"vakr has no report of {c.name}, which was added on {shown(c.made_at, zone)}"
            for c in new if c.id not in last]  # fmt: skip
    if not late:
        return None
    return CheckResult(name, Status.WARNING, f"{'; '.join(late)}: do the steps that "
                       "`sudo vakr collector add` printed, or retire it")  # fmt: skip


def _collectors(paths: InstallPaths) -> tuple[Collector, ...]:
    """Read every collector.

    Args:
        paths: The install layout.

    Returns:
        tuple[Collector, ...]: Them, the retired ones too; empty without a metadata database.

    Raises:
        MigrationError, StorageError: If the database can't be read.
    """
    path = paths.state_dir / METADATA_FILE
    if not path.exists():
        return ()
    with closing(SqliteMetadataStore(path)) as store, sqlite_uow_factory(store)() as uow:
        return all_collectors(uow)


def _running(gone: list[Collector], paths: InstallPaths) -> list[str]:
    """Name the retired collectors that still send health reports.

    Args:
        gone: The retired collectors.
        paths: The install layout.

    Returns:
        list[str]: Their names.

    Raises:
        MigrationError, StorageError: If the telemetry database can't be read.
    """
    last, now = _last(gone, paths), SystemClock().now_utc()
    return [c.name for c in gone if still_reports(last.get(c.id), now)]


def _last(collectors: list[Collector], paths: InstallPaths) -> dict[CollectorId, datetime | None]:
    """Read when collectors last reported.

    Args:
        collectors: The collectors.
        paths: The install layout.

    Returns:
        dict[CollectorId, datetime | None]: As ``last_reports``; empty without a database.

    Raises:
        MigrationError, StorageError: If the telemetry database can't be read.
    """
    path = paths.state_dir / TELEMETRY_FILE
    if not collectors or not path.exists():
        return {}
    with closing(SqliteTelemetryStore(path)) as store:
        return last_reports(sqlite_telemetry_factory(store), [c.id for c in collectors])
