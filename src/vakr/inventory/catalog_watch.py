"""A process's copy of the model catalog: indexed once, read again every 5 minutes (E.49 #4).

A poll plan's policy facts carry the model that vakr recognizes
(``observed_catalog_entry_hid``, E.49 #3), so a plan needs the catalog. The
collector reads it once and indexes it once (``ModelIndex``), and the plan of
every device uses that index: a re-plan of 4,000 devices reads the catalog once,
not once a device.

A new read of a device reaches its plan at once: discovery writes the read, then
builds the plan (E.46 #28). A new catalog reaches every plan within
``CATALOG_RECHECK_S``: the inventory service reads the catalog again at most that
often, and when it changed, the service's change counter moves once, so the
collector loads its plans again once, as after a reload of the policies. That is a
re-plan, with no SNMP request: the scheduler keeps each device's slot, and no
discovery starts. The peer copies the catalog, and its collector does the same.
The query service keeps one too, so the device list, its filter, the dashboards
and the metrics read the catalog at most once in that time (E.49 #1). When the
catalog can't be read, the last copy stays in use, and one warning is logged.

Dependencies:
    logging, threading, time: The warning, the lock and the clock.
    vakr.domain.model_catalog: The catalog and its index.
    vakr.ports.metadata: The unit of work that reads the copy.
    vakr.domain.errors: The storage error that keeps the last copy.

Safety:
    Thread-safe. Blocking: the collector calls it from a worker thread.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> with memory_uow_factory()() as uow:
    ...     watch = CatalogWatch()
    ...     first, again = watch.changed(uow), watch.changed(uow)
    >>> first is not None, again is None
    (True, True)
"""

import logging
import threading
import time
from collections.abc import Callable

from vakr.domain.errors import StorageError
from vakr.domain.model_catalog import ModelCatalog, ModelIndex
from vakr.ports.metadata import MetadataUnitOfWork

_LOG = logging.getLogger(__name__)

CATALOG_RECHECK_S = 300.0
"""Most seconds before a process sees a new catalog (E.49 #1, #4): the pull runs hourly."""


class CatalogWatch:
    """The last catalog that this process read, and when it read it."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        """Start with no catalog read.

        Args:
            monotonic: The clock that times the next read.

        Returns:
            None

        Raises:
            None
        """
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._catalog: ModelCatalog | None = None
        self._index: ModelIndex | None = None
        self._told: ModelIndex | None = None
        self._read_at, self._warned = 0.0, False

    def index(self, uow: MetadataUnitOfWork) -> ModelIndex | None:
        """Return the catalog, indexed; read it again when it is due.

        Args:
            uow: An open unit of work.

        Returns:
            ModelIndex | None: The last catalog read, indexed once; ``None`` only when
            no read has worked yet.

        Raises:
            None: A failed read keeps the last copy and logs one warning.
        """
        now = self._monotonic()
        with self._lock:
            if self._index is not None and now - self._read_at < CATALOG_RECHECK_S:
                return self._index
            self._read_at = now
        try:
            catalog = uow.model_catalog.load()
        except StorageError as exc:
            with self._lock:
                warn, self._warned = not self._warned, True
            if warn:  # once until a read works again: the collector asks every cycle
                _LOG.warning("cannot read the model catalog (%s); kept the last copy",
                             type(exc).__name__,
                             extra={"event_id": "inventory.catalog_unread"})  # fmt: skip
            return self._index
        with self._lock:
            self._warned = False
            if catalog != self._catalog:
                self._catalog, self._index = catalog, ModelIndex(catalog)
            return self._index

    def changed(self, uow: MetadataUnitOfWork) -> ModelIndex | None:
        """Return the catalog, indexed, when it changed since the last call.

        Args:
            uow: An open unit of work.

        Returns:
            ModelIndex | None: The new catalog, indexed; ``None`` when it is not due,
            the same as before, or can't be read.

        Raises:
            None
        """
        index = self.index(uow)
        with self._lock:
            if index is None or index is self._told:
                return None
            self._told = index
        return index
