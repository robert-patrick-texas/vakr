"""What vakr should hold beside what it has: the changes of a plan (META-018, blueprint E.43).

Each wanted record is compared with the stored one, in the order in which the
records are written. A person reads the difference field by field.

Dependencies:
    vakr.inventory.source.draft: The finished draft.

Safety:
    Pure. Two places of one name are told apart, so that a move never reads as nothing.

Example:
    >>> list(compared(draft))  # doctest: +SKIP
"""

from collections.abc import Iterator
from typing import Any

from vakr.domain.enums import AdminState
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device, Site
from vakr.domain.source import HIRDIR, POLLED
from vakr.inventory.plan_model import diff
from vakr.inventory.source.circuit_notes import interface_details
from vakr.inventory.source.declared import declared_pairs
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.plan_model import SourceChange, Step
from vakr.inventory.source.want_places import region_path


def compared(draft: Draft) -> Iterator[SourceChange | None]:
    """Compare each wanted record with the stored one, in the order of writing.

    Args:
        draft: The finished draft.

    Yields:
        SourceChange | None: A change; ``None`` for a record that agrees.

    Raises:
        None
    """
    regions = sorted(draft.wanted["region"].values(), key=lambda r: _depth(draft, r))
    sites = list(draft.wanted["site"].values())
    yield from (_place(draft, "region", r) for r in regions if not r.retired)
    yield from (_place(draft, "site", s) for s in sites if not s.retired)
    yield from (_device(draft, d) for d in draft.wanted["device"].values())
    # A site ends once its devices have moved, and a region once it is empty.
    yield from (_place(draft, "site", s) for s in sites if s.retired)
    yield from (_place(draft, "region", r) for r in reversed(regions) if r.retired)
    yield from (_interface(draft, i) for i in draft.wanted["interface"].values())


def _depth(draft: Draft, record: Any) -> int:
    """Count the regions around a region, as the plan would leave it.

    Args:
        draft: The draft.
        record: The region.

    Returns:
        int: 0 at the top.

    Raises:
        None
    """
    regions, above, depth = draft.final("region"), record.parent_id, 0
    while above is not None and above in regions and depth <= len(regions):
        above, depth = regions[above].parent_id, depth + 1
    return depth


def _place(draft: Draft, kind: str, record: Any) -> SourceChange | None:
    """Compare a region or a site.

    Args:
        draft: The draft.
        kind: ``region`` or ``site``.
        record: The wanted record.

    Returns:
        SourceChange | None: The change, or ``None`` when nothing differs.

    Raises:
        None
    """
    stored, above = draft.held(kind).get(record.id), "parent" if kind == "region" else "region"
    inside = record.parent_id if kind == "region" else record.region_id
    place = region_path(draft, inside)
    if stored is None:
        details = (f"code {record.code}" if record.code else "no code",
                   *((f"{above} {place}",) if place else ()))  # fmt: skip
        return SourceChange(Step.ADD, kind, record.name, record, None, details)
    if stored == record:
        return None
    before = stored.parent_id if kind == "region" else stored.region_id
    old, new = draft.stored.regions.get(before), draft.final("region").get(inside)
    was, place = _apart(_stored_path(draft, before), place, old, new)
    zones = [] if kind == "region" else [("time_zone", stored.time_zone, record.time_zone)]
    details = diff([("name", stored.name, record.name), ("code", stored.code, record.code),
                    (above, was, place), *zones, ("hid", stored.hid, record.hid),
                    _owner(stored, record)])  # fmt: skip
    step = {(False, True): Step.RETIRE, (True, False): Step.RESTORE}.get(
        (stored.retired, record.retired), Step.UPDATE)  # fmt: skip
    return SourceChange(step, kind, record.name, record, stored, details)


def _owner(stored: Any, record: Any) -> tuple[str, str, str]:
    """Say who manages a record before and after.

    Args:
        stored: The record as it is.
        record: The record as it would be.

    Returns:
        tuple[str, str, str]: ``managed by``, and both sides. They differ only for a record
        that comes back to hirdir after ``vakr inventory adopt`` (E.43 #33).

    Raises:
        None
    """
    old, new = ("hirdir" if r.managed_by == HIRDIR else "vakr" for r in (stored, record))
    return "managed by", old, new


def _stored_path(draft: Draft, key: Any) -> str | None:
    """Write where a place is now.

    Args:
        draft: The draft.
        key: The region that it is in, or ``None``.

    Returns:
        str | None: The path in storage.

    Raises:
        None
    """
    return region_path(Draft(draft.bundle, draft.stored, draft.terms), key)


def _device(draft: Draft, record: Device) -> SourceChange | None:
    """Compare a device.

    Args:
        draft: The draft.
        record: The wanted device.

    Returns:
        SourceChange | None: The change, or ``None`` when nothing differs.

    Raises:
        None
    """
    stored, sites = draft.stored.devices.get(record.id), draft.final("site")
    site = sites[record.site_id].name if record.site_id else None
    if stored is None:
        ping = () if record.credential_ref else ("no SNMP credential: ping only",)
        state = record.from_source.admin_state
        stops = () if state in (None, AdminState.ENABLED) else (f"hirdir's state: {state.value}",)
        details = (record.poll_address, f"at site {site}" if site else "no site", *ping, *stops)
        return SourceChange(Step.ADD, "device", record.name, record, None, details)
    if stored == record:
        return None
    old = draft.stored.sites[stored.site_id] if stored.site_id else None
    new = sites[record.site_id] if record.site_id else None
    was = old.name if old else None
    if old and new and old.id != new.id and was == site:  # two sites of one name (META-015)
        was, site = _apart(_site_label(draft, old), _site_label(draft, new), old, new)
    had, said = stored.from_source, record.from_source
    details = diff([
        ("name", stored.name, record.name), ("address", stored.poll_address, record.poll_address),
        ("site", was, site), ("hid", stored.hid, record.hid),
        ("hostname", had.hostname, said.hostname), ("fqdn", had.fqdn, said.fqdn),
        ("operator", had.operator, said.operator), ("form", had.form, said.form),
        ("hirdir's state", had.admin_state, said.admin_state),
        ("vakr's state", stored.own_admin_state, record.own_admin_state), _owner(stored, record),
        *declared_pairs(had.hardware, said.hardware),
    ])  # fmt: skip
    return SourceChange(_step(stored, record), "device", record.name, record, stored, details)


def _apart(was: str | None, now: str | None, old: Any, new: Any) -> tuple[str | None, str | None]:
    """Tell two places apart that read the same, as when one was deleted and made again.

    Args:
        was: The place before.
        now: The place after.
        old: The region or the site before, or ``None``.
        new: The one after, or ``None``.

    Returns:
        tuple[str | None, str | None]: Both texts, where they need it with the end of the
        key in hirdir: a new record has no ID of vakr's yet that would stay.

    Raises:
        None
    """
    if was != now or old is None or new is None or old.id == new.id:
        return was, now
    return f"{was} [{(old.hid or old.id).hex[-12:]}]", f"{now} [{(new.hid or new.id).hex[-12:]}]"


def _site_label(draft: Draft, site: Site) -> str:
    """Name a site so that it can be told from another one of its name.

    Args:
        draft: The draft.
        site: The site.

    Returns:
        str: Its name, its region and its code.

    Raises:
        None
    """
    where = region_path(draft, site.region_id) or "no region"
    return f"{site.name} ({where}, {f'code {site.code}' if site.code else 'no code'})"


def _step(stored: Device, record: Device) -> Step:
    """Say what a change does to the polling of a device.

    Args:
        stored: The device as it is.
        record: The device as it would be.

    Returns:
        Step: ``DISABLE`` or ``RETIRE`` for one that stops, ``RESTORE`` for one that starts
        again, else ``UPDATE``.

    Raises:
        None
    """
    was, now = stored.admin_state, record.admin_state
    if was is now:
        return Step.UPDATE
    if now is AdminState.RETIRED:
        return Step.RETIRE
    if was in POLLED:
        return Step.DISABLE if now is AdminState.DISABLED else Step.UPDATE
    return Step.RESTORE if now in POLLED else Step.UPDATE


def _interface(draft: Draft, record: Interface) -> SourceChange | None:
    """Compare an interface.

    Args:
        draft: The draft.
        record: The wanted interface.

    Returns:
        SourceChange | None: The change, or ``None`` when nothing differs.

    Raises:
        None
    """
    stored = next(i for i in draft.stored.interfaces[record.device_id] if i.id == record.id)
    if stored == record:
        return None
    device = draft.final("device")[record.device_id].name
    details = interface_details(stored.annotation, record.annotation)
    return SourceChange(Step.UPDATE, "interface", f"{device} {record.if_name}", record, stored,
                        details)  # fmt: skip
