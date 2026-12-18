"""Add many devices from one list of names and addresses, and the fields they share (E.45).

The web's bulk add sends lines of a name and a poll address, and one set of
shared fields: site, credential, tags, groups, comment, state, interval and
reachability. Each line becomes the ``[[devices]]`` table that a CSV import
row gives, with the shared fields added, and goes through the same parser and
the same plan as ``vakr inventory import`` (``import_plan``, ``import_apply``,
E.38). So both take one set of rules. A bulk add only creates: a name already
in use is a problem on its line, never an update (E.45 #28). The whole list is
added or none of it, with one audit event for each device and one for the list
(SEC-018). A problem with a shared field is reported once, under that field,
not on every line (E.45 #29).

Dependencies:
    vakr.inventory.import_plan, import_apply: The checks and the write.
    vakr.inventory.parse_devices: The table parser of a file or CSV row.

Safety:
    Bounded: 1 to ``MAX_BATCH_DEVICES`` lines. Names a credential, never a secret
    (SEC-001). Synchronous: the API calls it in a worker thread.

Example:
    >>> found = [Issue("devices[1].site", "no site"), Issue("devices[0].site", "no site")]
    >>> [str(i) for i in _folded(found)]
    ['site: no site']
"""

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, new_id
from vakr.inventory.edits.device_bulk import MAX_BULK_DEVICES
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.import_apply import apply_import
from vakr.inventory.import_plan import import_snapshot, plan_import
from vakr.inventory.model import InventoryFile
from vakr.inventory.parse_devices import parse_device
from vakr.inventory.upstream import Upstream, require_own_add
from vakr.inventory.validate import Checks
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

SOURCE = "bulk add"
"""The name of a bulk add in its messages and its audit event."""
MAX_BATCH_DEVICES = MAX_BULK_DEVICES
"""Devices one bulk add may hold, as many as one bulk change (E.37, E.45 #30)."""
SHARED_KEYS = frozenset({"site", "credential", "tags", "groups", "comment", "admin_state",
                         "interval", "reachability"})  # fmt: skip
"""The ``[[devices]]`` keys that a bulk add gives every device alike."""
_LINE = re.compile(r"devices\[(\d+)\]\.(.+)")

type Line = tuple[str, str]
"""A device's name and poll address."""


@dataclass(frozen=True, slots=True)
class Batch:
    """What a bulk add would do, or did.

    Attributes:
        ids: The UUID of each line's device, in line order; empty for a check.
        problems: Every problem, at ``devices[n].<key>`` or a shared key; any one
            refuses the whole list.
        warnings: Advice that does not block.
    """

    ids: tuple[UUID, ...] = ()
    problems: tuple[Issue, ...] = ()
    warnings: tuple[Issue, ...] = ()


def _folded(issues: Iterable[Issue]) -> tuple[Issue, ...]:
    """Report a shared field's issue once under the field, and sort the rest by line.

    Args:
        issues: Issues at ``devices[n].<key>``, a key, or the whole list.

    Returns:
        tuple[Issue, ...]: Each issue once: the shared ones first, then by line.

    Raises:
        None
    """
    found: dict[Issue, int] = {}
    for issue in issues:
        at = _LINE.fullmatch(issue.path)
        if at and at[2] in SHARED_KEYS:
            found.setdefault(Issue(at[2], issue.reason), -1)
        else:
            found.setdefault(issue, int(at[1]) if at else -1)
    return tuple(sorted(found, key=lambda i: found[i]))


def _file(lines: Sequence[Line], shared: Mapping[str, Any], problems: list[Issue]) -> InventoryFile:
    """Turn each line into the device entry a CSV import row gives, with a new UUID.

    Args:
        lines: Names and addresses.
        shared: The keys every device takes.
        problems: Each line's field problems are appended here.

    Returns:
        InventoryFile: The lines without a field problem, at ``devices[n]``.

    Raises:
        ValidationError: Fewer than 1 or more than ``MAX_BATCH_DEVICES`` lines (422).
    """
    if not 1 <= len(lines) <= MAX_BATCH_DEVICES:
        raise ValidationError(f"name 1 to {MAX_BATCH_DEVICES} devices", field="devices")
    table = {k: v for k, v in shared.items() if k in SHARED_KEYS}
    found = []
    for n, (name, address) in enumerate(lines):
        entry = parse_device({**table, "name": name, "address": address}, f"devices[{n}]", problems)
        if entry is not None:
            found.append(replace(entry, uuid=new_id(DeviceId)))
    return InventoryFile(SOURCE, devices=tuple(found))


class DeviceBatch:
    """Checks and adds a list of devices, all or none."""

    def __init__(
        self, metadata: MetadataUnitOfWorkFactory, clock: Clock, checks: Callable[[], Checks],
        upstream: Upstream | None = None,
    ) -> None:  # fmt: skip
        """Bind the batch to the stores.

        Args:
            metadata: Opens metadata units of work.
            clock: Time source for the records and the audit events.
            checks: Returns credential names and target guardrails when called.
            upstream: The inventory source, if there is one (E.43).

        Returns:
            None

        Raises:
            None
        """
        self._metadata = metadata
        self._clock = clock
        self._checks = checks
        self._upstream = upstream

    def check(self, lines: Sequence[Line], shared: Mapping[str, Any]) -> Batch:
        """Say what adding the list would do, and every problem, without a write.

        Args:
            lines: Names and addresses.
            shared: The keys every device takes.

        Returns:
            Batch: The problems and warnings; no IDs.

        Raises:
            AddedElsewhereError: hirdir adds the devices (409 ``refused``).
            ValidationError: Too few or too many lines (422).
            StorageError: If the metadata store fails.
        """
        require_own_add(self._upstream, "device")
        problems: list[Issue] = []
        imp = _file(lines, shared, problems)
        if failed := {m[2] for i in problems
                      if (m := _LINE.fullmatch(i.path)) and m[2] in SHARED_KEYS}:  # fmt: skip
            # Every line failed with the field: check the lines without it too (E.45 #29).
            imp = _file(lines, {k: v for k, v in shared.items() if k not in failed}, [])
        with self._metadata() as uow:
            snapshot = import_snapshot(uow, imp)
        try:
            _, findings = plan_import(imp, snapshot, self._checks(), creates_only=True)
        except InventoryError as exc:
            return Batch(problems=_folded([*problems, *exc.issues]))
        return Batch(problems=_folded(problems), warnings=_folded(findings.warnings))

    def add(self, lines: Sequence[Line], shared: Mapping[str, Any], *, actor: str,
            request_id: str | None = None) -> Batch:  # fmt: skip
        """Add every device of the list in one unit of work, or none of them.

        Args:
            lines: Names and addresses.
            shared: The keys every device takes.
            actor: Who adds them (SEC-018).
            request_id: The API request, if any (AUDIT-001).

        Returns:
            Batch: The new devices' IDs in line order, and the warnings.

        Raises:
            AddedElsewhereError: hirdir adds the devices (409 ``refused``).
            InventoryError: Every problem of the list (422); nothing is written.
            ValidationError: Too few or too many lines (422).
            StorageError: If the metadata store fails; nothing is written.
        """
        problems: list[Issue] = []
        imp = _file(lines, shared, problems)
        if problems:  # list every line's problems, as a check does
            raise InventoryError(SOURCE, self.check(lines, shared).problems)
        require_own_add(self._upstream, "device")
        try:
            _, findings = apply_import(self._metadata, imp, self._checks(), actor, self._clock,
                                       creates_only=True, request_id=request_id)  # fmt: skip
        except InventoryError as exc:
            raise InventoryError(SOURCE, _folded(exc.issues)) from None
        ids = tuple(d.uuid for d in imp.devices if d.uuid is not None)
        return Batch(ids, warnings=_folded(findings.warnings))
