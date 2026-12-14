"""The devices that hirdir ended, and those that it says nothing of (META-009, E.43).

A device that ends is disabled or retired, and keeps its history. Only its
state changes, so nothing can hold its end back: not a name that another one
has, nor an address outside the guardrails.

Dependencies:
    vakr.inventory.source.draft, lines, status: The plan in the making, what took the
        place of what, and hirdir's words.

Safety:
    Pure. A device that the bundle doesn't speak of is never stopped.

Example:
    >>> _STATES["merged"].value  # the switch is a unit of a stack now
    'retired'
"""

from dataclasses import replace

from vakr.domain.enums import AdminState
from vakr.domain.inventory import Device
from vakr.domain.source import HIRDIR, stricter
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.lines import REPLACED, Lines
from vakr.inventory.source.records import Tombstone
from vakr.inventory.source.settle import POLLED
from vakr.inventory.source.status import UNKNOWN_END, Case
from vakr.inventory.source.stored import by_hid, in_use

_STATES = {"retired": AdminState.RETIRED, "deleted": AdminState.RETIRED,
           "merged": AdminState.RETIRED, "not_shared": AdminState.DISABLED}  # fmt: skip
"""What each reason of a tombstone does to a device. `replaced` depends on the new one."""

UNREAD_HEIR = "hirdir replaced it, and vakr can't read the state of the new one, so nothing changes"


def end_devices(draft: Draft, cases: dict[str, Case], lines: Lines) -> None:
    """Stop the devices that hirdir ended: by their own record, or by a tombstone.

    A device that goes on under the key of what replaced it is not ended.

    Args:
        draft: The plan in the making, its devices worked out.
        cases: What hirdir says of each device of the bundle.
        lines: The lines of replacement.

    Returns:
        None

    Raises:
        None
    """
    known = {str(hid): device for hid, device in by_hid(draft.stored.devices.values()).items()}
    _by_record(draft, cases, lines, known)
    _by_tombstone(draft, cases, lines, known)


def _by_record(draft: Draft, cases: dict[str, Case], lines: Lines,
               known: dict[str, Device]) -> None:  # fmt: skip
    """End the devices whose own record ends them, and leave those that vakr can't read.

    Args:
        draft: The plan in the making.
        cases: What hirdir says of each device of the bundle.
        lines: The lines of replacement.
        known: vakr's devices by their key in hirdir.

    Returns:
        None

    Raises:
        None
    """
    tombs = {t.id: t.reason or "" for t in draft.bundle.tombstones}
    ended = {key for key, case in cases.items() if case.ends}
    older = {old for key in ended for old in lines.before(key)}
    for key in sorted(ended, key=lambda k: (k in older, k)):  # the newest hardware first
        if key in known:
            ends = [known[key]]
        else:  # else the nearest one before it that the bundle doesn't speak of itself
            ends = [known[k] for k in lines.before(key) if k in known and k not in cases]
        stored = next((device for device in ends if _may_end(draft, device)), None)
        # One that its own tombstone retires is left to that, and so are those before it.
        own = _STATES.get(tombs.get(str(stored.hid), "")) if stored and key not in known else None
        if stored and own is not AdminState.RETIRED:
            _end(draft, stored, cases[key].state, key)
    # A tombstone that says more than `replaced` is hirdir's own word: it ends the device.
    told = {key for key, reason in tombs.items() if reason in _STATES}
    for one in draft.bundle.devices:
        stored, case = known.get(one.id), cases[one.id]
        if case.problem is None or (stored is not None and stored.id in draft.spoken):
            continue  # one that was replaced goes on under its new key
        so = "so nothing changes" if stored else "so vakr doesn't take it"
        draft.note("device", one.name, f"{case.problem}, {so}")
        if stored is None and case.asked:  # what it took the place of stays as it is too
            line = [known[k] for k in lines.before(one.id)
                    if k in known and k not in cases and k not in told]  # fmt: skip
            stored = next((device for device in line if _may_end(draft, device)), None)
            if stored is not None:
                draft.note("device", stored.name, UNREAD_HEIR)
        if stored is not None:
            draft.freeze("device", one.id, stored)


def _by_tombstone(draft: Draft, cases: dict[str, Case], lines: Lines,
                  known: dict[str, Device]) -> None:  # fmt: skip
    """End the devices that a tombstone names.

    Args:
        draft: The plan in the making.
        cases: What hirdir says of each device of the bundle.
        lines: The lines of replacement.
        known: vakr's devices by their key in hirdir.

    Returns:
        None

    Raises:
        None
    """
    for tomb in draft.bundle.tombstones:
        stored = known.get(tomb.id) if tomb.entity == "device" else None
        if stored is None or not in_use(stored) or not _may_end(draft, stored):
            continue
        state = _STATES.get(tomb.reason or "")
        if tomb.reason == REPLACED:
            state = _replaced(draft, cases, lines, tomb, stored)
        elif state is None:
            draft.note("device", stored.name, UNKNOWN_END)
        _end(draft, stored, state)


def _may_end(draft: Draft, stored: Device) -> bool:
    """Tell whether a device is hirdir's to stop, and not spoken for.

    Args:
        draft: The plan in the making.
        stored: vakr's device.

    Returns:
        bool: ``False`` for vakr's own, and for one that goes on, has ended, or is left as
        it is because vakr can't read what took its place.

    Raises:
        None
    """
    return stored.managed_by == HIRDIR and stored.id not in (
        draft.spoken | draft.ended | draft.frozen)  # fmt: skip


def _end(draft: Draft, stored: Device, state: AdminState | None, hid: str | None = None) -> None:
    """Give a device the state that hirdir ends it with.

    Args:
        draft: The plan in the making.
        stored: vakr's device.
        state: The state; ``None`` changes nothing. A device that was retired stays so.
        hid: Its key, where the bundle still holds it.

    Returns:
        None

    Raises:
        None
    """
    if state is not None:
        had = stored.from_source.admin_state
        said = replace(stored.from_source, admin_state=stricter(state, had))
        draft.end("device", stored, hid, from_source=said)


def _replaced(draft: Draft, cases: dict[str, Case], lines: Lines, tomb: Tombstone,
              stored: Device) -> AdminState | None:  # fmt: skip
    """Say what becomes of a replaced device that doesn't go on under a new key.

    Args:
        draft: The plan in the making.
        cases: What hirdir says of each device of the bundle.
        lines: The lines of replacement.
        tomb: The tombstone of the device.
        stored: vakr's device.

    Returns:
        AdminState | None: ``RETIRED`` where vakr has what came after as another device,
        ``DISABLED`` where that is not registered with vakr, and ``None`` where vakr can't
        read what hirdir says of it.

    Raises:
        None
    """
    after = [cases[key] for key in lines.after(tomb.id) if key in cases]
    if any(case.problem is None for case in after):
        return AdminState.RETIRED
    if any(case.asked for case in after):
        return None  # `_by_record` left it as it is, and says so
    tombs = {t.id: _STATES.get(t.reason or "") for t in draft.bundle.tombstones
             if t.entity == "device"}  # fmt: skip
    if end := next((tombs[key] for key in lines.after(tomb.id) if tombs.get(key)), None):
        return end  # the new one ended too
    draft.note("device", stored.name, "hirdir replaced it, and the new one is not registered "
                                      "with vakr: tick vakr's box on it")  # fmt: skip
    return AdminState.DISABLED


def say_the_rest(draft: Draft) -> None:
    """Note the devices of vakr's that the bundle doesn't speak of (E.43 #12).

    Args:
        draft: The plan in the making, its devices settled.

    Returns:
        None

    Raises:
        None
    """
    for one in draft.bundle.devices:
        key = draft.place("device", one.id) if ("device", one.id) in draft.waiting else None
        if key is not None and str((stored := draft.stored.devices[key]).hid) != one.id:
            goes_on = draft.final("device")[key].admin_state in POLLED
            until = "vakr goes on with it" if goes_on else "it stays stopped"
            draft.note("device", stored.name, f"hirdir replaced it with {one.name}, which waits; "
                                              f"until then {until}")  # fmt: skip
    named = {one.id for one in draft.bundle.devices} | {
        t.id for t in draft.bundle.tombstones if t.entity == "device"}  # fmt: skip
    listed = draft.spoken | draft.matches.rivals.keys() | draft.frozen
    for device in sorted(draft.stored.devices.values(), key=lambda d: d.name):
        if not in_use(device) or device.id in listed:
            continue
        goes_on = "it is polled as before" if device.admin_state in POLLED else "it stays as it is"
        if device.managed_by != HIRDIR and str(device.hid) in named:
            text = "hirdir doesn't give it to vakr any more, and vakr manages it"
            draft.note("device", device.name, f"{text}; {goes_on}")
        elif device.managed_by != HIRDIR:
            draft.note("device", device.name, f"hirdir has no record that matches it; {goes_on}")
        elif str(device.hid) not in named:
            draft.note("device", device.name, f"hirdir says nothing of it any more; {goes_on}")
