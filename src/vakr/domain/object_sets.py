"""Object sets: named lists of SNMP objects that vakr reads from a device (ADR-038, E.46).

An object set says which SNMP objects to read from the devices it matches.
Phase 1a has one class, ``inventory``: its objects are read at the
discovery interval (DISC-002) and kept as their current value with a history
of changes. The packaged sets are ``entity-physical`` (ENTITY-MIB's physical
table, for every device) and ``cisco-stackwise`` (CISCO-STACKWISE-MIB, for a
stack). The system group (DISC-004) is kept in the same store under the set
name ``system``, written by discovery's own read, with no set file.

A set's ``match`` holds pattern text in the policies' syntax (POLICY-005).
This module keeps it as text; the loader checks the fields and compiles the
patterns, so the domain does not depend on the policy engine.

Dependencies:
    dataclasses, enum, re: Frozen records and the name and OID rules.
    vakr.domain.errors: ``ValidationError``.

Safety:
    Pure. A set reads; nothing here can write to a device.

Example:
    >>> obj = SetObject("serial_num", "1.3.6.1.2.1.47.1.1.1.1.11", table=True)
    >>> ObjectSet("hw", (obj,)).object_named("serial_num").syntax.value
    'text'
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from vakr.domain.errors import ValidationError

MAX_OBJECTS_PER_SET = 32
"""Objects in one set (E.46)."""
MAX_SETS_PER_DEVICE = 16
"""Sets one device takes, the packaged ones included (E.46)."""
MAX_ROWS_PER_OBJECT = 256
"""Rows of one table object that are kept for one device (E.46)."""
MAX_VALUE_CHARS = 1024
"""Characters of one stored value; a longer one is cut there (E.46)."""
MAX_CHANGES_PER_DEVICE = 200
"""Changes of one device's values that the history keeps; older ones are pruned (E.46)."""
MAX_MATCH_TABLES = 8
"""Tables in one set's ``match`` list (E.46)."""

SYSTEM_SET = "system"
"""The system group's values (DISC-004), written by discovery; not a set file."""
ENTITY_SET = "entity-physical"
"""The packaged set of ENTITY-MIB's physical table (ADR-038 decision 1)."""
STACKWISE_SET = "cisco-stackwise"
"""The packaged set of CISCO-STACKWISE-MIB's switch and stack-port tables."""
SCALAR_INDEX = "0"
"""The row index of a scalar object: its ``.0`` instance."""

_SET_NAME = re.compile(r"[a-z][a-z0-9-]{0,63}")
_OBJECT_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}")
_MAX_UNIT = 16
_OID = re.compile(r"1(\.(0|[1-9][0-9]{0,9})){1,127}")


class SetClass(StrEnum):
    """When a set's objects are read and how they are kept (ADR-038 decision 4)."""

    INVENTORY = "inventory"


class Syntax(StrEnum):
    """How a value is rendered as stored text.

    ``text`` is an OCTET STRING as UTF-8 text; ``hex`` is one shown as
    colon-separated hex bytes, such as a MAC address; ``oid`` is an OBJECT
    IDENTIFIER in dotted decimal; the three numbers are decimal text.
    """

    TEXT = "text"
    HEX = "hex"
    OID = "oid"
    INTEGER = "integer"
    GAUGE = "gauge"
    COUNTER = "counter"


def require_set_name(value: object, field: str = "name") -> None:
    """Require a set name: lower case, digits and hyphens, 1 to 64 characters.

    Args:
        value: Candidate name.
        field: Field name for the error.

    Returns:
        None

    Raises:
        ValidationError: If the name breaks the rule.
    """
    if not isinstance(value, str) or not _SET_NAME.fullmatch(value):
        raise ValidationError(f"{field} must be 1 to 64 of a-z, 0-9 and '-', from a letter",
                              field=field)  # fmt: skip


def require_object_name(value: object, field: str = "name") -> None:
    """Require an object name: lower case, digits and underscores, 1 to 32 characters.

    Args:
        value: Candidate name.
        field: Field name for the error.

    Returns:
        None

    Raises:
        ValidationError: If the name breaks the rule.
    """
    if not isinstance(value, str) or not _OBJECT_NAME.fullmatch(value):
        raise ValidationError(f"{field} must be 1 to 32 of a-z, 0-9 and '_', from a letter",
                              field=field)  # fmt: skip


@dataclass(frozen=True, slots=True)
class SetObject:
    """One SNMP object of a set.

    Attributes:
        name: The object's name in the set, such as ``serial_num``.
        oid: Dotted-decimal OID: a column for a table object, else the object
            without its ``.0`` instance. A column's OID without its last arc
            is its table's entry, which every column of the table shares.
        table: True for a column of a table: walked, or read by GET at the
            rows of its table's anchor (E.46 #22).
        syntax: How the value is stored as text.
        unit: The unit of a number, such as ``W``, or ``None``.
    """

    name: str
    oid: str
    table: bool = False
    syntax: Syntax = Syntax.TEXT
    unit: str | None = None

    def __post_init__(self) -> None:
        """Validate the object.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_object_name(self.name)
        if not isinstance(self.oid, str) or not _OID.fullmatch(self.oid):
            raise ValidationError("oid must be a dotted-decimal OID such as 1.3.6.1.2.1.1.5",
                                  field="oid")  # fmt: skip
        if not isinstance(self.table, bool) or not isinstance(self.syntax, Syntax):
            raise ValidationError("table must be true or false, and syntax a known one",
                                  field="syntax")  # fmt: skip
        if self.unit is not None and (
            not isinstance(self.unit, str) or not 0 < len(self.unit) <= 16
        ):
            raise ValidationError("unit must be 1 to 16 characters", field="unit")


@dataclass(frozen=True, slots=True)
class RowFilter:
    """Which rows of the filter column's table are kept: those whose filter value is listed.

    The reader walks ``column`` first, and reads the other columns of its
    table at the kept rows only. ``entity-physical`` keeps the chassis(3) and
    stack(11) rows of a table that may hold hundreds.

    Attributes:
        column: A table object of the set.
        values: The stored values of that object whose rows are kept.
    """

    column: str
    values: tuple[str, ...]

    def __post_init__(self) -> None:
        """Validate the filter.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If it names no object or lists no value.
        """
        require_object_name(self.column, "rows.column")
        if not self.values or not all(isinstance(v, str) and v for v in self.values):
            raise ValidationError("rows.values must list at least one value", field="rows.values")


@dataclass(frozen=True, slots=True)
class ObjectSet:
    """A named list of SNMP objects, and the devices that take it (ADR-038 decision 4).

    Attributes:
        name: The set's name, unique among sets.
        objects: Its objects, 1 to ``MAX_OBJECTS_PER_SET``, names unique.
        set_class: When it is read and how it is kept.
        match: Tables of fact field to patterns; a device takes the set when
            any one table matches it. Empty: every device.
        requires: An object of the set that must answer before the rest is read.
        rows: Which rows of the filter column's table are kept; ``None`` keeps all.
    """

    name: str
    objects: tuple[SetObject, ...]
    set_class: SetClass = SetClass.INVENTORY
    match: tuple[Mapping[str, tuple[str, ...]], ...] = ()
    requires: str | None = None
    rows: RowFilter | None = None

    def __post_init__(self) -> None:
        """Validate the set.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_set_name(self.name)
        if self.name == SYSTEM_SET:
            raise ValidationError(f"{SYSTEM_SET} is kept for the system group", field="name")
        names = [o.name for o in self.objects]
        if not 1 <= len(names) <= MAX_OBJECTS_PER_SET or len(set(names)) != len(names):
            raise ValidationError(f"objects must hold 1 to {MAX_OBJECTS_PER_SET} objects with "
                                  "unique names", field="objects")  # fmt: skip
        if len(self.match) > MAX_MATCH_TABLES:
            raise ValidationError(f"match holds at most {MAX_MATCH_TABLES} tables", field="match")
        if self.requires is not None and self.requires not in names:
            raise ValidationError("requires must name an object of the set", field="requires")
        if self.rows is not None and not self.object_named(self.rows.column).table:
            raise ValidationError("rows.column must name a table object", field="rows.column")

    def object_named(self, name: str) -> SetObject:
        """Return the object of that name.

        Args:
            name: The object's name.

        Returns:
            SetObject: The object.

        Raises:
            ValidationError: If the set has no such object.
        """
        for obj in self.objects:
            if obj.name == name:
                return obj
        raise ValidationError(f"the set {self.name} has no object {name}", field="objects")
