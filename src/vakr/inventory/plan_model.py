"""Plan records: actions, changes, waiting annotations, and change lines (META-010).

Dependencies:
    dataclasses, enum: Frozen records.

Safety:
    Pure data. A change line never echoes a comment, which may hold
    anything an operator typed.

Example:
    >>> diff([("interval_s", 60, 120), ("comment", "a", "b"), ("site", None, None)])
    ('interval_s: 60 -> 120', 'comment changed')
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from vakr.domain.circuits import RATE_FIELDS, bps_to_mbps
from vakr.inventory.model import AnnotationEntry, DeviceEntry, RegionEntry, SiteEntry

_RATE_KEYS = {field: key for key, field in RATE_FIELDS.items()}


class Action(StrEnum):
    """What applying the plan does to one record."""

    CREATE = "create"
    UPDATE = "update"
    DISABLE = "disable"
    RELEASE = "release"


@dataclass(frozen=True, slots=True)
class Change:
    """One record the plan changes.

    Attributes:
        action: What happens.
        kind: ``region``, ``site``, ``device``, or ``interface``.
        name: Display name; ``device ifname`` for interfaces.
        record_id: The stored record, or ``None`` for a create.
        details: What changes, one item per field.
        entry: The file entry that asks for it; ``None`` for disable and release.
    """

    action: Action
    kind: str
    name: str
    record_id: UUID | None
    details: tuple[str, ...]
    entry: RegionEntry | SiteEntry | DeviceEntry | AnnotationEntry | None = None


@dataclass(frozen=True, slots=True)
class Waiting:
    """An annotation, or a device's choice for a collector, that cannot apply yet.

    Attributes:
        entry: The annotation, or the device; the rest of the device is applied.
        reason: Why, with the command that resolves it when there is one.
        interface_id: The discovered interface, if there is exactly one.
    """

    entry: AnnotationEntry | DeviceEntry
    reason: str
    interface_id: UUID | None = None

    @property
    def device(self) -> str:
        """The name of the device it is about.

        Args:
            None

        Returns:
            str: The name as the entry writes it.

        Raises:
            None
        """
        return self.entry.name if isinstance(self.entry, DeviceEntry) else self.entry.device

    @property
    def ifname(self) -> str | None:
        """The name of the interface it is about.

        Args:
            None

        Returns:
            str | None: The name; ``None`` for a choice for a collector.

        Raises:
            None
        """
        return None if isinstance(self.entry, DeviceEntry) else self.entry.ifname


@dataclass(frozen=True, slots=True)
class InventoryPlan:
    """Everything applying the file would change.

    Attributes:
        source: The file name.
        changes: Changes in apply order.
        waiting: What cannot apply yet: choices for a collector, then annotations, in file order.
        unchanged: Records already matching the file.
    """

    source: str
    changes: tuple[Change, ...] = ()
    waiting: tuple[Waiting, ...] = ()
    unchanged: int = 0

    @property
    def summary(self) -> str:
        """One line counting each action.

        Args:
            None

        Returns:
            str: Such as ``2 create, 1 disable, 4 unchanged``.

        Raises:
            None
        """
        parts = [f"{sum(c.action is a for c in self.changes)} {a.value}" for a in Action
                 if any(c.action is a for c in self.changes)]  # fmt: skip
        if self.unchanged:
            parts.append(f"{self.unchanged} unchanged")
        return ", ".join(parts) if self.changes else "no changes"


def _show(value: object) -> str:
    """Render a field value for a change line.

    Args:
        value: The value.

    Returns:
        str: ``none``, ``[a, b]``, or the value.

    Raises:
        None
    """
    if value is None or value == ():
        return "none"
    if isinstance(value, tuple):
        return "[" + ", ".join(str(v) for v in value) + "]"
    return str(value)


def _as_typed(pair: tuple[str, object, object]) -> tuple[str, object, object]:
    """Word a circuit's stored rate as a person types it: ``down_mbps``, in Mb/s (E.41).

    Args:
        pair: ``(field, stored, wanted)``.

    Returns:
        tuple[str, object, object]: The pair, unchanged for any other field.

    Raises:
        None
    """
    name, *values = pair
    if (key := _RATE_KEYS.get(name)) is None:
        return pair
    old, new = (bps_to_mbps(v) if isinstance(v, int) else None for v in values)
    return key, old, new


def diff(pairs: Sequence[tuple[str, object, object]]) -> tuple[str, ...]:
    """List ``field: old -> new`` for every pair that differs; a circuit's rates in Mb/s.

    Args:
        pairs: ``(field, stored, wanted)`` triples.

    Returns:
        tuple[str, ...]: One item per changed field; comments are not echoed.

    Raises:
        None
    """
    return tuple(
        "comment changed" if name == "comment" else f"{name}: {_show(old)} -> {_show(new)}"
        for name, old, new in map(_as_typed, pairs)
        if old != new
    )
