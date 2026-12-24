"""Set our order of a site's devices: numbers and key marks, audited (UI-005, E.60 #20 to #22).

``set_site_order`` gives 1 to ``MAX_ORDER_DEVICES`` devices of one site their
number and their key mark, in one unit of work, all or nothing. The caller also
names what it saw: where a stored number or mark is another one, somebody else
arranged the site in the meantime, and nothing changes. The store makes that
comparison under its write lock, so of two people who save at once one is refused. Any device can be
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

from collections.abc import Iterable, Mapping, Sequence

from vakr.domain.errors import DomainError, NotFoundError, ValidationError
from vakr.domain.ids import DeviceId, SiteId
from vakr.domain.inventory import Device
from vakr.domain.paging import MAX_PAGE_LIMIT, PageRequest
from vakr.domain.site_order import DevicePlace, PlacesChangedError, place_at
from vakr.inventory.edits.device_bulk import BulkOutcome
from vakr.inventory.edits.records import audit
from vakr.ports.clock import Clock
from vakr.ports.metadata import DeviceFilter, MetadataUnitOfWork, MetadataUnitOfWorkFactory

MAX_ORDER_DEVICES = 600
"""Devices one change of a site's order names: their old and new numbers fit in a request's
64 KiB (E.60 #21)."""

type Arranged = tuple[int | None, bool]
"""A number, or none, and the key mark."""


class SiteOrderChangedError(DomainError):
    """The site is not as the caller read it (E.60 #21).

    Attributes:
        devices: Each device whose stored number or mark differs from the one seen, or
            that is at another site.
        elsewhere: True when the devices are at another site.
    """

    def __init__(self, site: str, changed: Sequence[Device], *, elsewhere: bool = False) -> None:
        """Create the error.

        Args:
            site: The site's name.
            changed: The devices that differ, at least one.
            elsewhere: They are not at the site.

        Returns:
            None

        Raises:
            None
        """
        first, more = changed[0].name, len(changed) - 1
        if elsewhere:
            said = f"{first} and {more} more are" if more else f"{first} is"
            text = f"{said} not at {site}; read the site again, then change it"
        else:
            named = f"{first} and {more} more" if more else first
            text = (f"someone else changed the order of {site} ({named}); "
                    "read it again, then change it")  # fmt: skip
        super().__init__(text)
        self.devices = tuple(d.id for d in changed)
        self.elsewhere = elsewhere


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


def _require_here(uow: MetadataUnitOfWork, site: str, mine: Mapping[DeviceId, Device],
                  named: Iterable[DeviceId]) -> None:  # fmt: skip
    """Refuse a change that names a device which is not at the site.

    Args:
        uow: The open unit of work.
        site: The site's name.
        mine: The devices at the site.
        named: Every device that the change names.

    Returns:
        None

    Raises:
        NotFoundError: No such device (404).
        SiteOrderChangedError: Devices that are at another site, or at none (409).
    """
    away = []
    for device_id in named:
        if device_id in mine:
            continue
        device = uow.devices.get(device_id)
        if device is None:
            raise NotFoundError("device", device_id)
        away.append(device)
    if away:
        raise SiteOrderChangedError(site, away, elsewhere=True)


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
        NotFoundError: No such site, or no such device (404).
        SiteOrderChangedError: A stored place is not the one seen, or a device is at another
            site (409).
    """
    _check(wanted, seen)
    with metadata() as uow:
        site = uow.sites.get(site_id)
        if site is None:
            raise NotFoundError("site", site_id)
        mine = _devices_at(uow, site_id)
        _require_here(uow, site.name, mine, dict.fromkeys((*wanted, *seen)))
        try:  # the store compares at the moment of the write, not with an earlier read
            had = uow.places.put(
                [DevicePlace(i, site_id, *new) for i, new in wanted.items()],
                seen=[DevicePlace(i, site_id, *was) for i, was in seen.items()],
            )
        except PlacesChangedError as exc:
            raise SiteOrderChangedError(site.name, [mine[i] for i in exc.devices]) from None
        before = {i: place_at(had.get(i), i, site_id) for i in wanted}
        changed = [i for i, was in before.items() if (was.place, was.key) != wanted[i]]
        now = clock.now_utc()
        for i in changed:
            was = place_words(before[i].place, before[i].key)
            audit(uow, now, actor, "device.order", ("device", i), f"{mine[i].name} at {site.name}: "
                  f"{was} -> {place_words(*wanted[i])}", request_id)  # fmt: skip
        uow.commit()
    return BulkOutcome(tuple(changed), tuple(i for i in wanted if i not in changed))
