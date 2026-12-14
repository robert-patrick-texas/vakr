"""Refuse an edit of a file-managed record, naming the file and each field (META-008, CONF-008).

A record ``inventory.toml`` manages changes only by editing the file and
running ``vakr inventory apply``; an edit through the web UI, API, or CLI
would be undone by the next apply, so it is refused, never applied
silently. The refusal is an ``OwnershipError`` (409 ``managed_by_file`` in
the API) whose message names the managing file and the command to run,
and which lists every field the edit would have changed, so the web UI can
say so beside each one. For a field that hirdir decides, the message links to
the record there (META-020).

Dependencies:
    vakr.domain: Ownership and the error.
    vakr.inventory.upstream: Where a record is in hirdir.

Safety:
    Messages name records and files only.

Example:
    >>> from vakr.inventory.model import FILE_OWNER
    >>> err = FileManagedError("device", "edge1", FILE_OWNER, ("address",))
    >>> err.fields, err.source
    (('address',), 'inventory.toml')
"""

from collections.abc import Sequence
from typing import Any

from vakr.domain.enums import ManagedByKind
from vakr.domain.errors import OwnershipError
from vakr.domain.interfaces import Interface
from vakr.domain.ownership import API_MANAGED, ManagedBy
from vakr.domain.source import HIRDIR
from vakr.inventory.decided import closed, closed_circuit
from vakr.inventory.edits.fields import changed_field
from vakr.inventory.upstream import Upstream, way_out


class FileManagedError(OwnershipError):
    """An edit would change fields of a record a configuration file manages.

    Attributes:
        fields: The fields the edit would have changed, as the edit names them.
        source: The managing file or source, such as ``inventory.toml`` or ``hirdir``.
    """

    def __init__(self, entity: str, name: str, owner: ManagedBy, fields: Sequence[str],
                 advice: str = "so change it there") -> None:  # fmt: skip
        """Build the refusal.

        Args:
            entity: ``device`` or ``interface``.
            name: The record as operators name it, such as ``edge1 Gi0/0/0``.
            owner: The managing source.
            fields: The fields the edit would have changed.
            advice: What a person does where hirdir decides (``upstream.way_out``).

        Returns:
            None

        Raises:
            None
        """
        super().__init__(entity, name, owner=str(owner), writer=str(API_MANAGED))
        self.fields = tuple(fields)
        self.source = owner.label
        if owner.is_source:
            what = "its circuit" if entity == "interface" else "what this would change"
            self.args = (f"{entity} {name}: {self.source} decides {what}, {advice} (META-020)",)
            return
        where = "its [[interface_annotations]] entry" if entity == "interface" else "it"
        self.args = (f"{entity} {name} is managed by {owner.source}: change {where} there and "
                     "run `vakr inventory apply` (META-008)",)  # fmt: skip


def require_api_owner(entity: str, record: Any, fields: Sequence[str], upstream: Upstream | None,
                      name: str | None = None) -> None:  # fmt: skip
    """Refuse when the edit would change a field that the record's owner decides.

    A file decides every field, and a source those of E.43 (META-020).

    Args:
        entity: ``region``, ``site``, ``device`` or ``interface``.
        record: The stored record.
        fields: The fields the edit would change; empty changes nothing.
        upstream: The inventory source, if there is one.
        name: The record as operators name it, where that is not its ``name``.

    Returns:
        None

    Raises:
        FileManagedError: If a file or a source decides one of them.
    """
    if refused := closed(entity, record.managed_by, fields):
        raise FileManagedError(entity, name or record.name, record.managed_by, refused,
                               way_out(upstream, record))  # fmt: skip


def require_open_circuit(name: str, iface: Interface, details: Sequence[str],
                         upstream: Upstream | None) -> None:  # fmt: skip
    """Refuse an edit that would change a circuit that hirdir decides (META-020, E.43).

    Args:
        name: The interface as operators name it.
        iface: The stored interface.
        details: The change lines of the edit.
        upstream: The inventory source, if there is one.

    Returns:
        None

    Raises:
        FileManagedError: Naming each field of the circuit that would change.
    """
    if refused := closed_circuit(iface.annotation, [changed_field(d) for d in details]):
        raise FileManagedError("interface", name, HIRDIR, refused, way_out(upstream, iface))


def owner_text(owner: ManagedBy) -> str:
    """Describe an owner in operator words.

    Args:
        owner: The owning source.

    Returns:
        str: ``API-managed`` or ``managed by inventory.toml``.

    Raises:
        None
    """
    return "API-managed" if owner.kind is ManagedByKind.API else f"managed by {owner.label}"
