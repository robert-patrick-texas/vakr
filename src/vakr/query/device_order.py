"""The orders of the device list (7.7, TUI-002, TUI-003, E.29, E.60 #23).

The default order puts the worst first: the bucket (Attention, Active, Offline),
then E.2 severity. Among devices that are equally bad, "our order" decides: the
key devices of a site, then a person's number, lower first. Then come the most
recent state change (LIFE-006, E.51) and the natural display name. While nobody
arranged anything, the order is the one it always was.

Other orders: ``ours`` (site by site, key devices, number, name), ``name`` (natural
order), ``site`` (its name, then its region's path, so two sites of one name stay
apart; devices without a site last), and ``age`` (never observed first, then
oldest evidence first: what has been dark longest comes first). Each ends with
the device UUID, so it is total and repeatable.

Dependencies:
    vakr.logic.status, vakr.logic.natural: The 7.7 key and name order.
    vakr.query.views: The rows being ordered.

Safety:
    Pure; the order never changes what is collected.

Example:
    >>> ordered([], DeviceSort.OURS)
    []
"""

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from vakr.domain.ids import DeviceId
from vakr.logic.natural import natural_key
from vakr.logic.status import device_sort_key
from vakr.query.listing import DeviceSort
from vakr.query.views import DeviceRow

type SortKey = tuple[Any, ...]


def _arranged(row: DeviceRow) -> SortKey:
    """Return a person's part of the order: the key mark, then the number (E.60 #22).

    Args:
        row: A device row.

    Returns:
        SortKey: Key devices first; a device without a number after those with one.

    Raises:
        None
    """
    return not row.key_device, row.place is None, row.place or 0


def _status_key(row: DeviceRow, changes: Mapping[DeviceId, datetime]) -> SortKey:
    """Return the 7.7 key: bucket, severity, our order, most recent change, name, UUID.

    Args:
        row: A device row.
        changes: Each device's newest lifecycle transition (TUI-002, LIFE-006).

    Returns:
        SortKey: Smaller sorts first; a device with no change sorts after any time.

    Raises:
        ValueError: If a change time is naive.
    """
    s = row.status
    bucket, severity, recency, name = device_sort_key(
        s.bucket, s.severity, changes.get(row.device_id), row.name
    )
    return bucket, severity, *_arranged(row), recency, name, str(row.device_id)


def _name_key(row: DeviceRow) -> SortKey:
    """Return the natural-name key.

    Args:
        row: A device row.

    Returns:
        SortKey: Name, then UUID.

    Raises:
        None
    """
    return (natural_key(row.name), str(row.device_id))


def _site_key(row: DeviceRow) -> SortKey:
    """Return the site key; devices without a site sort last.

    Args:
        row: A device row.

    Returns:
        SortKey: Site presence, site name, region path, device name, UUID.

    Raises:
        None
    """
    site = row.site.value
    region = str(row.region.value or "")
    return (site is None, natural_key(str(site or "")), natural_key(region), *_name_key(row))


def _our_key(row: DeviceRow) -> SortKey:
    """Return the key of our order: site by site, because a number counts within its site.

    Args:
        row: A device row.

    Returns:
        SortKey: The site as in ``_site_key``, key mark, number, device name, UUID.

    Raises:
        None
    """
    return *_site_key(row)[:3], *_arranged(row), *_name_key(row)


def _age_key(row: DeviceRow) -> SortKey:
    """Return the age key: never observed first, then oldest evidence first.

    Args:
        row: A device row.

    Returns:
        SortKey: Observation presence, time, name, UUID.

    Raises:
        None
    """
    at = row.observed_at
    return (at is not None, at.timestamp() if at else 0.0, *_name_key(row))


SORT_KEYS: dict[DeviceSort, Callable[[DeviceRow], SortKey]] = {
    DeviceSort.NAME: _name_key,
    DeviceSort.SITE: _site_key,
    DeviceSort.AGE: _age_key,
    DeviceSort.OURS: _our_key,
}


def ordered(
    rows: Iterable[DeviceRow], sort: DeviceSort, changes: Mapping[DeviceId, datetime] | None = None
) -> list[DeviceRow]:
    """Sort rows by the requested order.

    Args:
        rows: Device rows.
        sort: The order.
        changes: Each device's newest lifecycle transition, for the 7.7 order.

    Returns:
        list[DeviceRow]: Sorted copy.

    Raises:
        ValueError: If a change time is naive.
    """
    if sort is DeviceSort.STATUS:
        known = changes or {}
        return sorted(rows, key=lambda row: _status_key(row, known))
    return sorted(rows, key=SORT_KEYS[sort])
