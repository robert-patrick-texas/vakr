"""The regions and sites that hirdir ended: they retire once nothing in use is in them (E.43).

Dependencies:
    vakr.inventory.source.draft: The plan in the making.

Safety:
    Pure. A place that still holds something in use stays, and the plan says what it holds.

Example:
    >>> end_places(draft)  # doctest: +SKIP
"""

from typing import Any
from uuid import UUID

from vakr.domain.enums import AdminState
from vakr.domain.inventory import Device
from vakr.domain.source import HIRDIR
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.status import ENDS, RETIRED, UNKNOWN_END

MAX_NAMED = 3
"""Records that one note names."""


def end_places(draft: Draft) -> None:
    """Retire the sites, then the regions, that hirdir ended, where nothing in use is left.

    Args:
        draft: The plan in the making, its devices settled.

    Returns:
        None

    Raises:
        None
    """
    for kind in ("site", "region"):
        records = draft.bundle.sites if kind == "site" else draft.bundle.regions
        tombs = {t.id: t.reason for t in draft.bundle.tombstones if t.entity == kind}
        tombs |= {one.id: RETIRED for one in records if one.record_status == RETIRED}
        left = []
        for record in draft.final(kind).values():
            if (record.managed_by != HIRDIR or record.retired or record.id in draft.spoken
                    or str(record.hid) not in tombs):  # fmt: skip
                continue
            if tombs[str(record.hid)] in ENDS:
                left.append(record)
            else:
                draft.note(kind, record.name, UNKNOWN_END)
        _end(draft, kind, left)


def _end(draft: Draft, kind: str, left: list[Any]) -> None:
    """Retire each place that holds nothing in use, and note the others.

    Args:
        draft: The plan in the making.
        kind: ``site`` or ``region``.
        left: The places that hirdir ended.

    Returns:
        None

    Raises:
        None
    """
    while done := [r for r in left if not _inside(draft, kind, r.id)]:
        for record in done:  # a region may be free once the one inside it has ended
            draft.end(kind, record, retired=True)
            left.remove(record)
    for record in left:
        names = _inside(draft, kind, record.id)
        more = f" and {len(names) - MAX_NAMED} more" if len(names) > MAX_NAMED else ""
        draft.note(kind, record.name, f"hirdir ended it, but it stays while it holds "
                                      f"{', '.join(names[:MAX_NAMED])}{more}")  # fmt: skip


def _let_go(draft: Draft, device: Device) -> bool:
    """Tell whether a device no longer holds its site, because hirdir took it from vakr.

    Args:
        draft: The plan in the making.
        device: The device as the plan would leave it.

    Returns:
        bool: ``True`` for one that hirdir retired, and for one that it disabled and that
        the bundle doesn't hold in use: its box was cleared, or it is no longer shared.
        One that comes back gets its site from hirdir again.

    Raises:
        None
    """
    said = device.from_source.admin_state
    return device.managed_by == HIRDIR and (
        said is AdminState.RETIRED
        or (said is AdminState.DISABLED and device.id not in draft.spoken))  # fmt: skip


def _inside(draft: Draft, kind: str, key: UUID) -> list[str]:
    """List what holds a place open, as the plan would leave it.

    A site stays for a device of any state, because a person moves it first (E.37 #14). One
    that hirdir stopped and took away from vakr is left out: vakr refuses to move that one.

    Args:
        draft: The plan in the making.
        kind: ``site`` or ``region``.
        key: The place.

    Returns:
        list[str]: Names, such as ``device exa-rtr-01``.

    Raises:
        None
    """
    if kind == "site":
        return [
            f"device {d.name}"
            for d in draft.final("device").values()
            if d.site_id == key and not _let_go(draft, d)
        ]
    return [f"site {s.name}" for s in draft.final("site").values()
            if s.region_id == key and not s.retired] + [
            f"region {r.name}" for r in draft.final("region").values()
            if r.parent_id == key and not r.retired]  # fmt: skip
