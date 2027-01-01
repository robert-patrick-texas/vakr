"""``DeviceEditor``: create, change, and retire devices by hand, audited (27.4, META-008, META-009).

- ``create`` stores a new API-managed device after the file's field rules
  and checks (``device_fields``, ``checks``); tags and groups it names are created
  API-managed when missing, and only referenced when they exist.
- ``update`` merges a change over the stored device. A change based on an
  older ``version`` is a conflict (DB-003); a change to a file-managed
  device is refused naming the file (``FileManagedError``); a change that
  changes nothing writes nothing.
- ``retire`` is the soft delete (META-009): the device stops being polled,
  and its history, interfaces, and identity history stay. Setting
  ``admin_state`` back to ``enabled`` restores it.

Each write is one unit of work with its audit event, and moves the change
counter, so collectors discover a new device and reload a changed one as
after ``vakr inventory apply`` (6.2, E.27).

Dependencies:
    vakr.inventory.edits: Fields, ownership, records, and the shared device writes.
    vakr.inventory.plan: The file's device diff.

Safety:
    Names a credential only (SEC-001). Synchronous: the API calls it in a
    worker thread.

Example:
    >>> editor = DeviceEditor(factory, SystemClock(), lambda: Checks())  # doctest: +SKIP
    >>> editor.create({"name": "edge9", "address": "192.0.2.9"}, actor="alice")  # doctest: +SKIP
"""

from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from vakr.domain.enums import AdminState
from vakr.domain.errors import NotFoundError
from vakr.domain.ids import DeviceId, new_id
from vakr.domain.inventory import Device
from vakr.domain.ownership import API_MANAGED
from vakr.inventory.collectors import read_names
from vakr.inventory.decided import changed_labels
from vakr.inventory.edits.device_fields import DEVICE_KEYS, device_table, parse_device
from vakr.inventory.edits.device_writes import (
    Author,
    checked,
    record_of,
    require_not_retired,
    require_open_site,
    require_polled,
    store_change,
    store_retire,
)
from vakr.inventory.edits.fields import changed_field, only_keys, over
from vakr.inventory.edits.ownership import require_api_owner
from vakr.inventory.edits.records import DeviceRecord, audit, stored_places
from vakr.inventory.model import DeviceEntry
from vakr.inventory.places import load_site_names
from vakr.inventory.plan import device_diff, device_pairs
from vakr.inventory.plan_model import diff
from vakr.inventory.reads import expected_collectors
from vakr.inventory.snapshot import stored_device
from vakr.inventory.upstream import Upstream, require_own_add
from vakr.inventory.validate import Checks
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

type ChecksSource = Callable[[], Checks]
"""Reads credential names and guardrails at the time of the edit."""


def _created(entry: DeviceEntry) -> tuple[str, ...]:
    """Describe a new device for its audit event: every field it sets but the comment.

    Args:
        entry: The checked fields.

    Returns:
        tuple[str, ...]: Change lines.

    Raises:
        None
    """
    pairs: list[tuple[str, object]] = [
        ("address", entry.address), ("site", entry.site), ("credential", entry.credential),
        ("tags", entry.tags), ("groups", entry.groups), ("admin_state", entry.admin_state.value),
        ("interval_s", entry.interval_s), ("discovery_interval_s", entry.discovery_interval_s),
        ("reachability", entry.reachability), ("address_family", entry.address_family),
        ("collectors_off", entry.collectors_off),
        ("collectors_ping_only", entry.collectors_ping_only), ("comment", entry.comment),
    ]  # fmt: skip
    return diff([(name, () if isinstance(v, tuple) else "" if v == "" else None, v)
                 for name, v in pairs])  # fmt: skip


class DeviceEditor:
    """Manual device writes and the record reads they need."""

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

    def get(self, device_id: DeviceId) -> DeviceRecord | None:
        """Return a device's editable record.

        Args:
            device_id: The device.

        Returns:
            DeviceRecord | None: The record, or ``None`` when there is no such device.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        with self._metadata() as uow:
            device = uow.devices.get(device_id)
            if device is None:
                return None
            collectors = expected_collectors(uow) if device.collector_choices else ()
            return DeviceRecord(stored_device(uow, device, load_site_names(uow), collectors))

    def create(self, fields: Mapping[str, Any], *, actor: str, request_id: str | None = None
               ) -> DeviceRecord:  # fmt: skip
        """Store a new API-managed device and its audit event.

        Args:
            fields: ``[[devices]]`` keys; ``name`` and ``address`` are required.
            actor: Who creates it.
            request_id: The API request, if any.

        Returns:
            DeviceRecord: The stored device (version 1) and the warnings.

        Raises:
            AddedElsewhereError: hirdir adds the devices (409 ``refused``).
            InventoryError: A field or check problem (422).
            StorageError: If the metadata store fails.
        """
        require_own_add(self._upstream, "device")
        entry = parse_device(only_keys(fields, DEVICE_KEYS))
        now = self._clock.now_utc()
        with self._metadata() as uow:
            places = stored_places(uow)
            sites = places.site_names
            entry = replace(entry, site=sites.same(entry.site))
            entry = read_names(entry, places.collectors, None).entry  # each one's start mode
            warnings = checked(uow, entry, None, self._checks(), places)
            base = Device(DeviceId(new_id(DeviceId)), entry.name, entry.address, API_MANAGED,
                          now, now, address_family=entry.address_family)  # fmt: skip
            device = uow.devices.add(record_of(uow, base, entry, now, places))
            require_open_site(uow, device)
            changes = ("created", *_created(entry))
            audit(uow, now, actor, "device.create", ("device", device.id),
                  f"{device.name}: {'; '.join(changes)}", request_id)  # fmt: skip
            record = DeviceRecord(stored_device(uow, device, sites, places.collectors), changes,
                                  tuple(warnings))  # fmt: skip
            uow.commit()
        return record

    def update(self, device_id: DeviceId, changes: Mapping[str, Any], *, version: int | None,
               actor: str, request_id: str | None = None, restore: bool = True
               ) -> DeviceRecord:  # fmt: skip
        """Change a device, if its owner leaves the fields open and it is at ``version`` (DB-003).

        vakr's own state is open on every device (ADR-040); a file decides every other field.

        Args:
            device_id: The device.
            changes: ``[[devices]]`` keys that change; ``None`` clears a field.
            version: The version the change is based on; ``None`` is the stored one (CLI).
            actor: Who changes it.
            request_id: The API request, if any.
            restore: Whether the caller may take up a retired device again: an admin.

        Returns:
            DeviceRecord: The device, one version later unless nothing changed.

        Raises:
            NotFoundError: No such device (404).
            FileManagedError: A file manages it (409 ``managed_by_file``).
            ConflictError: Someone changed it since ``version`` (409).
            InventoryError: A field or check problem, or a retired device without ``restore`` (422).
        """
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            device = uow.devices.get(device_id)
            if device is None:
                raise NotFoundError("device", device_id)
            if not restore:
                require_not_retired([device], many=False)
            places = stored_places(uow)
            sites = places.site_names
            stored = stored_device(uow, device, sites, places.collectors)
            entry = parse_device(over(device_table(stored), only_keys(changes, DEVICE_KEYS)))
            entry = replace(entry, site=sites.same(entry.site))
            details = device_diff(entry, stored)
            labels = changed_labels(device.managed_by, device_pairs(entry, stored))
            require_api_owner("device", device, [changed_field(f) for f in labels], self._upstream)
            if not details:
                return DeviceRecord(stored)
            warnings = checked(uow, entry, device.id, self._checks(), places,
                               site_decided=device.managed_by.is_source)  # fmt: skip
            record = store_change(uow, stored, entry, details, author, places=places,
                                  version=version, warnings=tuple(warnings))  # fmt: skip
            if record.stored.device.collector_choices != stored.device.collector_choices:
                require_polled(uow, [record.stored.device])
            uow.commit()
        return record

    def retire(self, device_id: DeviceId, *, version: int | None, actor: str,
               request_id: str | None = None) -> DeviceRecord:  # fmt: skip
        """Retire a device: the soft delete (META-009); history and identities stay.

        Args:
            device_id: The device.
            version: The version the delete is based on; ``None`` is the stored one.
            actor: Who retires it.
            request_id: The API request, if any.

        Returns:
            DeviceRecord: The retired device; unchanged when it was retired already.

        Raises:
            NotFoundError: No such device (404).
            FileManagedError: A file manages it (409); removing it from the file disables it.
            ConflictError: Someone changed it since ``version`` (409).
        """
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            device = uow.devices.get(device_id)
            if device is None:
                raise NotFoundError("device", device_id)
            places = stored_places(uow)
            if device.admin_state is AdminState.RETIRED:
                return DeviceRecord(
                    stored_device(uow, device, places.site_names, places.collectors))  # fmt: skip
            require_api_owner("device", device, ["retired"], self._upstream)  # its owner retires it
            record = store_retire(uow, device, author, places=places, version=version)
            uow.commit()
        return record
