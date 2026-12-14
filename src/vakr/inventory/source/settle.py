"""No two records with one name, code or address: who gives way and who waits (E.43 #17, #18).

vakr's names are unique, and hirdir's are not. Twins in the bundle wait before
this (``twins``). What is left is a record that takes a key which another one in
vakr has and keeps. After each kind of record is worked out, the records as the
plan would leave them are compared:

- the record for which the key is new waits. It then keeps the key that it has
  in vakr, which may stop another one, so its keys are compared again;
- at the end, a record of hirdir's that the bundle doesn't hold any more gives its
  key to the one that takes it: the end of its ID goes behind its name, and its
  code goes. A device does so only when vakr doesn't poll it.

Dependencies:
    vakr.domain.region_tree: Loops, and the depth of regions.
    vakr.inventory.source.draft: The plan in the making.

Safety:
    Pure. It ends: each step lets one more record wait, and none ever stops waiting.

Example:
    >>> aside("exa-rtr-01", UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f001001"))
    'exa-rtr-01-3d4e5f001001'
"""

from collections import defaultdict, deque
from collections.abc import Hashable
from dataclasses import replace
from typing import Any
from uuid import UUID

from vakr.domain.enums import AdminState
from vakr.domain.inventory import Device, Site
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import MAX_NAME_LENGTH, Region, fold_case
from vakr.domain.source import HIRDIR
from vakr.inventory.source.draft import Draft

POLLED = frozenset({AdminState.ENABLED, AdminState.MAINTENANCE})


def keys_of(record: Region | Site | Device | None) -> dict[Hashable, str]:
    """List what no other record may have, as storage and the guardrails compare it.

    Args:
        record: The record, or ``None``.

    Returns:
        dict[Hashable, str]: The field behind each key: ``name``, ``code`` or ``address``.

    Raises:
        None
    """
    if record is None:
        return {}
    if isinstance(record, Region):
        return {("name", record.parent_id, fold_case(record.name)): "name"}
    if isinstance(record, Site):
        code: dict[Hashable, str] = (
            {("code", fold_case(record.code)): "code"} if record.code else {}
        )
        return {("name", record.region_id, record.name): "name"} | code
    keys: dict[Hashable, str] = {("name", record.name): "name"}
    if record.admin_state in POLLED:  # two devices may have one address while one is stopped
        keys["address", record.poll_address.lower()] = "address"
    return keys


def aside(name: str, key: UUID) -> str:
    """Return a name that no other record has, for one that gives its name up.

    Args:
        name: The record's name.
        key: Its ID.

    Returns:
        str: The name and the end of the ID.

    Raises:
        None
    """
    return f"{name[: MAX_NAME_LENGTH - 13]}-{key.hex[-12:]}"


def settle(draft: Draft, kind: str) -> None:
    """Compare the records of one kind until each key is one record's.

    Args:
        draft: The plan in the making.
        kind: ``region``, ``site`` or ``device``.

    Returns:
        None

    Raises:
        None
    """
    while _misplaced(draft, kind) or _clashes(draft, kind):
        pass
    _give_way(draft, kind)


def _clashes(draft: Draft, kind: str) -> bool:
    """Let each record wait that would take a key from one that keeps it.

    Args:
        draft: The plan in the making.
        kind: The kind of record.

    Returns:
        bool: Whether one waits now that did not before.

    Raises:
        None
    """
    held, wanted, changed = draft.held(kind), draft.wanted[kind], False
    holders: defaultdict[Hashable, dict[UUID, Any]] = defaultdict(dict)
    for record in draft.final(kind).values():
        if not _gives_way(draft, kind, record):
            for key in keys_of(record):
                holders[key][record.id] = record
    queue = deque(holders)
    while queue:
        key = queue.popleft()
        found = list(holders[key].values()) if len(holders[key]) > 1 else []
        for record in found:
            if record.id not in wanted or key in keys_of(held.get(record.id)):
                continue  # it has the key in vakr, or stays as it is
            for old in keys_of(record):
                del holders[old][record.id]
            draft.take_back(kind, record.id, _why(draft, kind, record, found, key))
            now = wanted.get(record.id) or held.get(record.id)
            for old in keys_of(now):
                holders[old][record.id] = now
                queue.append(old)
            changed = True
    return changed


def _gives_way(draft: Draft, kind: str, record: Any) -> bool:
    """Tell whether a record gives its name and code to one that hirdir has in use.

    Args:
        draft: The plan in the making.
        kind: The kind of record.
        record: The record as the plan would leave it.

    Returns:
        bool: ``True`` for a record of hirdir's that the bundle doesn't hold in use; for a
        device only where vakr doesn't poll it.

    Raises:
        None
    """
    if record.managed_by != HIRDIR or record.id in draft.spoken:
        return False
    return kind != "device" or record.admin_state not in POLLED


def _give_way(draft: Draft, kind: str) -> None:
    """Take the name and the code off each record that gives them to another one.

    Args:
        draft: The plan in the making, its clashes settled.
        kind: The kind of record.

    Returns:
        None

    Raises:
        None
    """
    final = list(draft.final(kind).values())
    giving = [r for r in final if _gives_way(draft, kind, r)]
    ids = {r.id for r in giving}
    taken = {key for r in final if r.id not in ids for key in keys_of(r)}
    for record in giving:
        lost = {field for key, field in keys_of(record).items() if key in taken}
        new = {"name": aside(record.name, record.id)} if "name" in lost else {}
        if lost:
            fields: dict[str, Any] = {**new, **({"code": None} if "code" in lost else {})}
            draft.wanted[kind][record.id] = replace(record, **fields)


def _why(draft: Draft, kind: str, record: Any, found: list[Any], key: Hashable) -> str:
    """Word why a record waits for a key.

    Args:
        draft: The plan in the making.
        kind: The kind of record.
        record: The record that waits.
        found: Every record that would have the key.
        key: What they share.

    Returns:
        str: The reason, with the other one by name, and what a person can do.

    Raises:
        None
    """
    field = keys_of(record)[key]
    value = record.poll_address if field == "address" else getattr(record, field)
    other = next(r for r in found if r.id != record.id)
    has = f"{kind} {other.name!r} has the {field} {value!r}"
    if other.managed_by != HIRDIR:
        if record.id in draft.held(kind):
            return f"vakr's own {has}; change one of the two"
        hid = str(record.hid)
        return (f"vakr's own {has}. If they are the same, say so with `vakr inventory match {hid} "
                f"NAME`; else change one of the two")  # fmt: skip
    if other.id in draft.spoken:
        return f"the {has} in vakr, and keeps it for now ({other.hid}); settle that one first"
    return (f"the {has}. vakr polls it still, although hirdir doesn't give it to vakr any more; "
            "disable it in vakr, and this one takes it over")  # fmt: skip


def _misplaced(draft: Draft, kind: str) -> bool:
    """Let each region wait whose place is not there, or would be a loop or too deep.

    Args:
        draft: The plan in the making.
        kind: The kind of record; only regions are inside one another.

    Returns:
        bool: Whether one waits now that did not before.

    Raises:
        None
    """
    if kind != "region":
        return False
    final = draft.final(kind)
    tree, wrong = RegionTree(final.values()), dict[UUID, str]()
    for record in draft.wanted[kind].values():
        if record.parent_id is not None and record.parent_id not in final:
            wrong[record.id] = "the region that it is in waits"
        elif why := next((w for field, w in tree.problems(record.id) if field == "parent"), None):
            wrong[record.id] = why
    for key, why in wrong.items():
        draft.take_back(kind, key, why)
    return bool(wrong)
