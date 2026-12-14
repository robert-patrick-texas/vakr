"""A plan while it is worked out: what vakr should hold, and what waits (META-018, E.43).

Each record of the bundle becomes the record that vakr should store, or it
waits with a reason. The next kind of record builds on the one before it: a
site needs its region, a device its site, a circuit its device. So a draft
remembers where each key of hirdir's went.

Dependencies:
    vakr.domain: The records, which check themselves.
    vakr.inventory.source.records, stored, plan_model: Both sides, and the result.

Safety:
    Pure. A value that breaks a rule of vakr's holds its own record back and no other.

Example:
    >>> from vakr.inventory.source.stored import Stored
    >>> draft = Draft(Bundle("hirdir", "1", datetime(2026, 12, 13)), Stored(), Terms())
    >>> draft.place("site", None) is None
    True
"""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any
from uuid import NIL, UUID

from vakr.domain.errors import ValidationError
from vakr.domain.inventory import Device, Site
from vakr.domain.regions import Region
from vakr.domain.source import HIRDIR
from vakr.inventory.source.matches import Matches
from vakr.inventory.source.plan_model import SourceNote, SourceWaiting
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.stored import Stored
from vakr.inventory.source.terms import Terms

KINDS = ("region", "site", "device", "interface")


class Draft:
    """One plan in the making.

    Attributes:
        bundle: What hirdir says.
        stored: What vakr has.
        terms: What the configuration says.
        wanted: The records that vakr should hold, by kind and ID, those that agree included.
        ended: The IDs of the records that this bundle ends.
        frozen: The IDs of the devices on which each circuit stays as it is: one that
            ended, or whose record in the bundle vakr can't read.
        spoken: The IDs of the records of vakr's that the bundle holds in use, also where
            the one in the bundle waits. They give no name away.
        matches: The first matches, for a person to confirm.
        waiting: What waits, by kind and key.
        notes: What a person should know.
    """

    def __init__(self, bundle: Bundle, stored: Stored, terms: Terms) -> None:
        """Start with nothing wanted.

        Args:
            bundle: What hirdir says; it passed ``bundle.check_pull``.
            stored: What vakr has.
            terms: What the configuration says.

        Returns:
            None

        Raises:
            None
        """
        self.bundle, self.stored, self.terms = bundle, stored, terms
        self.wanted: dict[str, dict[UUID, Any]] = {kind: {} for kind in KINDS}
        self.ended: set[UUID] = set()
        self.frozen: set[UUID] = set()
        self.spoken: set[UUID] = set()
        self.matches = Matches()
        self.waiting: dict[tuple[str, str], SourceWaiting] = {}
        self.notes: list[SourceNote] = []
        self._placed: dict[tuple[str, str], UUID] = {}
        self._label: dict[UUID, tuple[str, str]] = {}
        self._stopped: dict[UUID, Any] = {}

    def held(self, kind: str) -> Mapping[UUID, Any]:
        """Return the stored records of one kind.

        Args:
            kind: ``region``, ``site`` or ``device``.

        Returns:
            Mapping[UUID, Any]: The records by ID.

        Raises:
            None
        """
        return {"region": self.stored.regions, "site": self.stored.sites,
                "device": self.stored.devices}[kind]  # fmt: skip

    def free(self, kind: str) -> list[Any]:
        """List the stored records that a person can still match, once the bundle's are spoken of.

        Args:
            kind: ``region``, ``site`` or ``device``.

        Returns:
            list[Any]: vakr's own without a key, and those that vakr adopted and whose key the
            bundle doesn't hold in use: hirdir may have made the record again meanwhile.

        Raises:
            None
        """
        held = self.held(kind).values()
        return [r for r in held if not r.hid or not (r.managed_by == HIRDIR or r.id in self.spoken)]

    def final(self, kind: str) -> dict[UUID, Any]:
        """Return the records of one kind as the plan would leave them.

        Args:
            kind: ``region``, ``site`` or ``device``.

        Returns:
            dict[UUID, Any]: The records by ID.

        Raises:
            None
        """
        return {**self.held(kind), **self.wanted[kind]}

    def place(self, kind: str, hid: str | None) -> UUID | None:
        """Say which record of vakr's a key of hirdir's names.

        Args:
            kind: The kind of record.
            hid: The key, or ``None``.

        Returns:
            UUID | None: The record's ID; ``None`` when vakr won't have it, or has it as a
            retired region or site, where nothing new may go (E.37, E.41 #8).

        Raises:
            None
        """
        key = None if hid is None else self._placed.get((kind, hid))
        if key is None or kind == "device":
            return key
        record = self.wanted[kind].get(key) or self.held(kind)[key]
        return None if record.retired else key

    def speak_of(self, kind: str, hid: str, record: Region | Site | Device,
                 stopped: Device | None = None) -> None:  # fmt: skip
        """Say that the bundle holds a stored record in use, before it is worked out.

        Args:
            kind: The kind of record.
            hid: Its key in the bundle, which may be a new one.
            record: The stored record.
            stopped: The device as it is when it waits and hirdir stops it: that goes
                through in any case.

        Returns:
            None

        Raises:
            None
        """
        self.spoken.add(record.id)
        self._placed[kind, hid] = record.id
        if stopped is not None:
            self._stopped[record.id] = stopped

    def want(self, kind: str, hid: str, label: str, base: Region | Site | Device,
             fields: Mapping[str, object]) -> None:  # fmt: skip
        """Ask for a record as hirdir has it, or let it wait when vakr can't hold it so.

        Args:
            kind: The kind of record.
            hid: Its key in hirdir.
            label: The record as hirdir names it.
            base: The stored record, or a new one.
            fields: The fields that hirdir decides.

        Returns:
            None

        Raises:
            None
        """
        try:
            # vakr's own again after `adopt`: its key says that hirdir has it back (E.43 #33).
            record: Any = replace(base, **{**fields, "managed_by": HIRDIR})
        except ValidationError as exc:
            self.wait(kind, hid, label, f"vakr can't store it: {exc}")
            return
        self.wanted[kind][record.id] = record
        self._placed[kind, hid] = record.id
        self._label[record.id] = (hid, label)
        self.spoken.add(record.id)

    def wait(self, kind: str, hid: str, name: str, reason: str, *, at: str = "",
             choice: bool = False) -> None:  # fmt: skip
        """Let a record of the bundle wait. The first reason stands.

        A stored one stays as it is, but for a stop from hirdir.

        Args:
            kind: The kind of record.
            hid: Its key in hirdir.
            name: The record as hirdir names it.
            reason: Why, and what a person does about it.
            at: The place, for a circuit, which may wait on one device and not on another.
            choice: A person says which of vakr's records it is.

        Returns:
            None

        Raises:
            None
        """
        self.waiting.setdefault((kind, hid + at), SourceWaiting(kind, name, hid, reason, choice))
        if (stopped := self._stopped.get(self._placed.get((kind, hid), NIL))) is not None:
            self.wanted[kind][stopped.id] = stopped

    def take_back(self, kind: str, key: UUID, reason: str) -> None:
        """Let a wanted record wait after all, so that it stays as it is stored.

        Args:
            kind: The kind of record.
            key: vakr's ID of it.
            reason: Why.

        Returns:
            None

        Raises:
            KeyError: If the record was not wanted.
        """
        del self.wanted[kind][key]
        hid, name = self._label[key]
        if key not in self.held(kind):
            del self._placed[kind, hid]
        self.wait(kind, hid, name, reason)

    def end(self, kind: str, record: Any, hid: str | None = None, **fields: object) -> None:
        """End a stored record as hirdir does. Nothing can hold this back.

        Args:
            kind: The kind of record.
            record: The record as the plan has it so far.
            hid: Its key, if the bundle still holds it; its circuits stay on it then.
            **fields: What ends it, such as ``retired=True``.

        Returns:
            None

        Raises:
            None
        """
        self.wanted[kind][record.id] = replace(record, **fields)
        self.ended.add(record.id)
        if hid is not None:
            self.freeze(kind, hid, record)

    def freeze(self, kind: str, hid: str, record: Any) -> None:
        """Leave a stored record as it is, with the circuits that are on it.

        Args:
            kind: The kind of record.
            hid: Its key in the bundle.
            record: The stored record.

        Returns:
            None

        Raises:
            None
        """
        self._placed[kind, hid] = record.id
        self.frozen.add(record.id)

    def note(self, kind: str, name: str, text: str) -> None:
        """Add something that a person should know.

        Args:
            kind: The kind of record.
            name: The record.
            text: What there is to know.

        Returns:
            None

        Raises:
            None
        """
        self.notes.append(SourceNote(kind, name, text))
