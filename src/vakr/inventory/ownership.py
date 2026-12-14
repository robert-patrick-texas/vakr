"""Which stored record a file entry manages, and when that is a conflict (CONF-008, 11.2).

An entry with ``uuid`` manages the record with that UUID, so renaming a
device in the file keeps its identity and history (META-001); an entry
without one manages the record with its name. A file may only manage
records it created: an entry that lands on an API-managed record, or a
device address an API-managed device already polls, is an error that
names both sides, never a silent takeover (CONF-008). With an inventory source,
such as hirdir, a file may create no record at all (META-020).

Dependencies:
    vakr.inventory.snapshot: Stored records.
    vakr.inventory.upstream: The inventory source, if there is one.

Safety:
    Pure.

Example:
    >>> from vakr.inventory.model import DeviceEntry
    >>> from vakr.inventory.snapshot import EMPTY
    >>> match_device(DeviceEntry("devices[0]", "edge1", "192.0.2.1"), EMPTY)
    (None, None)
"""

from collections.abc import Callable, Mapping
from typing import Any, Protocol
from uuid import UUID

from vakr.domain.enums import AdminState
from vakr.domain.ownership import ManagedBy
from vakr.inventory.errors import Issue
from vakr.inventory.model import FILE_OWNER, DeviceEntry, InventoryFile
from vakr.inventory.placing_match import Spot
from vakr.inventory.snapshot import Snapshot, StoredDevice
from vakr.inventory.upstream import Upstream, added_there

CONF008 = "remove the entry from the file, which can't take this record over (CONF-008)"
"""What an operator does about a file entry for an API-managed record. Retiring the record
doesn't help, because a retired one keeps its name."""

CONF008_ADDRESS = "remove the entry from the file, or retire that device first (CONF-008)"
"""The same for an entry with another device's address, which a retired device gives up."""

NOT_WRITTEN = "if you wrote no such entry, put config_version = 3 at the top of the file"
"""A file without a version counts as an old one, whose region texts become entries (E.41)."""


class Owned(Protocol):
    """A stored record with an identity and an owner."""

    @property
    def id(self) -> UUID:
        """The record's UUID.

        Args:
            None

        Returns:
            UUID: The identity.

        Raises:
            None
        """
        ...

    @property
    def managed_by(self) -> ManagedBy:
        """The record's owner.

        Args:
            None

        Returns:
            ManagedBy: The owning source.

        Raises:
            None
        """
        ...


def locate_device[R: Owned](
    entry: DeviceEntry, find: Callable[[UUID | str], R | None]
) -> tuple[R | None, str | None]:
    """Find the stored record an entry names: by ``uuid`` when given, else by name.

    Args:
        entry: The file or import entry.
        find: Looks a record up by UUID or name.

    Returns:
        tuple[R | None, str | None]: The record (``None``: none yet) and a
        conflict when the name belongs to another record's UUID.

    Raises:
        None
    """
    by_name = find(entry.name)
    if entry.uuid is not None and by_name is not None and by_name.id != entry.uuid:
        return None, (f"device name {entry.name!r} belongs to device {by_name.id} "
                      f"({by_name.managed_by.words}), not to uuid {entry.uuid}")  # fmt: skip
    return (find(entry.uuid) if entry.uuid is not None else by_name), None


def match_device(entry: DeviceEntry, snapshot: Snapshot) -> tuple[StoredDevice | None, str | None]:
    """Find the stored device an entry manages, or explain the conflict (CONF-008).

    Args:
        entry: The device entry.
        snapshot: Stored records.

    Returns:
        tuple[StoredDevice | None, str | None]: The device (``None``: create it) and a
        conflict message (``None``: no conflict).

    Raises:
        None
    """
    target, conflict = locate_device(entry, snapshot.device_named)
    if conflict is not None:
        return None, conflict
    if target is not None and target.managed_by != FILE_OWNER:
        return None, f"device {target.id} is {target.managed_by.words}; {CONF008}"
    return target, None


def ownership_problems(inv: InventoryFile, snapshot: Snapshot, problems: list[Issue]) -> None:
    """Refuse entries that collide with API-managed records (CONF-008).

    Args:
        inv: The file.
        snapshot: Stored records.
        problems: Problems are appended here.

    Returns:
        None

    Raises:
        None
    """
    claimed: dict[UUID, str] = {}
    others = {d.device.poll_address.lower(): d for d in snapshot.devices
              if not d.file_managed and d.device.admin_state is not AdminState.RETIRED}  # fmt: skip
    for d in inv.devices:
        stored, conflict = match_device(d, snapshot)
        if conflict:
            problems.append(Issue(f"{d.at}.{'uuid' if d.uuid else 'name'}", conflict))
        elif stored is not None and stored.device.id in claimed:
            why = f"manages the same device as {claimed[stored.device.id]}"
            problems.append(Issue(f"{d.at}.uuid", why))
        elif stored is not None:
            claimed[stored.device.id] = d.at
        other = others.get(d.address.lower())
        same, _ = locate_device(d, snapshot.device_named)  # this device is reported above
        if other is not None and (same is None or other.id != same.id):
            problems.append(Issue(f"{d.at}.address", f"already polled as {other.managed_by.words} "
                                  f"device {other.device.name!r}; {CONF008_ADDRESS}"))  # fmt: skip


def addition_problems(inv: InventoryFile, snapshot: Snapshot, places: Mapping[str, Spot[Any]],
                      upstream: Upstream | None, problems: list[Issue]) -> None:  # fmt: skip
    """Refuse each entry that would add a record which only the source adds (E.43 #16).

    Args:
        inv: The file.
        snapshot: Stored records.
        places: Where the file's regions and sites are, by the location of the entry.
        upstream: The inventory source, if there is one.
        problems: Problems are appended here. An entry whose name has one already gets no second.

    Returns:
        None

    Raises:
        None
    """
    if upstream is None:
        return
    new = [(kind, e.at) for kind, entries in (("region", inv.regions), ("site", inv.sites))
           for e in entries if places[e.at].stored is None]  # fmt: skip
    new += [("device", d.at) for d in inv.devices if match_device(d, snapshot) == (None, None)]
    told = {p.path for p in problems}
    problems += [Issue(f"{at}.name", f"{why}. Until then, take the entry out of the file")
                 for kind, at in new if f"{at}.name" not in told
                 and (why := added_there(upstream, kind))]  # fmt: skip
