"""Propose a first match, or say why a person must choose (META-019, blueprint E.43 #9 to #11).

A match is proposed only where one new record of hirdir's fits one of vakr's
and no other, on both sides. The proposal shows what the two share and what
the next apply would change. ``vakr inventory match --all`` takes the sure ones:
those where vakr has nothing that hirdir says otherwise, but for the name.

Dependencies:
    vakr.inventory.source.draft, matches, twins: The plan in the making.
    vakr.inventory.source.pairs: The fields of both, side by side.

Safety:
    Pure. A proposal changes nothing: vakr goes on with its own record meanwhile.

Example:
    >>> _same_text("Example Alpha", "EXAMPLE alpha")
    ('Example Alpha', 'Example Alpha')
"""

from collections.abc import Sequence
from typing import Any

from vakr.domain.inventory import Device
from vakr.domain.regions import Region
from vakr.inventory.plan_model import diff
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.pairs import Pair, path_of
from vakr.inventory.source.plan_model import SourceProposal
from vakr.inventory.source.records import SourceDevice, SourceRegion, SourceSite
from vakr.inventory.source.stored import in_use
from vakr.inventory.source.twins import others

MAX_LISTED = 5
"""Records of vakr's that one reason names."""


def ask(draft: Draft, kind: str, one: SourceRegion | SourceSite | SourceDevice,
        pairs: Sequence[Pair]) -> None:  # fmt: skip
    """Let a new record wait for a person, with a proposal where the match is unique.

    Args:
        draft: The plan in the making.
        kind: ``region``, ``site`` or ``device``.
        one: The record in hirdir, which fits at least one of vakr's.
        pairs: The fields beside the one of vakr's that it fits first.

    Returns:
        None

    Raises:
        None
    """
    fits, held = draft.matches.fits[kind][one.id], draft.held(kind)
    have = f"vakr may have this {kind} already: "
    key, agrees = next(iter(fits.items()))
    rivals = draft.matches.rivals[key] if len(fits) == 1 else []
    if len(rivals) != 1:
        also = f". Others in hirdir fit it too: {others(one.id, [(r, '') for r in rivals])}"
        listed = [f"{label(held[k])}{_where(draft, held[k])} (the same {what})"
                  for k, what in list(fits.items())[:MAX_LISTED]]  # fmt: skip
        if len(fits) > MAX_LISTED:
            listed.append(f"and {len(fits) - MAX_LISTED} more")
        command = "`vakr inventory match"
        why = (f"{have}{'; '.join(listed)}{also if rivals else ''}. Say which one it is with "
               f"{command} {one.id} NAME`, or that it is none of them with {command} "
               f"--new {one.id}`")  # fmt: skip
        draft.wait(kind, one.id, one.name, why, choice=True)
        return
    record = held[key]
    said = [(field, *_same_text(old, new)) for field, old, new in pairs]
    changes = [p for p in said if p[1] != p[2]]
    sure = not any(old is not None for field, old, _ in changes if field != "name")
    draft.matches.proposals[kind, one.id, ""] = SourceProposal(
        kind, one.name, one.id, record, label(record), agrees, diff(changes), sure
    )
    why = (f"{have}{label(record)} (the same {agrees}). Confirm it with "
           f"`vakr inventory match {one.id}`")  # fmt: skip
    draft.wait(kind, one.id, one.name, why)


def _where(draft: Draft, record: Any) -> str:
    """Tell a region or a site from another one of its name.

    Args:
        draft: The plan in the making.
        record: vakr's record.

    Returns:
        str: Where it is, and the ID that names it alone; empty for a device, whose name does.

    Raises:
        None
    """
    if isinstance(record, Device):
        return ""
    above = record.parent_id if isinstance(record, Region) else record.region_id
    return f", in {path_of(draft, above) or 'no region'}, ID {record.id}"


def _same_text(old: str | None, new: str | None) -> tuple[str | None, str | None]:
    """Take two texts for one where only capitals differ.

    Args:
        old: vakr's text.
        new: hirdir's.

    Returns:
        tuple[str | None, str | None]: Both texts; vakr's twice where they agree.

    Raises:
        None
    """
    same = old is not None and new is not None and old.casefold() == new.casefold()
    return old, (old if same else new)


def label(record: Any) -> str:
    """Name a record of vakr's.

    Args:
        record: A region, a site or a device.

    Returns:
        str: Its name in quotes, and whether it is retired.

    Raises:
        None
    """
    return f"{record.name!r}{'' if in_use(record) else ', retired'}"
