"""The deterministic dry run of ``vakr inventory import`` (META-010, CFG-010, E.38).

An import is a change set of API-managed records, not a second file
source (E.38 decision 1). Against what is stored, each row:

- **creates** a region, site or device no stored record matches (by ``uuid``
  when given, else by name; ``placing_match``), owned ``api:import``; a supplied UUID becomes the
  record's identity (META-001);
- **updates** an API-managed record, changing only the fields the row
  gives (a CSV column left out, a TOML key left out);
- is **unchanged** when those fields already match, whoever owns it;
- is a **conflict** when it would change a record ``inventory.toml`` owns,
  states another owner than storage, or collides by name, UUID, or address;
  and, with an inventory source, when it would create a record (META-020).

Nothing the file leaves out is disabled, released, or touched. Every
problem is listed at its row and column, and any one refuses the whole
import. Changes come in a fixed order (regions and sites by path, then devices
and interfaces by name), so the same file and storage always give byte-identical output, and
an applied import plans as no changes the second time (CFG-011).

Dependencies:
    vakr.inventory.import_checks, import_interfaces: Row checks; annotations.
    vakr.inventory.ownership, plan, validate: Matching, diffs, file checks.

Safety:
    Pure: the plan is computed from a snapshot.

Example:
    >>> from vakr.inventory.snapshot import EMPTY
    >>> plan_import(InventoryFile("d.csv"), EMPTY, Checks())[0].summary
    'no changes'
"""

from collections.abc import Collection
from uuid import UUID

from vakr.domain.inventory import Device
from vakr.domain.source import stricter
from vakr.inventory.csv_codec import locate
from vakr.inventory.decided import changed_labels, closed
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.import_checks import (
    LABEL_KEY,
    Scope,
    device_facts,
    file_conflict,
    owner_problem,
    patch,
)
from vakr.inventory.import_interfaces import annotation_changes
from vakr.inventory.model import IMPORT_OWNER, DeviceEntry, InventoryFile
from vakr.inventory.ownership import locate_device
from vakr.inventory.placing import Placed, place
from vakr.inventory.plan import device_pairs, region_changes, site_changes
from vakr.inventory.plan_model import Action, Change, InventoryPlan, diff
from vakr.inventory.snapshot import Snapshot, load_snapshot
from vakr.inventory.upstream import added_there
from vakr.inventory.validate import Checks, Findings, unique_problems
from vakr.ports.metadata import MetadataUnitOfWork


def _places(scope: Scope) -> tuple[list[Change], int]:
    """Plan region and site rows (TOML imports only; a CSV holds devices or annotations).

    Args:
        scope: The import.

    Returns:
        tuple[list[Change], int]: Changes in apply order and the unchanged count.

    Raises:
        None
    """
    regions, same_regions = region_changes(scope.imp.regions, scope.placed)
    sites, same_sites = site_changes(scope.imp.sites, scope.placed)
    spots = scope.placed.regions | scope.placed.sites
    for change in (*regions, *sites):
        entry = change.entry
        stored = spots[entry.at].stored if entry else None
        fields = [d.split(":", 1)[0].removesuffix(" changed") for d in change.details]
        if entry and stored and (shut := closed(change.kind, stored.managed_by, fields)):
            why = file_conflict(change.kind, stored.id, stored.managed_by, "change it")
            scope.problem(f"{entry.at}.{shut[0]}", why)
    return [*regions, *sites], same_regions + same_sites


def _devices(scope: Scope) -> tuple[list[Change], int]:
    """Plan device rows: create, update, unchanged, or conflict.

    Args:
        scope: The import.

    Returns:
        tuple[list[Change], int]: Changes by name and the unchanged count.

    Raises:
        None
    """
    changes, same, seen = [], 0, {}
    for d in sorted(scope.imp.devices, key=lambda e: e.name):
        if scope.creates_only and scope.snapshot.device_named(d.name) is not None:
            scope.problem(f"{d.at}.name", "already in use; names are unique, retired devices too")
            continue
        stored, conflict = locate_device(d, scope.snapshot.device_named)
        if conflict:
            scope.problem(f"{d.at}.{'uuid' if d.uuid else 'name'}", conflict)
            continue
        scope.targets[d.name] = stored
        device_facts(scope, d, stored)
        if why := owner_problem(d, None if stored is None else stored.managed_by, "device"):
            scope.problem(f"{d.at}.managed_by", why)
        elif stored is None:
            site = scope.placed.worded(d, None).site
            where = d.address + (f" at site {site}" if d.site else "")
            changes.append(Change(Action.CREATE, "device", d.name, None, (where,), d))
        elif (other := seen.setdefault(stored.id, d.at)) != d.at:
            scope.problem(
                f"{d.at}.{'uuid' if d.uuid else 'name'}", f"names the same device as {other}"
            )
        elif changed := patch(
            device_pairs(read := scope.placed.worded(d, stored), stored), read.given
        ):
            owner = stored.managed_by
            if shut := closed("device", owner, changed_labels(owner, changed)):
                why = file_conflict("device", stored.id, stored.managed_by, "change it")
                scope.problem(f"{d.at}.{LABEL_KEY.get(shut[0], shut[0])}", why)
            else:
                changes.append(Change(Action.UPDATE, "device", d.name, stored.id, diff(changed), d))
                still_stopped(scope, d, stored.device)
        else:
            same += 1
    return changes, same


def still_stopped(scope: Scope, d: DeviceEntry, device: Device) -> None:
    """Advise when a row sets a state that hirdir's stricter one outweighs (META-021).

    Args:
        scope: The import.
        d: The row.
        device: The stored device.

    Returns:
        None

    Raises:
        None
    """
    counts = stricter(d.admin_state, device.from_source.admin_state)
    if "admin_state" in d.given and counts is not d.admin_state:
        why = f"saved, but the device stays {counts.value}, as {device.managed_by.label} says"
        scope.warnings.append(Issue(f"{d.at}.admin_state", why))


def plan_import(
    imp: InventoryFile, snapshot: Snapshot, checks: Checks, placed: Placed | None = None,
    *, creates_only: bool = False,
) -> tuple[InventoryPlan, Findings]:  # fmt: skip
    """Validate an import against storage and compute what it would change.

    Args:
        imp: The parsed import file.
        snapshot: Stored records, from ``import_snapshot``.
        checks: Credential names and target guardrails.
        placed: The import laid over the snapshot, when the caller has it.
        creates_only: Refuse a device row whose name is in use (a bulk add, E.45 #28).

    Returns:
        tuple[InventoryPlan, Findings]: The plan and its warnings.

    Raises:
        InventoryError: Listing every problem at its row and column; the
            import must not be applied.
    """
    placed = placed or place(imp, snapshot, IMPORT_OWNER)
    scope = Scope(imp, snapshot, checks, placed, creates_only=creates_only)
    unique_problems(imp, scope.problems)
    scope.problems += [p for p in placed.problems if p.path not in scope.sites]
    scope.warnings += placed.warnings
    places, same_places = _places(scope)
    devices, same_devices = _devices(scope)
    for change in (*places, *devices):
        made = change.entry if change.action is Action.CREATE else None
        if made and (why := added_there(checks.upstream, change.kind)):
            scope.problem(f"{made.at}.name", why)
    interfaces, waiting, same_ifaces = annotation_changes(scope)
    if checks.credentials is None and any(d.credential for d in imp.devices):
        scope.problems.append(
            Issue("", f"credential names not checked: {checks.credentials_problem}")
        )
    if scope.problems:
        raise InventoryError(imp.source, locate(scope.problems))
    plan = InventoryPlan(imp.source, (*places, *devices, *interfaces), waiting,
                         same_places + same_devices + same_ifaces)  # fmt: skip
    return plan, Findings((), tuple(locate(scope.warnings)))


def _renamed(imp: InventoryFile) -> Collection[UUID]:
    """Devices a row names by UUID under a name annotation rows use.

    Args:
        imp: The import.

    Returns:
        Collection[UUID]: Their UUIDs, whose interfaces must be read too.

    Raises:
        None
    """
    annotated = {a.device for a in imp.annotations}
    return {d.uuid for d in imp.devices if d.uuid is not None and d.name in annotated}


def import_snapshot(uow: MetadataUnitOfWork, imp: InventoryFile) -> Snapshot:
    """Read what an import is planned against, in one unit of work.

    Args:
        uow: The open unit of work.
        imp: The import.

    Returns:
        Snapshot: Every region, site and device, and the interfaces of every device
        an annotation row names.

    Raises:
        StorageError: If the store fails or a list exceeds its bound.
    """
    return load_snapshot(uow, imp, _renamed(imp))
