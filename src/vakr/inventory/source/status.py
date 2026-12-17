"""What hirdir's words for the state of a record mean to vakr (META-016, META-021, E.43 #3).

What hirdir calls a device's state comes from three places: the record's own
status, vakr's registration, and whether the device is meant to be online. A
word that vakr doesn't know changes nothing, and the plan lists the record.

Dependencies:
    vakr.domain.enums: The states that vakr knows.

Safety:
    Pure.

Example:
    >>> from vakr.inventory.source.records import Registration
    >>> case_of(SourceDevice("d1", None, "r1", registrations=(Registration("vakr", "removed"),)),
    ...         "vakr").state
    <AdminState.DISABLED: 'disabled'>
"""

from dataclasses import dataclass

from vakr.domain.enums import AdminState
from vakr.domain.source import SOURCE_STATES
from vakr.inventory.source.records import SourceDevice

ACTIVE, DRAFT, RETIRED = "active", "draft", "retired"
"""The words for a record's own status. Left out, it is active."""
WATCHED = frozenset({"pending", "registered", "not_reported"})
REMOVED = "removed"
ENDS = frozenset({"retired", "deleted", "merged", "replaced", "not_shared"})
"""The reasons of a tombstone that end a region, a site or a circuit."""
UNKNOWN_END = "hirdir ended it for a reason that vakr doesn't know, so nothing changes"

_STATES = {state.value: state for state in SOURCE_STATES}
"""hirdir's four states; ``ping`` is vakr's own, so a word that vakr doesn't know there (E.44)."""


@dataclass(frozen=True, slots=True)
class Case:
    """What hirdir says of one device.

    Attributes:
        state: hirdir's state, ``None`` when it has none (E.43 #21).
        ends: Whether hirdir takes the device away from vakr: its own record is retired,
            or a person cleared vakr's box.
        problem: Why the record changes nothing, as the start of a sentence; ``None`` when
            vakr can read it.
        asked: Whether vakr's box is ticked or was ticked, so that there is a registration.
    """

    state: AdminState | None = None
    ends: bool = False
    problem: str | None = None
    asked: bool = True

    @property
    def live(self) -> bool:
        """Whether vakr should hold the device and watch it.

        Args:
            None

        Returns:
            bool: ``False`` for one that ends or that vakr can't read.

        Raises:
            None
        """
        return not self.ends and self.problem is None


def odd(kind: str, status: str | None) -> str | None:
    """Say why a record's own status keeps vakr from taking the record.

    hirdir writes a draft site or region, because a device may be there already. A draft
    device or circuit is planned and not in service.

    Args:
        kind: The kind of record.
        status: Its ``record_status``.

    Returns:
        str | None: The reason; ``None`` for a status that vakr takes, and for ``retired``.

    Raises:
        None
    """
    if status in (None, ACTIVE, RETIRED) or (status == DRAFT and kind in ("region", "site")):
        return None
    if status == DRAFT:
        return "it is a draft in hirdir, not in service yet"
    return f"hirdir gives it the status {status!r}, which vakr doesn't know"


def case_of(device: SourceDevice, audience: str) -> Case:
    """Read what hirdir says of a device.

    Args:
        device: The device in hirdir.
        audience: The short name that vakr has there.

    Returns:
        Case: Its state, its end, or why the record changes nothing.

    Raises:
        None
    """
    asked = device.registration(audience)
    if device.record_status == RETIRED:
        return Case(AdminState.RETIRED, ends=True)
    if why := odd("device", device.record_status):
        return Case(problem=why)
    if asked is None:
        return Case(problem="it has no registration for vakr in hirdir",
                    asked=False)  # fmt: skip
    if asked.status == REMOVED:
        return Case(AdminState.DISABLED, ends=True)
    odd_word = None
    if asked.status not in WATCHED:
        odd_word = "the status of its registration"
    elif device.admin_state is not None and device.admin_state not in _STATES:
        odd_word = "the state that hirdir gives it"
    if odd_word:
        return Case(problem=f"vakr doesn't know {odd_word}")
    return Case(_STATES.get(device.admin_state or ""))
