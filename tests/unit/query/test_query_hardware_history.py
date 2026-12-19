"""A device's hardware changes, newest first (ADR-038, E.46 #8, #63).

The first read of a set is the baseline and adds no change; each later read
adds one change for each value that changed, appeared (old value ``None``) or
went (new value ``None``). The read side gives them newest first.

Dependencies:
    pytest; tests.unit.query.query_testkit, hardware_testkit.

Example:
    $ uv run pytest tests/unit/query/test_query_hardware_history.py
"""

from datetime import UTC, datetime

from tests.simulators.snmp.hardware_dataset import STACK_SERIALS
from tests.unit.query.hardware_testkit import store_hardware
from tests.unit.query.query_testkit import Fleet
from vakr.query.hardware_history import read_hardware_history

LATER = datetime(2026, 12, 2, tzinfo=UTC)
LATEST = datetime(2026, 12, 3, tzinfo=UTC)


def _changes(fleet: Fleet) -> list[tuple[str, str, str, str | None, str | None, datetime]]:
    """Return the stack's changes as tuples, newest first.

    Args:
        fleet: The fleet with ``stack1``.

    Returns:
        list[tuple]: Set, object, row, old, new and time of each change.

    Raises:
        None
    """
    history = read_hardware_history(fleet.uow, "stack1")
    assert history is not None
    assert history.name == "stack1"
    return [(c.set_name, c.object_name, c.row_index, c.old_value, c.new_value, c.changed_at)
            for c in history.changes]  # fmt: skip


def test_meta001_the_history_lists_each_change_newest_first() -> None:
    """META-001, E.46 #8: the baseline adds none; a member's going and coming are listed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("stack1")
    store_hardware(fleet.uow, device.id, "stack3")
    assert _changes(fleet) == []
    store_hardware(fleet.uow, device.id, "stack_missing", at=LATER)
    went = _changes(fleet)
    assert ("entity-physical", "serial_num", "3000", STACK_SERIALS[3], None, LATER) in went
    assert ("cisco-stackwise", "state", "3000", "4", "9", LATER) in went
    assert ("cisco-stackwise", "port_state", "67", "1", "2", LATER) in went
    store_hardware(fleet.uow, device.id, "stack3", at=LATEST)
    both = _changes(fleet)
    assert len(both) == 2 * len(went)
    assert {c[5] for c in both[: len(went)]} == {LATEST}  # newest first
    assert ("entity-physical", "serial_num", "3000", None, STACK_SERIALS[3], LATEST) in both


def test_e46_an_unknown_device_has_no_history() -> None:
    """E.46 #63: no device, no answer; a device never read has an empty history.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.device("stack1")
    assert read_hardware_history(fleet.uow, "nowhere") is None
    assert _changes(fleet) == []
