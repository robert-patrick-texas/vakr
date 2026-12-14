"""Which of vakr's devices each device of a bundle is, before any is worked out (E.43 #6 to #8).

A device of the bundle is the one of vakr's with its key, else the nearest one
before it on its line of replacement. So vakr's device goes on under the new
key, with its graphs. A record in the bundle that ended, or that vakr can't
read, doesn't stand in the way of what took its place. The order of the bundle
plays no part.

Dependencies:
    vakr.inventory.source.lines, status, twins: The lines, hirdir's words, and how the
        others are named.

Safety:
    Pure.

Example:
    >>> [one.stored for one in places(draft, cases, lines)]  # doctest: +SKIP
"""

from collections import defaultdict
from collections.abc import Collection, Iterator
from dataclasses import dataclass, replace
from uuid import UUID

from vakr.domain.enums import AdminState
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, parse_id
from vakr.domain.inventory import Device
from vakr.domain.source import HIRDIR, stricter
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.lines import Lines
from vakr.inventory.source.records import SourceDevice
from vakr.inventory.source.settle import POLLED
from vakr.inventory.source.status import Case
from vakr.inventory.source.stored import by_hid
from vakr.inventory.source.twins import Claim, others


@dataclass(frozen=True, slots=True)
class One:
    """A device of the bundle that vakr should hold.

    Attributes:
        said: The device in hirdir.
        state: hirdir's state for it.
        stored: The device of vakr's that it is, if vakr has it.
        known_as: vakr's ID in hirdir's registration, where vakr has no such device.
    """

    said: SourceDevice
    state: AdminState | None
    stored: Device | None
    known_as: UUID | None

    @property
    def address(self) -> str | None:
        """Where hirdir says that the device is polled.

        Args:
            None

        Returns:
            str | None: The primary management address, else the FQDN.

        Raises:
            None
        """
        return self.said.address or self.said.fqdn

    @property
    def own(self) -> AdminState:
        """Vakr's own state, once hirdir has the device in use.

        Args:
            None

        Returns:
            AdminState: The stored one. Only hirdir ends its devices, so one that vakr retired
            while it was vakr's own is taken up again.

        Raises:
            None
        """
        own = self.stored.own_admin_state if self.stored else AdminState.ENABLED
        return AdminState.ENABLED if own is AdminState.RETIRED else own


def places(draft: Draft, cases: dict[str, Case], lines: Lines) -> Iterator[One]:
    """Find which of vakr's devices each device of the bundle is.

    Args:
        draft: The plan in the making.
        cases: What hirdir says of each device.
        lines: The lines of replacement.

    Yields:
        One: Each device that vakr should hold. One that ends, or that vakr can't read,
        doesn't stand in the way of what took its place.

    Raises:
        None
    """
    known = {str(hid): device for hid, device in by_hid(draft.stored.devices.values()).items()}
    live = {key for key, case in cases.items() if case.live}
    for one in draft.bundle.devices:
        if one.id not in live:
            continue
        before = (known[k] for k in lines.before(one.id, stop=live) if k in known and k not in live)
        stored = known.get(one.id) or next(before, None)
        ours = stored is None or stored.managed_by != HIRDIR
        if ours and cases[one.id].state is AdminState.RETIRED:
            continue  # vakr never had it, or manages it itself: hirdir retires only its own
        yield One(one, cases[one.id].state, stored, None if stored else _known_as(draft, one))


def _known_as(draft: Draft, one: SourceDevice) -> UUID | None:
    """Read the ID that hirdir knows a new device by.

    Args:
        draft: The plan in the making.
        one: The device in hirdir.

    Returns:
        UUID | None: vakr's ID; ``None`` when hirdir has none, when it is another tool's
        text, or when vakr has a device with it.

    Raises:
        None
    """
    asked = one.registration(draft.terms.audience)
    try:
        key = parse_id(DeviceId, asked.id if asked else None)
    except ValidationError:
        return None
    return None if key in draft.stored.devices else key


def claims(here: list[One]) -> Iterator[Claim]:
    """List the name and the address that each device would have in vakr.

    Args:
        here: The devices of the bundle.

    Yields:
        Claim: A name; and an address, where vakr would poll it.

    Raises:
        None
    """
    for one in here:
        yield one.said.id, "name", one.said.name, one.said.name
        if one.address is not None and stricter(one.own, one.state) in POLLED:
            yield one.said.id, "address", one.address.lower(), one.address


def claimed_twice(here: list[One]) -> dict[str, str]:
    """Find the devices of the bundle that stand for one of vakr's.

    hirdir would have to name one vakr ID on two devices, or have two take the place of one.
    Nothing says which is right, so each of them waits.

    Args:
        here: The devices of the bundle.

    Returns:
        dict[str, str]: Why each of them waits, by its key in hirdir.

    Raises:
        None
    """
    those: defaultdict[UUID, list[tuple[str, str]]] = defaultdict(list)
    for one in here:
        if (key := one.stored.id if one.stored else one.known_as) is not None:
            those[key].append((one.said.id, one.said.name))
    return {hid: f"another device in hirdir stands for the same device of vakr's too "
                 f"({others(hid, found)}); correct it there"
            for found in those.values() if len(found) > 1 for hid, _ in found}  # fmt: skip


def stopped_by_all(here: list[One], doubled: Collection[str]) -> Iterator[Device]:
    """Find the devices that two records stand for, where each of them stops the device.

    Args:
        here: The devices of the bundle.
        doubled: The keys of those that stand for one of vakr's with another one.

    Yields:
        Device: vakr's device with hirdir's stop, the milder one where they differ.

    Raises:
        None
    """
    those: defaultdict[UUID, list[Device | None]] = defaultdict(list)
    for one in here:
        if one.said.id in doubled and one.stored is not None and one.stored.managed_by == HIRDIR:
            those[one.stored.id].append(stopped(one))
    for found in those.values():
        stops = [device for device in found if device is not None]
        if len(stops) == len(found):
            yield min(stops, key=lambda d: d.from_source.admin_state is AdminState.RETIRED)


def stopped(one: One) -> Device | None:
    """Return a device as it is when it waits and hirdir stops it.

    Args:
        one: The device.

    Returns:
        Device | None: vakr's device with hirdir's stop; ``None`` where that changes nothing.

    Raises:
        None
    """
    if one.stored is None or one.state is None or one.state in POLLED:
        return None
    if one.stored.managed_by != HIRDIR:
        return None  # vakr's own again after `adopt`: it passes back whole, or not at all
    had = one.stored.from_source
    if stricter(had.admin_state or AdminState.ENABLED, one.state) is had.admin_state:
        return None
    return replace(one.stored, from_source=replace(had, admin_state=one.state))
