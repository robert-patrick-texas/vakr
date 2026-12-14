"""The brake on a plan that would stop many devices (META-022, CFG-022, blueprint E.43 #14).

Dependencies:
    pytest; tests.unit.inventory.source_small, source_worlds.

Example:
    $ uv run pytest tests/unit/inventory/test_source_brake.py
"""

from collections.abc import Iterable
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.source_small import device, doc, tomb
from tests.unit.inventory.source_worlds import World, pulled
from vakr.domain.enums import AdminState
from vakr.inventory.reads import all_devices
from vakr.inventory.source.apply import apply_bundle
from vakr.inventory.source.brake import HeldError, brake, stopping


def fleet(count: int, removed: Iterable[int] = (), **kinds: Any) -> dict[str, Any]:
    """Make a bundle of devices, some with vakr's box cleared.

    Args:
        count: How many.
        removed: The numbers of those whose box was cleared.
        **kinds: Other records, such as ``tombstones``.

    Returns:
        dict[str, Any]: The bundle.

    Raises:
        None
    """
    gone = set(removed)
    rows = [device(n, f"r{n}", f"192.0.2.{n}", status="removed" if n in gone else "registered")
            for n in range(1, count + 1)]  # fmt: skip
    return doc(devices=rows, **kinds)


@pytest.mark.parametrize(
    ("count", "stops", "percent", "held"),
    [
        (1, 1, 10, False),  # one device alone never waits
        (40, 1, 1, False),
        (20, 2, 10, False),  # exactly the share
        (20, 3, 10, True),
        (6, 2, 10, True),
        (6, 2, 34, False),
        (6, 6, 100, False),  # 100 never waits
    ],
)
def test_cfg022_more_than_one_and_more_than_the_share_waits(
    count: int, stops: int, percent: int, *, held: bool
) -> None:
    """CFG-022, E.43 #14: both must be true; the share is of hirdir's devices that vakr polls.

    Args:
        count: Devices that vakr polls.
        stops: How many of them hirdir stops.
        percent: ``inventory.source.auto_stop_percent``.
        held: Whether the plan waits.

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(fleet(count))
    plan = world.plan(fleet(count, range(1, stops + 1)))
    assert (len(stopping(plan)), plan.polled) == (stops, count)
    if held:
        with pytest.raises(HeldError, match=f"it would stop {stops} of the {count} devices"):
            brake(plan, percent)
    else:
        brake(plan, percent)


def test_cfg022_only_what_vakr_polls_counts() -> None:
    """E.43 #14: a stopped device that is retired now stops nothing; nor are vakr's own counted.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.store(samples.device("mine", poll_address="198.51.100.1"))
    world.apply(fleet(5))
    world.apply(fleet(5, (1, 2)))
    ended = doc(devices=[device(n, f"r{n}", f"192.0.2.{n}") for n in (3, 4, 5)],
                tombstones=[tomb("device", 1), tomb("device", 2), tomb("device", 3)])  # fmt: skip
    ended["devices"] = ended["devices"][1:]
    plan = world.plan(ended)
    assert sum(c.step.value == "retire" for c in plan.changes) == 3
    assert ([c.name for c in stopping(plan)], plan.polled) == (["r3"], 3)
    brake(plan, 1)


def test_cfg022_devices_that_come_back_from_vakr_count_too() -> None:
    """E.43 #14, #34: after ``adopt`` they are vakr's, and the plan that takes them back stops them.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(fleet(4))
    world.adopt()
    stopped = fleet(4)
    for row in stopped["devices"][:3]:
        row["admin_state"] = "disabled"
    plan = world.plan(stopped)
    assert (len(stopping(plan)), plan.polled) == (3, 4)


def test_cfg022_nothing_is_written_and_a_person_agrees_to_devices_not_to_a_number() -> None:
    """E.43 #14: the check is inside the transaction; another device that stops asks again.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(fleet(9))

    def apply(stops: Iterable[int], agreed: frozenset[Any] = frozenset()) -> None:
        """Apply a bundle that stops some devices.

        Args:
            stops: Their numbers.
            agreed: What a person agreed to.

        Returns:
            None

        Raises:
            HeldError: If the plan waits.
        """
        apply_bundle(world.uow, pulled(fleet(9, stops)), world.terms, "cli:netops", world.clock,
                     lambda plan: brake(plan, 10, agreed))  # fmt: skip

    with pytest.raises(
        HeldError, match=r"stop 7 of the 9 .*: r1, r2, r3, r4, r5 and 2 more"
    ) as info:
        apply(range(1, 8))
    agreed = info.value.stops
    with pytest.raises(HeldError, match="stop 8 of the 9"):
        apply(range(1, 9), agreed)
    with world.uow() as uow:
        assert {d.admin_state for d in all_devices(uow)} == {AdminState.ENABLED}
    apply(range(1, 7), agreed)  # fewer than agreed is fine
    with world.uow() as uow:
        states = [d.admin_state for d in all_devices(uow)]
    assert states.count(AdminState.DISABLED) == 6
