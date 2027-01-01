"""Open the installed databases for ``vakr acceptance``: the reports' composition root (E.35).

This is the only place the acceptance reports touch an adapter. It opens
``metadata.db`` and ``telemetry.db`` in ``/var/lib/vakr`` without creating
either (as ``vakr status --local`` does), reads each collector's
telemetry-loss incidents, and what still waits for the store (E.95), from its spool
directory, and names this node's
collector, so a peer's silence at the end of the window can be told apart
as replication lag. Run as root, it first becomes the ``vakr`` service
user. The SQLite stores have no read-only mode yet; the reports issue only
reads, in deferred transactions that never block the collector.

Dependencies:
    vakr.adapters.sqlite: The stores.
    vakr.config, vakr.ingest: Configuration and the incident log.
    vakr.query.acceptance: The report service.

Safety:
    Reads ``/etc/vakr`` configuration but never ``/etc/vakr/secrets``.
    Error messages name files, never their contents.

Example:
    >>> loss_ranges([]) == ()
    True
"""

import socket
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetryStore,
    sqlite_telemetry_factory,
)
from vakr.cli.status_stores import NoDataYetError, load_config
from vakr.domain.errors import StorageError, ValidationError
from vakr.domain.ids import CollectorId
from vakr.ingest.incidents import LossIncident, read_incidents
from vakr.ingest.inspect import waiting_us
from vakr.ingest.settings import SpoolSettings
from vakr.paths import InstallPaths
from vakr.query.acceptance import AcceptanceQueries
from vakr.query.acceptance_evidence import LossRange, SpoolEvidence
from vakr.query.settings import settings_from_config
from vakr.service.user import drop_to_service_user


@dataclass(frozen=True, slots=True)
class AcceptanceStores:
    """The report service and how to release its stores.

    Attributes:
        queries: The service.
        close: Closes both stores.
    """

    queries: AcceptanceQueries
    close: Callable[[], None]


def loss_ranges(incidents: Sequence[LossIncident]) -> tuple[LossRange, ...]:
    """Reduce telemetry-loss incidents to what the gap report needs.

    Args:
        incidents: Incidents from one collector's log.

    Returns:
        tuple[LossRange, ...]: Kind, range, classes, and detail of each.

    Raises:
        None
    """
    return tuple(LossRange(i.kind.value, i.start_us, i.end_us, i.classes, i.detail)
                 for i in incidents)  # fmt: skip


def _spool_reader(spool_root: Path | None) -> Callable[[CollectorId], SpoolEvidence]:
    """Return a reader of what one collector's folder ``<spool root>/<UUID>`` says.

    Args:
        spool_root: The spool root, or ``None`` when the configuration names none usable.

    Returns:
        Callable: Collector UUID to its incidents and what waits; no incidents when the log is
        unreadable, and nothing waits where this node has no such folder.

    Raises:
        None
    """

    def read(collector: CollectorId) -> SpoolEvidence:
        """Read one collector's folder.

        Args:
            collector: The collector.

        Returns:
            SpoolEvidence: What it says.

        Raises:
            StorageError: If the folder is there and cannot be read.
        """
        if spool_root is None:
            return SpoolEvidence()
        folder = spool_root / str(collector)
        try:
            waiting = waiting_us(folder)
        except OSError as exc:
            why = f"cannot read the spool {folder}: {type(exc).__name__}"
            raise StorageError(why, retryable=False) from exc
        return SpoolEvidence(loss_ranges(read_incidents(folder)), waiting)

    return read


def open_acceptance(paths: InstallPaths, command: str) -> AcceptanceStores:
    """Become the service user, open both databases, and build the report service.

    Args:
        paths: Installation layout (``VAKR_ROOT`` relocates it in tests).
        command: Command name for warnings.

    Returns:
        AcceptanceStores: The service and its closer.

    Raises:
        NoDataYetError: If either database does not exist.
        MigrationError: If a schema is not current.
        StorageError: If a database cannot be read, or the user switch fails.
    """
    if (problem := drop_to_service_user()) is not None:
        raise StorageError(problem, retryable=False)
    config = load_config(paths, command)
    settings = settings_from_config(config, socket.gethostname())
    meta_path, tele_path = paths.state_dir / METADATA_FILE, paths.state_dir / TELEMETRY_FILE
    for path in (meta_path, tele_path):
        if not path.exists():
            raise NoDataYetError(f"no data yet: {path} does not exist")
    try:
        spool_root: Path | None = SpoolSettings.from_config(config, paths).root
    except ValidationError:
        spool_root = None
    meta = SqliteMetadataStore(meta_path)
    try:
        tele = SqliteTelemetryStore(tele_path)
    except BaseException:
        meta.close()
        raise

    def close() -> None:
        """Close both stores.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        tele.close()
        meta.close()

    queries = AcceptanceQueries(
        sqlite_uow_factory(meta), sqlite_telemetry_factory(tele),
        spool=_spool_reader(spool_root), local_collector=settings.local_collector or None,
        strategy=settings.strategy,
    )  # fmt: skip
    return AcceptanceStores(queries, close)
