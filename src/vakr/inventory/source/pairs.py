"""A record of hirdir's beside the one of vakr's that it may be, field by field (META-019, E.43).

Each field has vakr's value and the one that the next apply would give it, so
that a person sees before the match what would change after it: also that a
device would stop, or start.

Dependencies:
    vakr.inventory.source.draft, who: The plan in the making, and a device of the bundle.
    vakr.lifecycle.configmerge: ``known_zone``, whether this host knows a time zone.

Safety:
    Pure, but for the host's list of time zones. Two places of one name are told apart by
    the record that they are.

Example:
    >>> site_pairs(draft, one, stored)  # doctest: +SKIP
"""

from dataclasses import replace
from typing import Any
from uuid import UUID

from vakr.domain.inventory import Device, Site
from vakr.domain.regions import Region, join_path
from vakr.domain.source import stricter
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.records import SourceRegion, SourceSite
from vakr.inventory.source.who import One
from vakr.lifecycle.configmerge import known_zone

type Pair = tuple[str, str | None, str | None]
"""A field, vakr's value, and the one that the next apply would give it."""


def region_pairs(draft: Draft, one: SourceRegion, stored: Any) -> list[Pair]:
    """Put a region beside the one of vakr's that it may be.

    Args:
        draft: The plan in the making.
        one: The region in hirdir.
        stored: vakr's region.

    Returns:
        list[Pair]: Its name, code and parent, and whether it is taken up again.

    Raises:
        None
    """
    code: list[Pair] = [("code", stored.code, one.code)] if "code" in one.given else []
    return [("name", stored.name, one.name), *code, *_taken_up(stored),
            *_region(draft, "parent", stored.parent_id, one.parent_id, one.given)]  # fmt: skip


def site_pairs(draft: Draft, one: SourceSite, stored: Site) -> list[Pair]:
    """Put a site beside the one of vakr's that it may be.

    Args:
        draft: The plan in the making.
        one: The site in hirdir.
        stored: vakr's site.

    Returns:
        list[Pair]: Its name, code, time zone and region, and whether it is taken up again.

    Raises:
        None
    """
    # vakr keeps its zone where hirdir gives none, or one that this host doesn't know.
    zone = one.time_zone if one.time_zone and known_zone(one.time_zone) else stored.time_zone
    return [("name", stored.name, one.name), ("code", stored.code, one.code),
            ("time_zone", stored.time_zone, zone), *_taken_up(stored),
            *_region(draft, "region", stored.region_id, one.region_id, one.given)]  # fmt: skip


def device_pairs(draft: Draft, one: One, site: SourceSite | None, stored: Device) -> list[Pair]:
    """Put a device beside the one of vakr's that it may be.

    Args:
        draft: The plan in the making, its sites compared.
        one: The device in hirdir.
        site: The site that hirdir gives it, if any.
        stored: vakr's device.

    Returns:
        list[Pair]: Its name, address, state and site. A site that differs is also a warning
        that the match may be wrong (ADR-037, decision 4).

    Raises:
        None
    """
    state = stricter(replace(one, stored=stored).own, one.state)
    pairs: list[Pair] = [
        ("name", stored.name, one.said.name),
        ("address", stored.poll_address, one.address or stored.poll_address),
        ("state", stored.admin_state.value, state.value),
    ]
    if site is None:
        return pairs  # hirdir says nothing of the place, so vakr's stays
    old = draft.stored.sites[stored.site_id] if stored.site_id else None
    was = None if old is None else f"{old.name} ({old.code or 'no code'})"
    now = f"{site.name} ({site.code})"
    return [*pairs, _placed(draft, "site", "site", (stored.site_id, was), (site.id, now))]


def _taken_up(stored: Region | Site) -> list[Pair]:
    """Say that a match takes a retired place up again.

    Args:
        stored: vakr's record.

    Returns:
        list[Pair]: One pair for a retired one, else none.

    Raises:
        None
    """
    return [("state", "retired", "in use")] if stored.retired else []


def path_of(draft: Draft, key: UUID | None) -> str | None:
    """Write the path of a stored region.

    Args:
        draft: The plan in the making.
        key: The region, or ``None``.

    Returns:
        str | None: Such as ``Americas > Central``; ``None`` for no region.

    Raises:
        None
    """
    names: list[str] = []
    while key is not None and len(names) <= len(draft.stored.regions):
        region = draft.stored.regions[key]
        names.insert(0, region.name)
        key = region.parent_id
    return join_path(names) if names else None


def _region(draft: Draft, field: str, stored: UUID | None, said: str | None,
            given: frozenset[str]) -> list[Pair]:  # fmt: skip
    """Compare the region around a region or a site.

    Args:
        draft: The plan in the making.
        field: ``parent`` or ``region``, as a person knows it.
        stored: vakr's region around the record.
        said: hirdir's.
        given: The fields that the bundle gives.

    Returns:
        list[Pair]: One pair, or none where the bundle leaves the region out.

    Raises:
        None
    """
    if f"{field}_id" not in given:
        return []
    # A region without a parent is at the top, which is a place. A site without a region has none.
    nowhere = "the top" if field == "parent" else None
    was = path_of(draft, stored) or nowhere
    now = nowhere if said is None else join_path(draft.matches.paths.get(said, ()))
    return [_placed(draft, field, "region", (stored, was), (said, now))]


def _placed(draft: Draft, field: str, kind: str, was: tuple[UUID | None, str | None],
            now: tuple[str | None, str | None]) -> Pair:  # fmt: skip
    """Compare two places by the record that they are, and not by their names.

    Args:
        draft: The plan in the making.
        field: The field, as a person knows it.
        kind: ``region`` or ``site``.
        was: vakr's place and its text.
        now: hirdir's key and its text.

    Returns:
        Pair: Two equal texts where both are one record, also where that match is still open.

    Raises:
        None
    """
    if now[0] is not None:
        open_match = draft.matches.proposals.get((kind, now[0], ""))
        same = open_match.record.id if open_match else draft.place(kind, now[0])
        if same is not None and same == was[0]:
            return field, was[1], was[1]
        if was[1] is not None and was[1] == now[1]:
            return field, was[1], f"another one of that name ({now[0]})"
    return field, was[1], now[1]
