"""Device state as a running status: two layers, two parts, and who writes each (META-026, ADR-040).

vakr's own state is a running status that a person sets on any device. The
state that ``inventory.toml`` or hirdir gives is a second layer. The state
that counts has two parts: what is polled (the most restrictive of the two
layers) and a Maintenance mark (either layer). An apply writes the file's
layer and leaves a person's state alone (Appendix E.45 #1 to #5).

Dependencies:
    pytest; the memory metadata adapter; vakr.domain, scheduler, logic, inventory.

Example:
    $ uv run pytest tests/unit/inventory/test_state_layers.py
"""

from dataclasses import replace
from datetime import UTC, datetime
from itertools import product

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.inventory_fixtures import SAMPLE_INVENTORY
from tests.unit.inventory.test_inventory_apply import CHECKS, CLOCK, doc
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.decides import permitted
from vakr.domain.enums import AdminState, IcmpState, ReachabilityStrategy, SnmpState
from vakr.domain.inventory import API_MANAGED
from vakr.domain.quality import Quality
from vakr.domain.source import HIRDIR, POLLED, SNMP_POLLED, FromSource, marked, stricter
from vakr.inventory.apply import apply_inventory
from vakr.inventory.edits.device_bulk import DeviceBulkEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.model import FILE_OWNER
from vakr.logic.status import device_status
from vakr.logic.status_table import StatusEvidence
from vakr.query.acceptance_evidence import DeviceEvidence
from vakr.scheduler.records import _base_quality
from vakr.scheduler.targets import PollTarget

A, M, P, D, R = (AdminState.ENABLED, AdminState.MAINTENANCE, AdminState.PING,
                 AdminState.DISABLED, AdminState.RETIRED)  # fmt: skip
POLLING = {A: 0, M: 0, P: 1, D: 2, R: 3}
"""How much each state stops: all polled, ICMP only, nothing, ended."""
NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)


@pytest.mark.parametrize(("own", "said"), list(product(AdminState, [None, *AdminState])))
def test_meta026_every_pair_of_layers(own: AdminState, said: AdminState | None) -> None:
    """META-026, E.45 #1: the most restrictive polling counts; the mark holds if either says so.

    Args:
        own: vakr's own state.
        said: The source's state, or ``None``.

    Returns:
        None

    Raises:
        None
    """
    pair = (own, said)
    counts = stricter(own, said)
    assert POLLING[counts] == max(POLLING[s] for s in pair if s is not None)
    assert marked(own, said) == (M in pair and R not in pair)
    assert (counts in POLLED) == (POLLING[counts] < 2)
    assert (counts in SNMP_POLLED) == (POLLING[counts] == 0)
    if POLLING[counts] == 0:  # all polled: Maintenance exactly when the mark holds
        assert (counts is M) == marked(own, said)


def test_meta026_a_ping_device_that_hirdir_puts_in_maintenance_gets_icmp_and_the_mark() -> None:
    """META-026, E.45 #1 (replaces E.44 #1): ICMP alone, the MAINTENANCE flag, and row 2.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = samples.device("edge1", managed_by=HIRDIR, own_admin_state=P,
                            from_source=FromSource(admin_state=M))  # fmt: skip
    assert (device.admin_state, device.in_maintenance) == (P, True)
    target = PollTarget(device, 60, 60, ReachabilityStrategy.ICMP_ONLY)
    assert (target.ping, target.maintenance) == (True, True)
    assert _base_quality(target) == Quality.MAINTENANCE | Quality.PING
    icmp_only = ReachabilityStrategy.ICMP_ONLY
    evidence = StatusEvidence(IcmpState.UNREACHABLE, SnmpState.SKIPPED, NOW, admin=P,
                              maintenance=True, strategy=icmp_only)  # fmt: skip
    status = device_status(evidence, NOW)
    assert (status.row, status.label) == (2, "Ping: Maintenance (collection continues)")
    disabled = replace(device, own_admin_state=D)
    assert (disabled.admin_state, disabled.in_maintenance) == (D, True)
    assert device_status(replace(evidence, admin=D), NOW).row == 1  # Disabled outranks the mark


def test_mvp_acc_10_the_mark_explains_a_slot_with_no_poll() -> None:
    """MVP-ACC-10, E.45 #10: since the mark, also on a Ping device, a missing poll is no loss.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for state in (A, P):
        with_mark = DeviceEvidence(0, state, 10, (), maintenance=True)
        assert with_mark.offline_since(20)
        assert not with_mark.offline_since(5)  # before the change, the slot was the device's
        assert not DeviceEvidence(0, state, 10, ()).offline_since(20)


def test_meta026_the_api_writes_only_vakrs_own_state_of_a_file_device() -> None:
    """META-008, META-026, ADR-040: the state alone is open; other fields and Retired are not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    filed = samples.device("edge1", managed_by=FILE_OWNER, from_source=FromSource(admin_state=A))
    assert permitted(filed, replace(filed, own_admin_state=M, version=2), API_MANAGED)
    assert not permitted(filed, replace(filed, own_admin_state=M, comment="x"), API_MANAGED)
    assert not permitted(filed, replace(filed, own_admin_state=R), API_MANAGED)
    layer = replace(filed, from_source=FromSource(admin_state=D))
    assert not permitted(filed, layer, API_MANAGED)
    assert permitted(filed, layer, FILE_OWNER)
    assert not permitted(filed, replace(filed, from_source=FromSource(hostname="x")), FILE_OWNER)


def test_meta026_an_apply_writes_the_files_layer_and_keeps_a_persons_state() -> None:
    """META-026, E.45 #2: a person's Maintenance stays across applies; the file's Disabled counts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = memory_uow_factory()
    apply_inventory(factory, doc(), CHECKS, "cli:netops", CLOCK)
    with factory() as uow:
        edge = uow.devices.get_by_name("edge1.example.net")
    assert edge is not None
    assert (edge.own_admin_state, edge.from_source.admin_state) == (A, A)
    bulk = DeviceBulkEditor(factory, CLOCK, lambda: CHECKS)
    assert bulk.set_state([edge.id], M, actor="olivia", restore=False).changed == (edge.id,)
    again, _ = apply_inventory(factory, doc(), CHECKS, "cli:netops", CLOCK)
    assert again.changes == ()  # the file says nothing new, so a person's state stands
    stopped = SAMPLE_INVENTORY.replace(
        'comment = "Primary WAN router"', 'comment = "Primary WAN router"\nadmin_state = "disabled"'
    )
    plan, _ = apply_inventory(factory, doc(stopped), CHECKS, "cli:netops", CLOCK)
    assert [c.details for c in plan.changes] == [("admin_state: enabled -> disabled",)]
    with factory() as uow:
        now = uow.devices.get(edge.id)
    assert now is not None
    assert (now.own_admin_state, now.from_source.admin_state) == (M, D)
    assert (now.admin_state, now.in_maintenance) == (D, True)


def test_meta026_set_state_takes_every_owner_and_keeps_retired_for_an_admin() -> None:
    """META-026, E.45 #3, SEC-018: a file and a hirdir device take a state; Retired needs an admin.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = memory_uow_factory()
    filed = samples.device("f1", poll_address="192.0.2.11", managed_by=FILE_OWNER,
                           from_source=FromSource(admin_state=A))  # fmt: skip
    theirs = samples.device("h1", poll_address="192.0.2.12", managed_by=HIRDIR,
                            from_source=FromSource(admin_state=D))  # fmt: skip
    gone = samples.device("r1", poll_address="192.0.2.13", own_admin_state=R)
    with factory() as uow:
        for device in (filed, theirs, gone):
            uow.devices.add(device)
        uow.commit()
    bulk = DeviceBulkEditor(factory, CLOCK, lambda: CHECKS)
    done = bulk.set_state([filed.id, theirs.id], P, actor="olivia", restore=False)
    assert done.changed == (filed.id, theirs.id)
    with factory() as uow:
        states = [(d.own_admin_state, d.admin_state) for d in map(uow.devices.get, done.changed)
                  if d is not None]  # fmt: skip
        actors = {e.actor for e in uow.audit.list_page(samples.PageRequest()).items}
    assert states == [(P, P), (P, D)]  # hirdir's Disabled still counts
    assert actors == {"olivia"}
    with pytest.raises(InventoryError) as caught:
        bulk.set_state([gone.id], A, actor="olivia", restore=False)
    assert [(i.path, i.reason) for i in caught.value.issues] == [
        ("devices[0].admin_state", "r1 is retired; an admin takes it up again")]  # fmt: skip
    assert bulk.set_state([gone.id], A, actor="adam").changed == (gone.id,)


def test_meta026_a_device_left_out_of_the_file_stays_stopped_whatever_a_person_set() -> None:
    """META-026, E.45 #2, META-009: the file's layer stops a device it dropped; no person undoes it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = memory_uow_factory()
    apply_inventory(factory, doc(), CHECKS, "cli:netops", CLOCK)
    with factory() as uow:
        sw1 = uow.devices.get_by_name("sw1.example.net")
    assert sw1 is not None
    bulk = DeviceBulkEditor(factory, CLOCK, lambda: CHECKS)
    bulk.set_state([sw1.id], D, actor="olivia", restore=False)
    dropped = SAMPLE_INVENTORY.split('[[devices]]\nname = "sw1')[0]
    dropped += SAMPLE_INVENTORY.split('reachability = "snmp_fallback"\n')[1]
    plan, _ = apply_inventory(factory, doc(dropped), CHECKS, "cli:netops", CLOCK)
    assert [(c.action.value, c.name) for c in plan.changes] == [("disable", "sw1.example.net")]
    bulk.set_state([sw1.id], A, actor="olivia", restore=False)
    with factory() as uow:
        now = uow.devices.get(sw1.id)
    assert now is not None
    assert (now.own_admin_state, now.from_source.admin_state, now.admin_state) == (A, D, D)
