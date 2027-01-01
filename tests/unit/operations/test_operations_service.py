"""Operation records and the request service: rules, transitions, races (API-011, E.32).

The record refuses fields that do not fit its state and moves one way
only; the request service refuses devices no collector would discover,
cleans requester names, coalesces a racing request onto the winner's
operation, and leaves an operation a collector claimed meanwhile alone
when it gives up stale ones. ``result_of`` turns a write's counts into
what the administrator sees (DISC-T03).

Dependencies:
    pytest; the memory metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/operations/test_operations_service.py
"""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_metadata_operations import RESULT, operation
from tests.contract.contract_samples import T0
from vakr.adapters.memory import memory_uow_factory
from vakr.config.loader import EffectiveConfig
from vakr.domain.enums import AdminState, ReachabilityStrategy
from vakr.domain.errors import ConflictError, DuplicateError, NotFoundError, ValidationError
from vakr.domain.ids import CollectorId, OperationId, new_id
from vakr.domain.operations import MAX_ERROR_LENGTH, OperationState, clip
from vakr.domain.paging import PageRequest
from vakr.operations import (
    CollectorOperations,
    NotQueuedError,
    OperationService,
    clean_actor,
    limits,
    operation_service,
    refusal,
)
from vakr.operations import cancel as cancel_module
from vakr.operations import service as service_module
from vakr.ports.clock import ManualClock
from vakr.ports.metadata import MetadataUnitOfWork


def test_e32_records_fit_their_state_and_move_one_way() -> None:
    """API-011: a queued record has no start; transitions refuse the wrong state.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = s.device()
    queued = operation(device.id)
    with pytest.raises(ValidationError, match="started_at"):
        replace(queued, started_at=T0)
    with pytest.raises(ValidationError, match="error"):
        replace(queued, error="no")
    with pytest.raises(ValidationError, match="requested_by"):
        replace(queued, requested_by="x" * 200)
    with pytest.raises(ValidationError, match="not running"):
        queued.failed(T0, "no")
    running = queued.claimed(new_id(CollectorId), T0)
    with pytest.raises(ValidationError, match="not queued"):
        running.expired(T0, "late")
    done = running.failed(T0 + timedelta(seconds=1), "x" * 900)
    assert done.state is OperationState.FAILED
    assert done.error is not None
    assert len(done.error) == MAX_ERROR_LENGTH
    assert (done.version, done.active) == (3, False)
    assert clip("  two\nlines  ") == "two lines"
    assert clip("") == "failed"


def test_e32_a_clock_that_was_set_back_stops_no_operation() -> None:
    """E.32, E.85: each step is at least as late as the one before, so its record stays valid.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    queued, early = operation(s.device().id), T0 - timedelta(hours=1)
    running = queued.claimed(new_id(CollectorId), T0 - timedelta(seconds=1))
    assert running.started_at == queued.requested_at
    later = queued.claimed(new_id(CollectorId), T0 + timedelta(seconds=9))
    ends = (later.failed(T0, "no"), later.succeeded(T0, RESULT))
    assert {op.finished_at for op in ends} == {T0 + timedelta(seconds=9)}
    given_up = (queued.expired(early, "late"), queued.cancelled(early, "alice"))
    assert {op.finished_at for op in given_up} == {queued.requested_at}


def test_disc003_refusal_and_requester_names() -> None:
    """DISC-003, SEC-018: who may be rediscovered; names are stored on one bounded line.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    snmp = s.device(credential_ref="lab")
    gated = ReachabilityStrategy.ICMP_GATED
    assert refusal(snmp, gated) is None
    assert refusal(replace(snmp, own_admin_state=AdminState.MAINTENANCE), gated) is None
    assert "icmp_only" in (refusal(snmp, ReachabilityStrategy.ICMP_ONLY) or "")
    assert refusal(replace(snmp, reachability=ReachabilityStrategy.SNMP_FALLBACK),
                   ReachabilityStrategy.ICMP_ONLY) is None  # fmt: skip
    assert clean_actor(" local:root\t") == "local:root"
    assert clean_actor("\x00") == "unknown"
    assert len(clean_actor("a" * 400)) == 128
    config = EffectiveConfig({"polling": {"reachability_strategy": "icmp_only"}})
    uow = memory_uow_factory()
    quiet = operation_service(uow, ManualClock(T0), config)
    with uow() as tx:
        tx.devices.add(snmp)
        tx.commit()
    with pytest.raises(Exception, match="icmp_only"):
        quiet.request_rediscovery(snmp.id, actor="alice")
    odd = operation_service(uow, ManualClock(T0), EffectiveConfig({"polling": {
        "reachability_strategy": "sometimes"}}))  # fmt: skip
    assert odd.request_rediscovery(snmp.id, actor="alice").created


def test_a_racing_request_follows_the_winners_operation(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.32: a request that loses the one-active race answers with the winner's operation.

    Args:
        monkeypatch: Makes the first write collide.

    Returns:
        None

    Raises:
        None
    """
    uow, clock = memory_uow_factory(), ManualClock(T0)
    device = s.device(credential_ref="lab")
    winner = operation(device.id, requested_at=T0)
    with uow() as tx:
        tx.devices.add(device)
        tx.commit()
    service = OperationService(uow, clock)

    real, tries = service._batch, []

    def collide(*args: Any) -> object:
        """Store the winner and fail as the losing write would; then run as usual.

        Args:
            *args: The batch's arguments.

        Returns:
            object: The real batch, on the retry.

        Raises:
            DuplicateError: The first time.
        """
        if tries:
            return real(*args)
        tries.append(1)
        with uow() as tx:
            tx.operations.add(winner)
            tx.commit()
        raise DuplicateError("operation", "active device", device.id)

    monkeypatch.setattr(service, "_batch", collide)
    asked = service.request_rediscovery(device.id, actor="alice")
    assert (asked.operation, asked.created) == (winner, False)


def test_expiry_leaves_a_claimed_operation_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.32: if a collector claims a stale operation as it expires, the claim wins.

    Args:
        monkeypatch: Makes the expiry's commit collide.

    Returns:
        None

    Raises:
        None
    """
    uow, clock = memory_uow_factory(), ManualClock(T0)
    device, east = s.device(credential_ref="lab"), s.collector()
    stale = operation(device.id, requested_at=T0)
    with uow() as tx:
        tx.devices.add(device)
        tx.collectors.add(east)
        tx.operations.add(stale)
        tx.commit()
    clock.advance(limits.PICKUP_LIMIT + timedelta(seconds=1))
    runs = CollectorOperations(uow, clock, east.id)
    service = OperationService(uow, clock)

    def claimed_meanwhile(_tx: MetadataUnitOfWork, _cutoff: object) -> bool:
        """Let the collector claim just after the queue was seen standing still.

        Args:
            _tx: The unit of work.
            _cutoff: One pickup limit ago.

        Returns:
            bool: False: the queue stood still when it was read.

        Raises:
            None
        """
        assert runs.claim(stale) is not None
        return False

    monkeypatch.setattr(service_module, "queue_moving", claimed_meanwhile)
    assert service.expire_stale() == 0
    with uow() as tx:
        kept = tx.operations.get(stale.id)
    assert kept is not None
    assert kept.state is OperationState.RUNNING
    with uow() as tx, pytest.raises(ConflictError):
        tx.operations.update(stale.expired(T0, "late"))  # the version moved with the claim


def test_e49_a_cancel_and_a_claim_at_once_have_one_winner() -> None:
    """E.49, E.32 #2: one conditional write each; the loser sees the winner's state.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, clock = memory_uow_factory(), ManualClock(T0)
    device, east = s.device(credential_ref="lab"), new_id(CollectorId)
    with factory() as uow:
        uow.devices.add(device)
        uow.commit()
    service = OperationService(factory, clock)
    first = service.request_rediscovery(device.id, actor="olivia").operation
    runs = CollectorOperations(factory, clock, east)
    claimed = runs.claim(first)  # the collector wins the race
    assert claimed is not None
    with pytest.raises(NotQueuedError, match=r"running: .* never stopped") as refused:
        service.cancel(first.id, actor="olivia")
    assert refused.value.operation.state is OperationState.RUNNING
    runs.finish(claimed, None, "the agent did not answer")
    second = service.request_rediscovery(device.id, actor="olivia").operation
    done = service.cancel(second.id, actor="  olivia ")  # the cancel wins: no claim after it
    assert (done.state, done.error, done.finished_at) == (OperationState.CANCELLED, "by olivia", T0)
    assert runs.claim(second) is None
    with pytest.raises(NotQueuedError, match=r"has ended \(cancelled\): only a queued one"):
        service.cancel(second.id, actor="olivia")
    with pytest.raises(NotFoundError):
        service.cancel(new_id(OperationId), actor="olivia")
    with factory() as uow:
        audit = [e for e in uow.audit.list_page(PageRequest()).items
                 if e.action == "device.rediscover.cancel"]  # fmt: skip
    assert [(e.actor, e.object_id) for e in audit] == [("olivia", device.id)]


def test_e49_a_claim_between_the_read_and_the_write_refuses_the_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.49, E.32 #2: the compare-and-set fails, the row is read again, its state is named.

    Args:
        monkeypatch: Hands the cancel the queued row that it read before the claim.

    Returns:
        None

    Raises:
        None
    """
    factory, clock = memory_uow_factory(), ManualClock(T0)
    device = s.device(credential_ref="lab")
    with factory() as uow:
        uow.devices.add(device)
        uow.commit()
    queued = OperationService(factory, clock).request_rediscovery(device.id, actor="o").operation
    assert CollectorOperations(factory, clock, new_id(CollectorId)).claim(queued) is not None
    real, reads = cancel_module._queued, iter([queued])
    monkeypatch.setattr(cancel_module, "_queued", lambda op, i: next(reads, None) or real(op, i))
    with pytest.raises(NotQueuedError, match="running"):
        cancel_module.cancel_queued(factory, clock, queued.id, "olivia", None)
    with factory() as uow:
        assert not [e for e in uow.audit.list_page(PageRequest()).items
                    if e.action == "device.rediscover.cancel"]  # fmt: skip
