"""The devices that vakr should hold, as hirdir has them (META-016, META-021, E.43).

hirdir decides a device's names, address, site, operator, form and its own
state. vakr keeps the credential, the intervals, the tags and the state that an
admin set.

First each device of the bundle gets its place (``who``). Then the bundle's
names and addresses are compared (``twins``). Only then is each device worked
out. One that waits stays as it is, but for a stop: when hirdir disables a
device, nothing holds that back.

Dependencies:
    vakr.inventory.guardrails: The networks that vakr may poll (15.5).
    vakr.inventory.source.draft, who, twins, fits, settle: The plan in the making.

Safety:
    Pure. An address outside the guardrails is never taken, so a wrong address in
    hirdir gets neither a ping nor a community string.

Example:
    >>> want_devices(draft, now)  # doctest: +SKIP
"""

from datetime import datetime
from uuid import UUID

from vakr.domain.enums import AdminState
from vakr.domain.errors import ValidationError
from vakr.domain.inventory import Device
from vakr.domain.source import HIRDIR
from vakr.inventory.guardrails import target_problem
from vakr.inventory.source.device_fields import from_source, new_device
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.end_devices import end_devices, say_the_rest
from vakr.inventory.source.fits import devices_that_fit
from vakr.inventory.source.lines import Lines
from vakr.inventory.source.pairs import device_pairs
from vakr.inventory.source.propose import ask
from vakr.inventory.source.settle import settle
from vakr.inventory.source.status import case_of
from vakr.inventory.source.twins import twins
from vakr.inventory.source.who import One, claimed_twice, claims, places, stopped, stopped_by_all


def want_devices(draft: Draft, now: datetime) -> None:
    """Work out the devices, and end those that hirdir ended.

    Args:
        draft: The plan in the making, its sites settled.
        now: The time of a new record (UTC).

    Returns:
        None

    Raises:
        None
    """
    cases = {one.id: case_of(one, draft.terms.audience) for one in draft.bundle.devices}
    lines = Lines(draft.bundle.devices, draft.bundle.tombstones)
    here = list(places(draft, cases, lines))
    doubled = claimed_twice(here)
    waits = twins("device", claims(here)) | doubled
    for one in here:
        if one.stored is None:
            draft.matches.new[one.said.id] = "device"
            continue
        draft.spoken.add(one.stored.id)
        if one.said.id not in doubled:  # else nobody can say which of them vakr has
            draft.speak_of("device", one.said.id, one.stored, stopped(one))
    for device in stopped_by_all(here, doubled):
        draft.wanted["device"][device.id] = device
    _compare(draft, here)
    sites = {site.id: site for site in draft.bundle.sites}
    for one in here:
        fits = draft.matches.fits["device"].get(one.said.id)
        if fits and one.said.id not in waits:
            mine, site = draft.stored.devices[next(iter(fits))], sites.get(one.said.site_id or "")
            ask(draft, "device", one.said, device_pairs(draft, one, site, mine))
        elif why := waits.get(one.said.id) or _why_wait(draft, one):
            draft.wait("device", one.said.id, one.said.name, why)
        else:
            _want(draft, one, now)
    end_devices(draft, cases, lines)
    settle(draft, "device")
    say_the_rest(draft)


def _compare(draft: Draft, here: list[One]) -> None:
    """Compare the new devices with those of vakr's that have no match yet.

    Args:
        draft: The plan in the making.
        here: The devices of the bundle.

    Returns:
        None

    Raises:
        None
    """
    asked = draft.matches.to_compare("device", draft.terms.fresh)
    new = [one.said for one in here if one.said.id in asked]
    ids = [found.id if (found := said.registration(draft.terms.audience)) else None for said in new]
    found = devices_that_fit(zip(new, ids, strict=True), draft.free("device"),
                             draft.stored.sys_names)  # fmt: skip
    draft.matches.compare("device", found)


def _why_wait(draft: Draft, one: One) -> str | None:
    """Say why vakr can't take a device as hirdir has it.

    Args:
        draft: The plan in the making.
        one: The device.

    Returns:
        str | None: The reason, and what a person does about it; ``None`` when vakr can.

    Raises:
        None
    """
    said, address = one.said, one.address
    if one.stored is None:
        if address is None:
            return "it has no primary management address and no FQDN in hirdir"
        if said.site_id is not None and draft.place("site", said.site_id) is None:
            return "its site waits, or has ended"
    if address is not None and (problem := target_problem(address, draft.terms.targets)):
        return f"its address {address} {problem} (15.5)"
    return None


def _want(draft: Draft, one: One, now: datetime) -> None:
    """Ask for one device, or let it wait when vakr can't store it.

    Args:
        draft: The plan in the making.
        one: The device.
        now: The time of a new record (UTC).

    Returns:
        None

    Raises:
        None
    """
    said, base = one.said, one.stored or new_device(one.known_as, draft.terms.credential, now)
    # One that was retired is in use again: a person confirmed that it is this one (E.43 #10).
    fields: dict[str, object] = {"name": said.name, "hid": UUID(said.id),
                                 "own_admin_state": one.own}  # fmt: skip
    try:
        fields["from_source"] = from_source(said, base.from_source, one.state)
    except ValidationError as exc:
        draft.wait("device", said.id, said.name, f"vakr can't store it: {exc}")
        return
    if one.address is not None:
        fields["poll_address"] = one.address
    else:
        draft.note("device", said.name, "hirdir gives no address; vakr's stays")
    fields["site_id"] = _site(draft, one, base)
    if base.managed_by != HIRDIR and one.own is not AdminState.ENABLED:
        stays = {AdminState.DISABLED: "disabled",
                 AdminState.PING: "in the Ping state"}.get(one.own, "in maintenance")  # fmt: skip
        draft.note("device", said.name, f"vakr's own state keeps it {stays}; an operator can "
                                        "change that in vakr")  # fmt: skip
    draft.want("device", said.id, said.name, base, fields)


def _site(draft: Draft, one: One, base: Device) -> UUID | None:
    """Say at which site a device is, where hirdir gives one that vakr can use.

    Args:
        draft: The plan in the making; gets a note where vakr's site stays.
        one: The device.
        base: The stored device, or a new one.

    Returns:
        UUID | None: The site. Nothing in use may be at a retired one (E.37 #14); a device
        that is retired itself keeps it.

    Raises:
        None
    """
    if (site := draft.place("site", one.said.site_id)) is not None:
        return site
    kept = draft.final("site").get(base.site_id) if base.site_id is not None else None
    if kept is not None and kept.retired:
        if one.state is AdminState.RETIRED:
            return kept.id
        kept = None
    if one.said.site_id is None:
        text = "hirdir gives it no site; " + ("vakr's stays" if kept else "give it one there")
    else:
        text = "its site in hirdir waits, or has ended; " + (
            "vakr's stays until then" if kept else "it has none until then")  # fmt: skip
    draft.note("device", one.said.name, text)
    return kept.id if kept else None
