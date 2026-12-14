"""What taking a bundle would change in vakr, and what waits (META-018, blueprint E.43).

A change holds the record as vakr should store it. Applying the plan writes
those records and works nothing out again, so what a person reads is what is
written. A record that can't be applied waits, with the reason, and holds no
other record back.

Dependencies:
    vakr.domain: The records of the inventory.

Safety:
    Names, codes and addresses only; no secret is part of an inventory.

Example:
    >>> SourcePlan("hirdir", None).summary
    'no changes'
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device, Site
from vakr.domain.regions import Region

type Record = Region | Site | Device | Interface


class Step(StrEnum):
    """What applying the plan does to one record."""

    ADD = "add"
    UPDATE = "update"
    DISABLE = "disable"
    RETIRE = "retire"
    RESTORE = "restore"


STOPS = frozenset({Step.DISABLE, Step.RETIRE})
"""The steps that end the polling of a device (E.43 #14)."""


@dataclass(frozen=True, slots=True)
class SourceChange:
    """One record that the plan writes.

    Attributes:
        step: What happens.
        kind: ``region``, ``site``, ``device`` or ``interface``.
        name: The record as a person knows it; ``device ifname`` for an interface.
        record: The record as vakr should store it.
        stored: The record as it is now; ``None`` for a new one.
        details: What changes, one item for each field.
    """

    step: Step
    kind: str
    name: str
    record: Record
    stored: Record | None
    details: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SourceWaiting:
    """A record of the bundle that can't be applied yet, and why.

    Attributes:
        kind: ``region``, ``site``, ``device`` or ``circuit``.
        name: The record as hirdir names it.
        hid: Its key in hirdir.
        reason: Why it waits, and what a person does about it.
        choice: More than one record of vakr's may be this one, so a person says which.
    """

    kind: str
    name: str
    hid: str
    reason: str
    choice: bool = False


@dataclass(frozen=True, slots=True)
class SourceProposal:
    """A record of hirdir's and the one of vakr's that it may be, for a person to confirm.

    Attributes:
        kind: ``region``, ``site``, ``device`` or ``circuit``.
        name: The record as hirdir names it.
        hid: Its key in hirdir.
        record: vakr's record; for a circuit, the interface that it was typed on.
        label: vakr's record as a person knows it.
        agrees: What the two share, such as ``name and address``; empty for a pair that a
            person made by hand.
        differs: What the next apply would change, one item for each field.
        sure: ``vakr inventory match --all`` takes it too (E.43 #10).
    """

    kind: str
    name: str
    hid: str
    record: Record
    label: str
    agrees: str
    differs: tuple[str, ...]
    sure: bool


@dataclass(frozen=True, slots=True)
class SourceNote:
    """Something that a person should know, and that changes nothing.

    Attributes:
        kind: The kind of record.
        name: The record.
        text: What there is to know.
    """

    kind: str
    name: str
    text: str


@dataclass(frozen=True, slots=True)
class SourcePlan:
    """Everything that applying a bundle would change.

    Attributes:
        source: The inventory it comes from, such as ``hirdir``.
        generated_at: When the bundle was written.
        changes: The changes, in the order in which they are written.
        waiting: What can't be applied yet, in the bundle's order within its kind.
        notes: What a person should know.
        unchanged: How many records agree already.
        proposals: The first matches that a person can confirm (META-019).
        new: The kind of each record of hirdir's that vakr has no record of, by its key.
        free: The IDs of vakr's regions, sites and devices that have no match yet.
        polled: How many devices vakr polls now that are hirdir's, or are by this plan.
    """

    source: str
    generated_at: datetime | None
    changes: tuple[SourceChange, ...] = ()
    waiting: tuple[SourceWaiting, ...] = ()
    notes: tuple[SourceNote, ...] = ()
    unchanged: int = 0
    proposals: tuple[SourceProposal, ...] = ()
    new: Mapping[str, str] = field(default_factory=dict)
    free: frozenset[UUID] = frozenset()
    polled: int = 0

    @property
    def summary(self) -> str:
        """Count each step in one line.

        Args:
            None

        Returns:
            str: Such as ``2 add, 1 disable, 4 unchanged, 1 waiting``.

        Raises:
            None
        """
        counts = [(sum(c.step is step for c in self.changes), step.value) for step in Step]
        counts += [(self.unchanged, "unchanged"), (len(self.waiting), "waiting")]
        said = ", ".join(f"{n} {what}" for n, what in counts if n)
        return said if self.changes else ", ".join(filter(None, ("no changes", said)))


def key_text(key: UUID | None) -> str:
    """Write a key in hirdir for a message or a list.

    Args:
        key: The key, if any.

    Returns:
        str: Its text, or ``-``.

    Raises:
        None
    """
    return "-" if key is None else str(key)
