"""Find the match that a person means (META-019, blueprint E.43 #10).

A person names a match by hirdir's key: one that the plan proposes, or any two
records that they pair by hand. A key that has its match already, or that the
bundle doesn't give to vakr, is refused with the reason.

Dependencies:
    vakr.inventory.source.plan_model, stored: The plan, and what vakr has.
    vakr.inventory.places: The texts by which a person names a region or a site.

Safety:
    Reads only. Nothing is guessed: a text that names two records is refused.

Example:
    >>> key_of("0193A8E2-6C1F-7A10-8B2C-000000000001")
    '0193a8e2-6c1f-7a10-8b2c-000000000001'
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from vakr.domain.errors import ValidationError
from vakr.domain.regions import PATH_SEPARATOR
from vakr.inventory.places import load_region_names, load_site_names
from vakr.inventory.source.plan_model import SourcePlan, SourceProposal
from vakr.inventory.source.propose import MAX_LISTED, label
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.stored import Stored, by_hid
from vakr.ports.metadata import MetadataUnitOfWork

UNDO = "`vakr inventory match --undo {}` takes that back"
"""What a person does about a match that is wrong."""


class MatchError(ValueError):
    """The match can't be made; the message says why and what to do."""


@dataclass(frozen=True, slots=True)
class Pick:
    """Which match a person confirms.

    Attributes:
        hid: The key in hirdir, as it was typed.
        name: vakr's record for it, where the two were not proposed.
    """

    hid: str
    name: str | None = None


def may_be_new(plan: SourcePlan, stored: Stored, bundle: Bundle, hid: str) -> str:
    """Check that a person may call a record of hirdir's new (E.43 #10).

    Args:
        plan: The plan as it is now.
        stored: What vakr has.
        bundle: What hirdir says.
        hid: The key in hirdir, as it was typed.

    Returns:
        str: The key as vakr writes it.

    Raises:
        MatchError: If vakr has the record by its key, or the bundle doesn't hold it for vakr.
    """
    if (key := key_of(hid)) not in plan.new:
        raise MatchError(_not_open(stored, bundle, key))
    return key


def key_of(text: str) -> str:
    """Read a key in hirdir.

    Args:
        text: What was typed.

    Returns:
        str: The key as the bundle has it.

    Raises:
        MatchError: If it is no key.
    """
    try:
        return str(UUID(text))
    except ValueError:
        raise MatchError(f"{text!r} is not a key in hirdir; `vakr inventory match` lists the keys "
                         "of the open matches") from None  # fmt: skip


def proposed(plan: SourcePlan, stored: Stored, bundle: Bundle, text: str) -> list[SourceProposal]:
    """Find an open proposal by its key; a circuit may have one at each of its ends.

    Args:
        plan: The plan as it is now.
        stored: What vakr has.
        bundle: What hirdir says.
        text: The key in hirdir, as it was typed.

    Returns:
        list[SourceProposal]: At least one.

    Raises:
        MatchError: If none is open, with what a person can do.
    """
    hid = key_of(text)
    if found := [p for p in plan.proposals if p.hid == hid]:
        return found
    if any(w.hid == hid and w.choice for w in plan.waiting):
        raise MatchError(f"{hid} fits more than one; say which with `vakr inventory match {hid} "
                         f"NAME`, or `--new {hid}`")  # fmt: skip
    if hid in plan.new:
        kind = plan.new[hid]
        raise MatchError(f"no {kind} of vakr's fits {hid} alone; pair it by hand with "
                         f"`vakr inventory match {hid} NAME`, or let it be added")  # fmt: skip
    raise MatchError(_not_open(stored, bundle, hid))


def by_hand(
    uow: MetadataUnitOfWork, plan: SourcePlan, stored: Stored, bundle: Bundle, pick: Pick
) -> SourceProposal:
    """Pair two records that a person names.

    Args:
        uow: The open unit of work.
        plan: The plan as it is now.
        stored: What vakr has.
        bundle: What hirdir says.
        pick: hirdir's key, and the text that names vakr's record.

    Returns:
        SourceProposal: The pair.

    Raises:
        MatchError: If either one can't be had, or has its match already.
    """
    hid = key_of(pick.hid)
    if (kind := plan.new.get(hid)) is None:
        raise MatchError(_not_open(stored, bundle, hid))
    record = _named(uow, stored, kind, pick.name or "")
    if record.id not in plan.free:
        raise MatchError(f"vakr's {kind} {record.name!r} is {record.hid} in hirdir already; "
                         f"{UNDO.format(record.hid)}")  # fmt: skip
    rows: Sequence[Any] = getattr(bundle, f"{kind}s")
    name = next(one.name for one in rows if one.id == hid)
    return SourceProposal(kind, name, hid, record, label(record), "", (), sure=True)


def _named(uow: MetadataUnitOfWork, stored: Stored, kind: str, text: str) -> Any:
    """Find the record of vakr's that a person names.

    Args:
        uow: The open unit of work.
        stored: What vakr has.
        kind: ``region``, ``site`` or ``device``.
        text: A name, or vakr's ID; for a place also its code or its path.

    Returns:
        Any: The record. A retired region or site is found by its ID alone.

    Raises:
        MatchError: If the text names none, or more than one.
    """
    held: dict[Any, Any] = {"region": stored.regions, "site": stored.sites,
                             "device": stored.devices}[kind]  # fmt: skip
    for key, record in held.items():
        if str(key) == text.lower() or (kind == "device" and record.name == text):
            return record
    if kind == "device":
        raise MatchError(f"vakr has no device {text!r}; `vakr inventory list --all` shows them")
    names = load_region_names(uow) if kind == "region" else load_site_names(uow)
    try:
        return held[names.read(text)]
    except ValidationError as exc:
        own = text.rpartition(PATH_SEPARATOR)[2].strip().casefold()
        gone = [str(k) for k, r in held.items() if r.retired and r.name.casefold() == own]
        more = f"; a retired {kind} of that name has the ID {', '.join(gone[:MAX_LISTED])}"
        raise MatchError(f"{exc}{more if gone else ''}") from None


def _not_open(stored: Stored, bundle: Bundle, hid: str) -> str:
    """Say why a key is not open for a match.

    Args:
        stored: What vakr has.
        bundle: What hirdir says.
        hid: The key in hirdir.

    Returns:
        str: The reason.

    Raises:
        None
    """
    known: dict[UUID, Any] = {**by_hid(stored.regions.values()), **by_hid(stored.sites.values()),
                              **by_hid(stored.devices.values())}  # fmt: skip
    if record := known.get(UUID(hid)):
        what = f"{type(record).__name__.lower()} {record.name!r}"
        return f"{hid} is vakr's {what} already; {UNDO.format(hid)}"
    if any(one.id == hid for one in bundle.circuits):
        return (f"the circuit {hid} needs no match: it goes where hirdir has it, and `vakr "
                "inventory plan` says why if it waits")  # fmt: skip
    if any(one.id == hid for one in bundle.devices):
        return (f"hirdir doesn't give the device {hid} to vakr as one to watch, or vakr goes on "
                "with the device that it replaced; see `vakr inventory plan`")  # fmt: skip
    return f"the bundle has no region, site or device {hid} in use; pull again if it is new"
