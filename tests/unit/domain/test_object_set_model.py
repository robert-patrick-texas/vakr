"""The object-set model and its limits (ADR-038 decision 4, E.46, POLICY-005).

Dependencies:
    pytest; vakr.domain.object_sets, set_values.

Example:
    $ uv run pytest tests/unit/domain/test_object_set_model.py
"""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

import pytest

from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import (
    MAX_OBJECTS_PER_SET,
    MAX_VALUE_CHARS,
    ObjectSet,
    RowFilter,
    SetObject,
    Syntax,
)
from vakr.domain.set_values import SetValue

SERIAL = SetObject("serial_num", "1.3.6.1.2.1.47.1.1.1.1.11", table=True)
CLASS = SetObject("class", "1.3.6.1.2.1.47.1.1.1.1.5", table=True, syntax=Syntax.INTEGER)
AT = datetime(2026, 12, 1, tzinfo=UTC)


def test_adr038_a_set_names_its_objects_and_rows() -> None:
    """ADR-038 decision 4: a set with a row filter and ``requires`` is accepted.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = ObjectSet("hw", (SERIAL, CLASS), requires="class", rows=RowFilter("class", ("3",)))
    assert found.object_named("class") is CLASS
    assert found.match == ()


@pytest.mark.parametrize(("build", "field"), [
    (lambda: SetObject("Serial", "1.3.6.1"), "name"),
    (lambda: SetObject("serial", "1.3.6.01"), "oid"),
    (lambda: SetObject("serial", ".1.3.6.1"), "oid"),
    (lambda: SetObject("serial", "1.3.6.1", unit=""), "unit"),
    (lambda: ObjectSet("system", (SERIAL,)), "name"),
    (lambda: ObjectSet("Bad_Name", (SERIAL,)), "name"),
    (lambda: ObjectSet("hw", ()), "objects"),
    (lambda: ObjectSet("hw", (SERIAL, SERIAL)), "objects"),
    (lambda: ObjectSet("hw", tuple(SetObject(f"o{n}", f"1.3.6.1.{n}")
                                   for n in range(MAX_OBJECTS_PER_SET + 1))), "objects"),
    (lambda: ObjectSet("hw", (SERIAL,), requires="class"), "requires"),
    (lambda: ObjectSet("hw", (SetObject("x", "1.3.6.1"),), rows=RowFilter("x", ("3",))),
     "rows.column"),
    (lambda: RowFilter("class", ()), "rows.values"),
    (lambda: ObjectSet("hw", (SERIAL,), match=({},) * 9), "match"),
])  # fmt: skip
def test_e46_a_set_that_breaks_a_rule_is_refused(build: Callable[[], object], field: str) -> None:
    """E.46, POLICY-005: names, OIDs, limits and references are checked when a set is made.

    Args:
        build: Makes the record.
        field: The field the error names.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError) as caught:
        build()
    assert caught.value.field == field


def test_e46_a_value_is_bounded_and_never_blank_in_place_of_missing() -> None:
    """E.46, DISC-008: a value holds at most ``MAX_VALUE_CHARS``; an answered blank is kept.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    dev = DeviceId(UUID(int=1))
    assert SetValue(dev, "hw", "serial_num", "1000", "", AT).value == ""
    SetValue(dev, "hw", "serial_num", "1000", "x" * MAX_VALUE_CHARS, AT)
    with pytest.raises(ValidationError):
        SetValue(dev, "hw", "serial_num", "1000", "x" * (MAX_VALUE_CHARS + 1), AT)
    with pytest.raises(ValidationError):
        SetValue(dev, "hw", "serial_num", "", "x", AT)
