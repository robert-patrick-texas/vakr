"""Discover now for many devices: all or none, reasons, waiting, bounds, audit, expiry (E.48).

One request names 1 to 500 devices; a repeat counts once. Any device that is
unknown or that no collector would discover refuses the whole request with
each device's reason, and nothing is queued. A device that already waits is
not queued twice. One audit event records the request with its count. A
queued operation expires only when no collector claimed anything for an
hour, so a long batch is not lost behind ``discovery_concurrency``.

Dependencies:
    pytest; the memory metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/operations/test_operations_batch.py
"""

from datetime import timedelta

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_samples import T0
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.enums import AdminState
from vakr.domain.errors import NotFoundError, ValidationError
from vakr.domain.ids import CollectorId, DeviceId, new_id
from vakr.domain.inventory import Device
from vakr.domain.operations import OperationKind, OperationState
from vakr.domain.paging import PageRequest
from vakr.operations import BatchRefusedError, CollectorOperations, OperationService, limits
from vakr.operations.rules import RefusedError
from vakr.ports.clock import ManualClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory


def _store(*devices: Device) -> tuple[MetadataUnitOfWorkFactory, ManualClock, OperationService]:
    """Store devices and build the service over them.

    Args:
        *devices: The devices.

    Returns:
        tuple: The unit-of-work factory, the clock and the service.

    Raises:
        None
    """
    uow, clock = memory_uow_factory(), ManualClock(T0)
    with uow() as tx:
        for device in devices:
            tx.devices.add(device)
        tx.commit()
    return uow, clock, OperationService(uow, clock)


def _snmp(name: str, **overrides: object) -> Device:
    """Build a device a collector would discover.

    Args:
        name: Its name.
        **overrides: Field values to replace.

    Returns:
        Device: The device.

    Raises:
        None
    """
    return s.device(name, credential_ref="lab", **overrides)


def test_disc003_e48_one_refused_device_refuses_the_whole_request() -> None:
    """DISC-003, E.48: each refused device has its reason and position; nothing is queued.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    good = _snmp("edge-1.example.net")
    ping = _snmp("edge-2.example.net", own_admin_state=AdminState.PING)
    off = _snmp("edge-3.example.net", own_admin_state=AdminState.DISABLED)
    gone = _snmp("edge-4.example.net", own_admin_state=AdminState.RETIRED)
    bare = s.device("edge-5.example.net")
    uow, _, service = _store(good, ping, off, gone, bare)
    unknown = new_id(DeviceId)
    named = [good.id, ping.id, off.id, gone.id, bare.id, unknown]
    with pytest.raises(BatchRefusedError) as caught:
        service.request_many(named, actor="olga")
    refused = caught.value.refused
    assert [r.position for r in refused] == [1, 2, 3, 4, 5]
    reasons = [r.reason for r in refused]
    assert "Ping state" in reasons[0]
    assert "is disabled" in reasons[1]
    assert "is retired" in reasons[2]
    assert "no SNMP credential" in reasons[3]
    assert reasons[4] == f"no device {unknown}"
    assert [r.known for r in refused] == [True, True, True, True, False]
    with uow() as tx:
        assert tx.operations.count_active() == 0
        assert tx.audit.list_page(PageRequest()).items == ()


def test_disc010_e48_queues_each_device_once_and_says_which_already_wait() -> None:
    """DISC-010, E.48: one operation per device; a repeat counts once; a waiting one is kept.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    one, two, three = (_snmp(f"core-{n}.example.net") for n in (1, 2, 3))
    uow, _, service = _store(one, two, three)
    first = service.request_rediscovery(one.id, actor="olga")
    done = service.request_many([one.id, two.id, two.id, three.id], actor="olga")
    assert [d for _, d in done.queued] == ["core-2.example.net", "core-3.example.net"]
    assert [(op.id, d) for op, d in done.waiting] == [(first.operation.id, "core-1.example.net")]
    assert all(op.state is OperationState.QUEUED for op, _ in done.queued)
    again = service.request_many([two.id, three.id], actor="olga")
    assert (again.queued, len(again.waiting)) == ((), 2)
    with uow() as tx:
        assert tx.operations.count_active() == 3
        audit = [e for e in tx.audit.list_page(PageRequest()).items
                 if e.action == "device.rediscover"]  # fmt: skip
    assert len(audit) == 3  # one event per request, not per device
    batch = next(e for e in audit if "4" not in e.summary and "3 devices" in e.summary)
    assert batch.object_id is None
    assert batch.summary.endswith("2 queued, 1 already waiting")


def test_e48_the_bound_and_a_full_queue() -> None:
    """E.48, E.32: 1 to 500 devices; a batch that would pass 1,000 active is refused whole.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    devices = [_snmp(f"leaf-{n}.example.net") for n in range(limits.MAX_BATCH + 1)]
    uow, _, service = _store(*devices)
    with pytest.raises(ValidationError, match="1 to 500"):
        service.request_many([], actor="olga")
    with pytest.raises(ValidationError, match="1 to 500"):
        service.request_many([d.id for d in devices], actor="olga")
    assert len(service.request_many([d.id for d in devices[:-1]] * 2, actor="olga").queued) == 500
    with uow() as tx:
        assert tx.operations.count_active() == limits.MAX_BATCH
    extra = [_snmp(f"spine-{n}.example.net") for n in range(limits.MAX_BATCH)]
    with uow() as tx:
        for device in extra:
            tx.devices.add(device)
        tx.commit()
    assert len(service.request_many([d.id for d in extra], actor="olga").queued) == 500
    with pytest.raises(RefusedError, match="1000 operations"):
        service.request_many([devices[0].id, devices[-1].id], actor="olga")
    with uow() as tx:
        assert tx.operations.count_active() == limits.MAX_ACTIVE


def test_e48_a_long_batch_expires_only_when_the_queue_stands_still() -> None:
    """E.48, E.32: no expiry while collectors claim; an hour without any claim expires the rest.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    one, two = _snmp("core-1.example.net"), _snmp("core-2.example.net")
    collector = s.collector()
    uow, clock, service = _store(one, two)
    with uow() as tx:
        tx.collectors.add(collector)
        tx.commit()
    service.request_many([one.id, two.id], actor="olga")
    runs = CollectorOperations(uow, clock, collector.id)
    clock.advance(limits.PICKUP_LIMIT - timedelta(minutes=1))
    claimed = runs.claim(runs.pending()[0])
    assert claimed is not None
    clock.advance(timedelta(minutes=30))  # the second waited 89 minutes, but the queue moves
    assert service.expire_stale() == 0
    assert [op.device_id for op in runs.pending()] == [two.id]
    clock.advance(limits.PICKUP_LIMIT)
    assert service.expire_stale() == 1
    with uow() as tx:
        assert tx.operations.count_active() == 1  # the running one is left alone


def test_e48_a_request_gives_up_a_stale_operation_before_it_queues() -> None:
    """E.48 #16, E.32: with no claim for an hour, a request expires the old one and queues anew.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    one = _snmp("core-1.example.net")
    uow, clock, service = _store(one)
    old = service.request_rediscovery(one.id, actor="olga").operation
    clock.advance(limits.PICKUP_LIMIT + timedelta(seconds=1))
    done = service.request_many([one.id], actor="olga")
    assert (len(done.queued), done.waiting) == (1, ())
    assert done.queued[0][0].id != old.id
    with uow() as tx:
        stale = tx.operations.get(old.id)
    assert stale is not None
    assert (stale.state, stale.error) == (OperationState.EXPIRED, limits.EXPIRED_REASON)


def test_e85_a_check_has_its_own_batch_limit_refusal_and_expiry() -> None:
    """MPOS-011, E.85: 100 devices at most, every state but Retired, and two minutes to be taken.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, clock = memory_uow_factory(), ManualClock(T0)
    off = s.device("off", own_admin_state=AdminState.DISABLED)
    gone = s.device("gone", poll_address="192.0.2.8", own_admin_state=AdminState.RETIRED)
    with factory() as uow:
        uow.devices.add(off)
        uow.devices.add(gone)
        uow.commit()
    service = OperationService(factory, clock)
    with pytest.raises(ValidationError, match="name 1 to 100 devices"):
        service.request_many([new_id(DeviceId) for _ in range(101)], actor="olga",
                             kind=OperationKind.CHECK)  # fmt: skip
    with pytest.raises(BatchRefusedError, match="gone is retired"):
        service.request_many([off.id, gone.id], actor="olga", kind=OperationKind.CHECK)
    (asked,) = service.request_many([off.id], actor="olga", kind=OperationKind.CHECK).queued
    again = service.request_many([off.id], actor="olga", kind=OperationKind.CHECK)
    assert [op.id for op, _ in again.waiting] == [asked[0].id]
    with factory() as uow:
        event = uow.audit.list_page(PageRequest()).items[0]
    assert event.action == "device.check"
    assert event.summary.startswith("check of off: ")
    clock.advance(limits.CHECK_PICKUP_LIMIT)
    stale = service.get(asked[0].id)
    assert stale is not None
    assert (stale.state, stale.error) == (OperationState.EXPIRED, limits.CHECK_EXPIRED_REASON)


def test_e85_an_unknown_collector_is_not_asked() -> None:
    """MPOS-011: a check from a collector that vakr does not know stores nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, clock = memory_uow_factory(), ManualClock(T0)
    edge = s.device("edge")
    with factory() as uow:
        uow.devices.add(edge)
        uow.commit()
    service = OperationService(factory, clock)
    with pytest.raises(NotFoundError, match="collector"):
        service.request_many([edge.id], actor="olga", kind=OperationKind.CHECK,
                             target_id=new_id(CollectorId))  # fmt: skip
    assert service.page(PageRequest()).total == 0
