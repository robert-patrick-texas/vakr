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
from vakr.domain.source import HIRDIR, stricter
from vakr.inventory.guardrails import target_problem
from vakr.inventory.source.device_fields import from_source, new_device
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.end_devices import end_devices, say_the_rest
from vakr.inventory.source.fits import devices_that_fit
from vakr.inventory.source.lines import Lines
from vakr.inventory.source.settle import settle
from vakr.inventory.source.status import case_of
from vakr.inventory.source.twins import twins
from vakr.inventory.source.want_places import may_be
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
        if one.stored is None or one.stored.managed_by != HIRDIR:
            continue
        draft.spoken.add(one.stored.id)
        if one.said.id not in doubled:  # else nobody can say which of them vakr has
            draft.speak_of("device", one.said.id, one.stored, stopped(one))
    for device in stopped_by_all(here, doubled):
        draft.wanted["device"][device.id] = device
    for one in here:
        if why := waits.get(one.said.id) or _why_wait(draft, one):
            draft.wait("device", one.said.id, one.said.name, why)
        else:
            _want(draft, one, now)
    end_devices(draft, cases, lines)
    settle(draft, "device")
    say_the_rest(draft)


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
        asked = said.registration(draft.terms.audience)
        known_as = asked.id if asked else None
        if fits := devices_that_fit(said, known_as, draft.stored.devices):
            return may_be(draft, "device", fits)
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
    fields: dict[str, object] = {"name": said.name, "hid": UUID(said.id)}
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
        if stricter(base.own_admin_state, one.state) is AdminState.RETIRED:
            return kept.id
        kept = None
    if one.said.site_id is None:
        text = "hirdir gives it no site; " + ("vakr's stays" if kept else "give it one there")
    else:
        text = "its site in hirdir waits, or has ended; " + (
            "vakr's stays until then" if kept else "it has none until then")  # fmt: skip
    draft.note("device", one.said.name, text)
    return kept.id if kept else None
