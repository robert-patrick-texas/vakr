"""Set our order of a site's devices: numbers and key marks, audited (LIFE-007, E.60 #20 to #22).

``set_site_order`` gives 1 to ``MAX_ORDER_DEVICES`` devices of one site their
number and their key mark, in one unit of work, all or nothing. The caller also
names what it saw: where a stored number or mark is another one, somebody else
arranged the site in the meantime, and nothing changes. Any device can be
arranged, whoever manages its record, because the order is vakr's own and is not
part of that record. Each device that changes gets one ``device.order`` audit
event (SEC-018).

Dependencies:
    vakr.ports.metadata: The places, and the devices of the site.

Safety:
    Synchronous: the API calls it in a worker thread. One read of the site's devices and
    of the stored places, and at most ``MAX_ORDER_DEVICES`` writes.

Example:
    >>> place_words(10, True), place_words(None, False)
    ('10, key device', 'no number')
"""

from collections.abc import Mapping, Sequence

from vakr.domain.errors import DomainError, NotFoundError, ValidationError
from vakr.domain.ids import DeviceId, SiteId
from vakr.domain.inventory import Device
from vakr.domain.paging import MAX_PAGE_LIMIT, PageRequest
from vakr.domain.site_order import DevicePlace
from vakr.inventory.edits.device_bulk import BulkOutcome
from vakr.inventory.edits.records import audit
from vakr.ports.clock import Clock
from vakr.ports.metadata import DeviceFilter, MetadataUnitOfWork, MetadataUnitOfWorkFactory

MAX_ORDER_DEVICES = 600
"""Devices one change of a site's order names: their old and new numbers fit in a request's
64 KiB (E.60 #21)."""
MAX_PLACES = 10_000
"""Stored places one read takes: twice the devices of one list (E.29)."""

type Arranged = tuple[int | None, bool]
"""A number, or none, and the key mark."""


class SiteOrderChangedError(DomainError):
    """Someone changed the order after the caller read it (E.60 #21).

    Attributes:
        devices: Each device whose stored number or mark differs from the one seen.
    """

    def __init__(self, site: str, changed: Sequence[Device]) -> None:
        """Create the error.

        Args:
            site: The site's name.
            changed: The devices that differ, at least one.

        Returns:
            None

        Raises:
            None
        """
        more = f" and {len(changed) - 1} more" if len(changed) > 1 else ""
        super().__init__(f"someone else changed the order of {site} ({changed[0].name}{more}); "
                         "read it again, then change it")  # fmt: skip
        self.devices = tuple(d.id for d in changed)


def place_words(place: int | None, key: bool) -> str:
    """Say a place in words, for the audit record.

    Args:
        place: The number, if any.
        key: The key mark.

    Returns:
        str: Such as ``10, key device``.

    Raises:
        None
    """
    return (str(place) if place is not None else "no number") + (", key device" if key else "")


def _devices_at(uow: MetadataUnitOfWork, site_id: SiteId) -> dict[DeviceId, Device]:
    """Read the devices of a site, retired ones included.

    Args:
        uow: The open unit of work.
        site_id: The site.

    Returns:
        dict[DeviceId, Device]: By ID.

    Raises:
        StorageError: If the store cannot be read.
    """
    where, found, cursor = DeviceFilter(site_id=site_id, include_retired=True), {}, None
    while True:
        page = uow.devices.list_page(PageRequest(limit=MAX_PAGE_LIMIT, cursor=cursor), where)
        found |= {d.id: d for d in page.items}
        if (cursor := page.next_cursor) is None:
            return found


def _check(wanted: Mapping[DeviceId, Arranged], seen: Mapping[DeviceId, Arranged]) -> None:
    """Refuse a change that names too many devices, or one whose old place it did not name.

    Args:
        wanted: The new places.
        seen: What the caller read.

    Returns:
        None

    Raises:
        ValidationError: At ``devices`` or ``seen`` (422).
    """
    if not 1 <= len(wanted) <= MAX_ORDER_DEVICES:
        raise ValidationError(f"name 1 to {MAX_ORDER_DEVICES} devices", field="devices")
    if missing := [i for i in wanted if i not in seen]:
        raise ValidationError(f"seen must also name device {missing[0]}", field="seen")


def set_site_order(metadata: MetadataUnitOfWorkFactory, clock: Clock, site_id: SiteId,
                   wanted: Mapping[DeviceId, Arranged], seen: Mapping[DeviceId, Arranged], *,
                   actor: str, request_id: str | None = None) -> BulkOutcome:  # fmt: skip
    """Set the numbers and the key marks of a site's devices, all or nothing.

    Args:
        metadata: Opens metadata units of work.
        clock: Time source for the audit events.
        site_id: The site.
        wanted: 1 to ``MAX_ORDER_DEVICES`` devices of it, each with its new place.
        seen: What the caller read, for each of them and for any other device on which the
            change rests.
        actor: Who changes the order.
        request_id: The API request, if any.

    Returns:
        BulkOutcome: Which devices changed, and which had the place already.

    Raises:
        ValidationError: Too many or too few devices, or one that ``seen`` lacks (422).
        NotFoundError: No such site, or a device that is not at it (404).
        SiteOrderChangedError: A stored place is not the one seen (409).
    """
    _check(wanted, seen)
    with metadata() as uow:
        site = uow.sites.get(site_id)
        if site is None:
            raise NotFoundError("site", site_id)
        mine = _devices_at(uow, site_id)
        for device_id in (*wanted, *seen):
            if device_id not in mine:
                raise NotFoundError(f"device at {site.name}", device_id)
        stored = {p.device_id: (p.place, p.key) for p in uow.places.list_all(limit=MAX_PLACES)
                  if p.site_id == site_id}  # fmt: skip
        moved = [mine[i] for i, was in seen.items() if stored.get(i, (None, False)) != was]
        if moved:
            raise SiteOrderChangedError(site.name, moved)
        changed = [i for i, new in wanted.items() if stored.get(i, (None, False)) != new]
        uow.places.put(DevicePlace(i, site_id, *wanted[i]) for i in changed)
        now = clock.now_utc()
        for i in changed:
            was = place_words(*stored.get(i, (None, False)))
            audit(uow, now, actor, "device.order", ("device", i), f"{mine[i].name} at {site.name}: "
                  f"{was} -> {place_words(*wanted[i])}", request_id)  # fmt: skip
        uow.commit()
    return BulkOutcome(tuple(changed), tuple(i for i in wanted if i not in changed))
