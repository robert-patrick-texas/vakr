"""``DeviceBulkEditor``: move, set the state or a collector of, or retire many devices (E.37).

The device list's selection in the web UI, four API endpoints, ``vakr device
state`` and ``vakr device collector`` use it: standalone-mode features (2026-11-26).

- ``move`` gives 1 to 500 devices one site, or no site, in one unit of
  work. The site must exist and not be retired. Each device is checked
  with the rules its own edit would meet, and any problem refuses the
  whole change, named by its position (``devices[n].credential``).
- ``set_state`` gives 1 to 500 devices of any source vakr's own state:
  Active (``enabled``), Maintenance, Ping or Disabled, with the checks of a
  move (E.44, ADR-040). Only an admin takes up a retired device again.
- ``set_collector`` says how one collector polls 1 to 500 devices: On, Ping
  only or Off (MPOS-009, E.88). The other collector's choice stays. Only an
  admin changes a retired device.
- ``retire`` retires 1 to 500 devices: the soft delete (META-009).

None carries a version, for the reason E.37 gives bulk tags: a move or a
state changes one field and merges over the stored record, and retiring
twice is the same as once. In a move or a retirement, a device that a file
or hirdir manages refuses the whole change (409 ``managed_by_file``,
``devices[n]``). Each device that changes gets its own audit event.

Dependencies:
    vakr.inventory.edits: Fields, checks, ownership, records, the shared device writes.

Safety:
    Bounded: at most ``MAX_BULK_DEVICES`` devices. The API calls it in a worker thread.

Example:
    >>> MAX_BULK_DEVICES
    500
"""

from collections.abc import Sequence

from vakr.domain.collector_choice import CollectorMode
from vakr.domain.collector_finder import find_collector
from vakr.domain.enums import AdminState
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId
from vakr.inventory.collectors import COLLECTOR_LISTS, with_mode
from vakr.inventory.edits.bulk_devices import (
    MAX_BULK_DEVICES,
    BulkOutcome,
    Move,
    found_devices,
    planned,
    require_site,
)
from vakr.inventory.edits.device_writes import (
    Author,
    require_not_retired,
    store_change,
    store_retire,
)
from vakr.inventory.edits.devices import ChecksSource
from vakr.inventory.edits.records import stored_places
from vakr.inventory.placing import Placed
from vakr.inventory.upstream import Upstream
from vakr.inventory.writes import require_polled
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

__all__ = ["MAX_BULK_DEVICES", "BulkOutcome", "DeviceBulkEditor"]


class DeviceBulkEditor:
    """Moves and retirements of many devices in one unit of work."""

    def __init__(self, metadata: MetadataUnitOfWorkFactory, clock: Clock, checks: ChecksSource,
                 upstream: Upstream | None = None) -> None:  # fmt: skip
        """Bind the editor.

        Args:
            metadata: Opens metadata units of work.
            clock: Time source for ``updated_at`` and the audit events.
            checks: Returns credential names and target guardrails when called.
            upstream: The inventory source, if there is one (E.43).

        Returns:
            None

        Raises:
            None
        """
        self._metadata = metadata
        self._clock = clock
        self._checks = checks
        self._upstream = upstream

    def move(self, device_ids: Sequence[DeviceId], site: str | None, *, actor: str,
             request_id: str | None = None) -> BulkOutcome:  # fmt: skip
        """Give every named device one site, or none; all or nothing.

        Args:
            device_ids: 1 to ``MAX_BULK_DEVICES`` distinct devices, retired ones allowed.
            site: A reference to a site in use, or ``None`` for no site.
            actor: Who moves them.
            request_id: The API request, if any.

        Returns:
            BulkOutcome: Which devices moved and which were there already.

        Raises:
            ValidationError: Too few or too many devices, or a repeat (422).
            NotFoundError: A device does not exist (404).
            FileManagedError: ``inventory.toml`` manages some of them (409).
            InventoryError: The site, or any device's check, by field (422).
        """
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            found = found_devices(uow, device_ids, self._upstream, "site")
            places = stored_places(uow)
            sites = places.site_names
            require_site(sites, site)
            target = {"site": sites.same(site)}
            moves, same = planned(uow, found, lambda _: target, self._checks(), places, "move")
            for stored, entry, details in moves:
                store_change(uow, stored, entry, details, author, places=places, version=None)
            uow.commit()
        return BulkOutcome(tuple(m[0].device.id for m in moves), tuple(same))

    def set_state(self, device_ids: Sequence[DeviceId], state: AdminState, *, actor: str,
                  request_id: str | None = None, restore: bool = True) -> BulkOutcome:  # fmt: skip
        """Give every named device vakr's own state, whatever its source; all or nothing (E.44).

        Args:
            device_ids: 1 to ``MAX_BULK_DEVICES`` distinct devices.
            state: Any state but ``retired``: retiring is its own action.
            actor: Who sets it.
            request_id: The API request, if any.
            restore: Whether the caller may take up a retired device again: an admin.

        Returns:
            BulkOutcome: Which devices changed and which had the state already.

        Raises:
            ValidationError: ``retired``, too few or too many devices, or a repeat (422).
            NotFoundError: A device does not exist (404).
            InventoryError: Any device's check, or a retired one without ``restore`` (422).
        """
        if state is AdminState.RETIRED:
            raise ValidationError("retire devices with their own action", field="admin_state")
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            found = found_devices(uow, device_ids, self._upstream, "admin_state")
            if not restore:
                require_not_retired(found)
            places = stored_places(uow)
            target = {"admin_state": state.value}
            changes, same = planned(uow, found, lambda _: target, self._checks(), places, "state")
            _store(uow, changes, author, places)
            uow.commit()
        return BulkOutcome(tuple(c[0].device.id for c in changes), tuple(same))

    def set_collector(self, device_ids: Sequence[DeviceId], collector: str, mode: CollectorMode,
                      *, actor: str, request_id: str | None = None,
                      restore: bool = True) -> BulkOutcome:  # fmt: skip
        """Say how one collector polls every named device; all or nothing (MPOS-009, E.88).

        The choice for each other collector stays as it is. ``inventory.toml`` decides it for
        its own devices; for a device of hirdir vakr does.

        Args:
            device_ids: 1 to ``MAX_BULK_DEVICES`` distinct devices.
            collector: The collector's name, its position, or its UUID.
            mode: On, Ping only or Off.
            actor: Who sets it.
            request_id: The API request, if any.
            restore: Whether the caller may change a retired device: an admin.

        Returns:
            BulkOutcome: Which devices changed and which had it already.

        Raises:
            ValidationError: No such collector, too few or too many devices, or a repeat (422).
            NotFoundError: A device does not exist (404).
            FileManagedError: ``inventory.toml`` manages some of them (409).
            InventoryError: A device would be Off at every collector, fails a check, or is
                retired without ``restore`` (422).
        """
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            places = stored_places(uow)
            try:
                name = find_collector(collector, places.collectors).name
            except ValidationError as exc:
                raise ValidationError(str(exc), field="collector") from None
            found = found_devices(uow, device_ids, self._upstream, *COLLECTOR_LISTS)
            if not restore:
                require_not_retired(found)
            changes, same = planned(
                uow, found, lambda d: with_mode(d, name, mode, places.collectors),
                self._checks(), places, "collector")  # fmt: skip
            _store(uow, changes, author, places)
            uow.commit()
        return BulkOutcome(tuple(c[0].device.id for c in changes), tuple(same))

    def retire(self, device_ids: Sequence[DeviceId], *, actor: str, request_id: str | None = None
               ) -> BulkOutcome:  # fmt: skip
        """Retire every named device: the soft delete (META-009); all or nothing.

        Args:
            device_ids: 1 to ``MAX_BULK_DEVICES`` distinct devices.
            actor: Who retires them.
            request_id: The API request, if any.

        Returns:
            BulkOutcome: Which devices were retired and which were retired already.

        Raises:
            ValidationError: Too few or too many devices, or a repeat (422).
            NotFoundError: A device does not exist (404).
            FileManagedError: ``inventory.toml`` manages some of them (409).
        """
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            found = found_devices(uow, device_ids, self._upstream, "retired")
            changed = [d.id for d in found if d.admin_state is not AdminState.RETIRED]
            places = stored_places(uow)
            for device in found:
                if device.admin_state is not AdminState.RETIRED:
                    store_retire(uow, device, author, places=places, version=None)
            uow.commit()
        return BulkOutcome(tuple(changed), tuple(d.id for d in found if d.id not in changed))


def _store(uow: MetadataUnitOfWork, moves: Sequence[Move], author: Author, places: Placed) -> None:
    """Write the changes of many devices that may change who polls them.

    Args:
        uow: The open unit of work.
        moves: The checked changes.
        author: Who makes them, and when.
        places: The stored sites and collectors.

    Returns:
        None

    Raises:
        InventoryError: If nobody would poll one of the devices any more.
    """
    new = [store_change(uow, stored, entry, details, author, places=places, version=None)
           for stored, entry, details in moves]  # fmt: skip
    require_polled(uow, [(stored.device, record.stored.device)
                         for (stored, _, _), record in zip(moves, new, strict=True)])  # fmt: skip
