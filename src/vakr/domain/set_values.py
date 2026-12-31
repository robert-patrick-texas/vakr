"""Stored values of object sets, their reads and their history (ADR-038, DISC-008, DISC-009).

Each value is one instance of one object of one set on one device: the row
index is the OID suffix after the object's OID (``0`` for a scalar). The
store keeps the current values and appends a ``ValueChange`` for each value
that changes, appears or goes. The first read of a set on a device is the
baseline and writes no history, so a quiet device keeps none.

``SetRead`` is the outcome of the last read of a set: what answered, what the
device does not have (capability memory, DISC-009), and what failed to read.
A failed read keeps the values it could not read (DISC-008): one failed
table never erases what an earlier read found.

A value the device answered as a zero-length string is stored as it came.
What derives from it (a serial number, a model) is then ``None`` with the
reason ``blank``, never an empty string (invariant 1).

Dependencies:
    dataclasses, datetime, enum: Frozen records.
    vakr.domain.checks, ids, object_sets: Invariant checks, IDs and name rules.

Safety:
    Values are what a device reports about itself; never a credential.

Example:
    >>> from datetime import UTC, datetime
    >>> from uuid import UUID
    >>> at = datetime(2026, 12, 1, tzinfo=UTC)
    >>> SetValue(DeviceId(UUID(int=1)), "system", "sys_name", "0", "sw1", at).row_index
    '0'
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from vakr.domain.addressing import require_poll_address
from vakr.domain.checks import require_name, require_uuid
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, ValueChangeId
from vakr.domain.object_sets import MAX_VALUE_CHARS, require_object_name, require_set_name
from vakr.domain.timestamps import require_utc

MAX_ROW_INDEX_CHARS = 256
"""Characters of a row index: an OID suffix, which a table's index may make long."""


class ReadOutcome(StrEnum):
    """How the last read of a set on a device went."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


class MissingReason(StrEnum):
    """Why a value is ``None`` (DISC-008): never an empty string or a zero in its place.

    ``conflict`` is for a value that vakr works out from two others which disagree (E.76).
    """

    NOT_READ = "not_read"
    UNSUPPORTED = "unsupported"
    READ_FAILED = "read_failed"
    BLANK = "blank"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"


def _require_place(set_name: object, object_name: object, row_index: object) -> None:
    """Validate where a value sits.

    Args:
        set_name: The set.
        object_name: The object.
        row_index: The row index.

    Returns:
        None

    Raises:
        ValidationError: If a part breaks its rule.
    """
    require_set_name(set_name, "set_name")
    require_object_name(object_name, "object_name")
    require_name(row_index, "row_index")
    if not isinstance(row_index, str) or len(row_index) > MAX_ROW_INDEX_CHARS:
        raise ValidationError(f"row_index holds at most {MAX_ROW_INDEX_CHARS} characters",
                              field="row_index")  # fmt: skip


def _require_value(value: object, field: str, *, optional: bool) -> None:
    """Validate a stored value: text of at most ``MAX_VALUE_CHARS`` characters.

    Args:
        value: The value.
        field: Field name for the error.
        optional: Whether ``None`` is allowed.

    Returns:
        None

    Raises:
        ValidationError: If the value breaks the rule.
    """
    if value is None and optional:
        return
    if not isinstance(value, str) or len(value) > MAX_VALUE_CHARS:
        raise ValidationError(f"{field} must be text of at most {MAX_VALUE_CHARS} characters",
                              field=field)  # fmt: skip


@dataclass(frozen=True, slots=True)
class SetValue:
    """One current value of a set on a device.

    Attributes:
        device_id: The device.
        set_name: The set, or ``system`` for the system group.
        object_name: The object in the set.
        row_index: The OID suffix after the object's OID; ``0`` for a scalar.
        value: The value as stored text (``Syntax``), at most ``MAX_VALUE_CHARS``.
        since: When it was first read as it is now (UTC).
    """

    device_id: DeviceId
    set_name: str
    object_name: str
    row_index: str
    value: str
    since: datetime

    def __post_init__(self) -> None:
        """Validate the value.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.device_id, "device_id")
        _require_place(self.set_name, self.object_name, self.row_index)
        _require_value(self.value, "value", optional=False)
        require_utc(self.since, "since")


@dataclass(frozen=True, slots=True)
class ValueChange:
    """A change of one value in the history.

    Attributes:
        id: The change's ID; time-ordered.
        device_id: The device.
        set_name: The set.
        object_name: The object.
        row_index: The row index.
        old_value: The value before, or ``None`` when it appeared.
        new_value: The value after, or ``None`` when it went.
        source: What read it, such as ``discovery``.
        changed_at: When the read that saw it began (UTC).
    """

    id: ValueChangeId
    device_id: DeviceId
    set_name: str
    object_name: str
    row_index: str
    old_value: str | None
    new_value: str | None
    source: str
    changed_at: datetime

    def __post_init__(self) -> None:
        """Validate the change.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule, or nothing changed.
        """
        require_uuid(self.id, "id")
        require_uuid(self.device_id, "device_id")
        _require_place(self.set_name, self.object_name, self.row_index)
        _require_value(self.old_value, "old_value", optional=True)
        _require_value(self.new_value, "new_value", optional=True)
        require_name(self.source, "source")
        require_utc(self.changed_at, "changed_at")
        if self.old_value == self.new_value:
            raise ValidationError("a change must change the value", field="new_value")


@dataclass(frozen=True, slots=True)
class SetRead:
    """The last read of one set on one device.

    Attributes:
        device_id: The device.
        set_name: The set.
        read_at: When the read began (UTC).
        outcome: How it went.
        unsupported: Objects the device does not have (noSuchObject, or an
            empty walk); skipped until the capability re-probe (DISC-009).
        failed: Objects whose read failed; their stored values stay (DISC-008).
        poll_address: The device's address when the read began; ``None`` when not known.
        hid: Its key in hirdir then; ``None`` when it had none. The report to hirdir
            counts the read only while both still match the device (E.46 #39).
    """

    device_id: DeviceId
    set_name: str
    read_at: datetime
    outcome: ReadOutcome
    unsupported: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    poll_address: str | None = None
    hid: UUID | None = None

    def __post_init__(self) -> None:
        """Validate the read.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.device_id, "device_id")
        require_set_name(self.set_name, "set_name")
        require_utc(self.read_at, "read_at")
        if self.poll_address is not None:
            require_poll_address(self.poll_address, None)
        require_uuid(self.hid, "hid", optional=True)
        if not isinstance(self.outcome, ReadOutcome):
            raise ValidationError("outcome must be a ReadOutcome", field="outcome")
        for name in (*self.unsupported, *self.failed):
            require_object_name(name, "unsupported")

    @property
    def polled_as(self) -> tuple[str | None, UUID | None]:
        """The address and the hirdir key of the device as it was polled (E.46 #59).

        Args:
            None

        Returns:
            tuple[str | None, UUID | None]: ``(poll_address, hid)``, to compare
            with ``Device.polled_as``.

        Raises:
            None
        """
        return self.poll_address, self.hid


@dataclass(frozen=True, slots=True)
class StoredSet:
    """What the store holds of one set on one device.

    Attributes:
        read: The last read.
        values: The current values, ordered by object and row index.
    """

    read: SetRead
    values: tuple[SetValue, ...] = ()
