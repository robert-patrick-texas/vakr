"""How a read of an object set changes the stored values and their history (ADR-038, DISC-008).

Both metadata adapters call these, so the SQLite store and the in-memory one
keep the same rules: which stored values a read leaves alone, which history
entries it writes, and which values keep their first-read time.

Dependencies:
    vakr.domain.ids, set_values: IDs and the stored records.

Safety:
    Pure.

Example:
    >>> from datetime import UTC, datetime
    >>> from uuid import UUID
    >>> from vakr.domain.ids import DeviceId
    >>> at, dev = datetime(2026, 12, 1, tzinfo=UTC), DeviceId(UUID(int=1))
    >>> old = (SetValue(dev, "system", "sys_name", "0", "sw1", at),)
    >>> new = (SetValue(dev, "system", "sys_name", "0", "sw2", at),)
    >>> [(c.old_value, c.new_value) for c in changes(old, new, "discovery", at)]
    [('sw1', 'sw2')]
"""

from collections.abc import Iterable, Sequence
from datetime import datetime

from vakr.domain.errors import ValidationError
from vakr.domain.ids import ValueChangeId, new_id
from vakr.domain.object_sets import MAX_OBJECTS_PER_SET, MAX_ROWS_PER_OBJECT
from vakr.domain.set_values import ReadOutcome, SetRead, SetValue, ValueChange

MAX_VALUES_PER_READ = MAX_OBJECTS_PER_SET * MAX_ROWS_PER_OBJECT
"""Values one read of one set may store: every object at its most rows (E.46)."""


def _key(value: SetValue) -> tuple[str, str, str]:
    """Return the key of a value within its device.

    Args:
        value: A value.

    Returns:
        tuple[str, str, str]: Set, object and row index.

    Raises:
        None
    """
    return value.set_name, value.object_name, value.row_index


def kept_values(stored: Sequence[SetValue], read: SetRead) -> tuple[SetValue, ...]:
    """Return the stored values that a read leaves as they are (DISC-008).

    A failed read keeps every value; otherwise the values of the objects
    that failed to read stay, and the read replaces the rest.

    Args:
        stored: The values stored before the read.
        read: The read.

    Returns:
        tuple[SetValue, ...]: The values that stay.

    Raises:
        None
    """
    if read.outcome is ReadOutcome.FAILED:
        return tuple(stored)
    return tuple(v for v in stored if v.object_name in read.failed)


def changes(old: Iterable[SetValue], new: Iterable[SetValue], source: str,
            at: datetime) -> tuple[ValueChange, ...]:  # fmt: skip
    """Compare two sets of values of one device and return the history entries.

    Args:
        old: The values before.
        new: The values after.
        source: What read them.
        at: When.

    Returns:
        tuple[ValueChange, ...]: A change for each value that changed, appeared
        or went, in key order.

    Raises:
        ValidationError: If a value breaks a rule.
    """
    before = {_key(v): v for v in old}
    after = {_key(v): v for v in new}
    either = before | after
    found = []
    for key in sorted(either):
        was, now = before.get(key), after.get(key)
        old_text = None if was is None else was.value
        new_text = None if now is None else now.value
        if old_text != new_text:
            change_id = new_id(ValueChangeId)
            device = either[key].device_id
            found.append(ValueChange(change_id, device, *key, old_text, new_text, source, at))
    return tuple(found)


def carried(old: Iterable[SetValue], new: Iterable[SetValue]) -> tuple[SetValue, ...]:
    """Keep each unchanged value's ``since`` from the stored one.

    Args:
        old: The stored values.
        new: The values just read, with ``since`` set to the read time.

    Returns:
        tuple[SetValue, ...]: ``new``, where an unchanged value keeps its first time.

    Raises:
        None
    """
    before = {_key(v): v for v in old}
    return tuple(before[_key(v)] if (b := before.get(_key(v))) is not None and b.value == v.value
                 else v for v in new)  # fmt: skip


def apply_read(first: bool, stored: Sequence[SetValue], read: SetRead, values: Sequence[SetValue],
               source: str) -> tuple[tuple[SetValue, ...], tuple[ValueChange, ...]]:  # fmt: skip
    """Work out what a read leaves in the store, and the history it writes (ADR-038, DISC-008).

    Args:
        first: Whether the store has no earlier read of this set on this device:
            then the read is the baseline, and writes no history.
        stored: The set's values before the read.
        read: The read.
        values: What it read, each with ``since`` at the read time.
        source: What read it, such as ``discovery``.

    Returns:
        tuple: The set's values after the read, by object and row index; and the changes.

    Raises:
        ValidationError: If a value belongs to another device or set, or there are
            more than ``MAX_VALUES_PER_READ``.
    """
    if len(values) > MAX_VALUES_PER_READ:
        raise ValidationError(f"one read stores at most {MAX_VALUES_PER_READ} values",
                              field="values")  # fmt: skip
    if any((v.device_id, v.set_name) != (read.device_id, read.set_name) for v in values):
        raise ValidationError("every value must be of the read's device and set", field="values")
    kept = kept_values(stored, read)
    read_now = [] if read.outcome is ReadOutcome.FAILED else [
        v for v in values if v.object_name not in read.failed]  # fmt: skip
    after = tuple(sorted((*kept, *carried(stored, read_now)), key=_key))
    found = () if first else changes(stored, after, source, read.read_at)
    return after, found
