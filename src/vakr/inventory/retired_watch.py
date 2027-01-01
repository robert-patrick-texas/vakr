"""The devices that a collector may poll: none once a person retired it (MPOS-012, E.89).

The peer hears of it with its copy of the metadata. The collector then plans for no device, so it
sends nothing, and says so once in its log. It doesn't register anew: its record is there, under
another name. ``restore`` brings its devices back with the choices that it had.

Dependencies:
    vakr.inventory.reads: The collectors and the devices.

Safety:
    Reads only. Used by one thread at a time, for each re-plan.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.domain.ids import new_id
    >>> with memory_uow_factory()() as uow:
    ...     PolledDevices(new_id(CollectorId)).read(uow)
    ()
"""

import logging
from dataclasses import replace

from vakr.domain.collector_choice import without
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device
from vakr.domain.source import POLLED
from vakr.inventory.reads import all_devices, retired_collectors
from vakr.ports.metadata import MetadataUnitOfWork

_LOG = logging.getLogger(__name__)


class PolledDevices:
    """Reads the devices that one collector may poll."""

    def __init__(self, own: CollectorId) -> None:
        """Bind to a collector.

        Args:
            own: The collector.

        Returns:
            None

        Raises:
            None
        """
        self._own, self._retired = own, False

    def read(self, uow: MetadataUnitOfWork) -> tuple[Device, ...]:
        """Return the devices that may be polled, ordered by ``(name, id)``.

        Args:
            uow: The open unit of work.

        Returns:
            tuple[Device, ...]: Enabled, maintenance and Ping devices, without what was chosen for
            a retired collector; none when the collector itself is retired.

        Raises:
            StorageError: If the store cannot be read.
        """
        gone = retired_collectors(uow)
        self._say(self._own in gone)
        if self._own in gone:
            return ()
        polled = [d for d in all_devices(uow, include_retired=False) if d.admin_state in POLLED]
        if not gone:
            return tuple(polled)
        return tuple(replace(d, collector_choices=without(d.collector_choices, gone))
                     for d in polled)  # fmt: skip

    def _say(self, retired: bool) -> None:
        """Log once that the collector is retired, and once that it is in use again.

        Args:
            retired: What its record says now.

        Returns:
            None

        Raises:
            None
        """
        if retired and not self._retired:
            _LOG.warning("this node's collector is retired, so it polls nothing; stop "
                         "vakr-collector here, or run `vakr collector restore` on the primary",
                         extra={"event_id": "collector.retired"})  # fmt: skip
        elif self._retired and not retired:
            _LOG.info("this node's collector is in use again",
                      extra={"event_id": "collector.restored"})  # fmt: skip
        self._retired = retired
