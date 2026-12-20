"""Requesting and following admin operations: the API's and the CLI's side (DISC-003, API-011).

``OperationService.request_many`` is what the device list's **Discover now**,
``POST /api/v1/devices/rediscovery`` and ``vakr device rediscover`` call;
``request_rediscovery`` is the same for one device, for ``POST
/api/v1/devices/{uuid}/rediscovery`` and ``vakr inventory rediscover``. It
checks that a collector would discover each device at all (all or none,
E.48), keeps a device's operation that is already queued or running instead
of a second one (coalescing), refuses beyond ``MAX_ACTIVE``, and otherwise
stores one ``queued`` operation per device with one audit record for the
request, in one transaction (SEC-018). It never waits for the discovery
(DISC-010): a collector runs it. ``cancel`` takes back one that is still
queued (``cancel``, E.49).

Requests and reads give stale queued operations up first (``expired`` after
``PICKUP_LIMIT`` with no claim at all), so a stopped collector shows as such
instead of as an operation queued forever.

Dependencies:
    vakr.domain: Operations, audit events, errors.
    vakr.operations.limits, rules, batch, cancel: The bounds, who may be rediscovered,
        batches, cancels.
    vakr.ports: The metadata unit of work and the clock.

Safety:
    Synchronous and blocking; the API calls it in a worker thread. Bounded:
    at most ``MAX_BATCH`` devices, read by key in one unit of work. The audit
    summary holds device names, counts and operation IDs only.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.ports.clock import SystemClock
    >>> OperationService(memory_uow_factory(), SystemClock()).expire_stale()
    0
"""

from collections.abc import Sequence

from vakr.domain.enums import ReachabilityStrategy
from vakr.domain.errors import ConflictError, DuplicateError, NotFoundError, ValidationError
from vakr.domain.ids import DeviceId, OperationId, new_id
from vakr.domain.operations import Operation, OperationKind, OperationState
from vakr.domain.paging import Page, PageRequest
from vakr.operations import limits
from vakr.operations.batch import (
    Batch,
    BatchRefusedError,
    audit_event,
    distinct,
    queue_moving,
    refusals,
)
from vakr.operations.cancel import cancel_queued
from vakr.operations.rules import RefusedError, Requested, clean_actor
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory, OperationFilter


class OperationService:
    """Admin operations as the API and the CLI see them."""

    def __init__(
        self,
        uow_factory: MetadataUnitOfWorkFactory,
        clock: Clock,
        *,
        default_strategy: ReachabilityStrategy = ReachabilityStrategy.ICMP_GATED,
    ) -> None:
        """Bind the service to the metadata store.

        Args:
            uow_factory: Opens units of work.
            clock: Time source.
            default_strategy: ``polling.reachability_strategy``.

        Returns:
            None

        Raises:
            None
        """
        self._factory, self._clock, self._default = uow_factory, clock, default_strategy

    @property
    def default_strategy(self) -> ReachabilityStrategy:
        """Return ``polling.reachability_strategy``, which ``refusal`` needs.

        Args:
            None

        Returns:
            ReachabilityStrategy: The strategy of devices without an override.

        Raises:
            None
        """
        return self._default

    def request_rediscovery(
        self, device_id: DeviceId, *, actor: str, request_id: str | None = None
    ) -> Requested:
        """Queue a manual rediscovery, or return the one already active (DISC-003, DISC-010).

        Args:
            device_id: The device.
            actor: Who asks (SEC-018).
            request_id: API request ID for the audit record, if any.

        Returns:
            Requested: The operation and whether it is new.

        Raises:
            NotFoundError: If the device does not exist.
            RefusedError: If no collector would discover it, or ``MAX_ACTIVE`` are active.
            StorageError: If the metadata store fails.
        """
        try:
            done = self.request_many([device_id], actor=actor, request_id=request_id)
        except BatchRefusedError as exc:
            (why,) = exc.refused
            if not why.known:
                raise NotFoundError("device", device_id) from None
            raise RefusedError(why.reason) from None
        return Requested((done.queued or done.waiting)[0][0], created=bool(done.queued))

    def request_many(
        self, device_ids: Sequence[DeviceId], *, actor: str, request_id: str | None = None
    ) -> Batch:
        """Queue a manual rediscovery of 1 to ``MAX_BATCH`` devices, all or none (E.48).

        Args:
            device_ids: The devices; a repeated one counts once.
            actor: Who asks (SEC-018).
            request_id: API request ID for the audit record, if any.

        Returns:
            Batch: The new operations, and those already queued or running.

        Raises:
            ValidationError: Fewer than 1 or more than ``MAX_BATCH`` devices.
            BatchRefusedError: Any device is unknown or would not be discovered; nothing queued.
            RefusedError: The batch would pass ``MAX_ACTIVE``; nothing queued.
            StorageError: If the metadata store fails.
        """
        if not 1 <= len(distinct(device_ids)) <= limits.MAX_BATCH:
            raise ValidationError(f"name 1 to {limits.MAX_BATCH} devices", field="devices")
        self.expire_stale()  # a stale operation must not keep its device from a new one
        who = clean_actor(actor)
        try:
            return self._batch(device_ids, who, request_id)
        except DuplicateError, ConflictError:  # another writer won a race: its operation waits
            return self._batch(device_ids, who, request_id)

    def _batch(self, device_ids: Sequence[DeviceId], actor: str, rid: str | None) -> Batch:
        """Run one request in one unit of work.

        Args:
            device_ids: The devices, repeats included.
            actor: The cleaned requester name.
            rid: API request ID, if any.

        Returns:
            Batch: What it did.

        Raises:
            BatchRefusedError, RefusedError, StorageError: See ``request_many``.
            DuplicateError, ConflictError: If another request or a collector wrote first.
        """
        kind, now = OperationKind.REDISCOVERY, self._clock.now_utc()
        with self._factory() as uow:
            found = {i: uow.devices.get(i) for i in distinct(device_ids)}
            if refused := refusals(device_ids, found, self._default):
                raise BatchRefusedError(refused)
            devices = [d for d in found.values() if d is not None]
            active = {d.id: uow.operations.active_for_device(d.id, kind) for d in devices}
            fresh = [d for d in devices if active[d.id] is None]
            if fresh and uow.operations.count_active() + len(fresh) > limits.MAX_ACTIVE:
                raise RefusedError(f"{limits.MAX_ACTIVE} operations are already queued or "
                                   "running; wait for some to finish (Appendix E.32)")  # fmt: skip
            queued = []
            for d in fresh:
                op = Operation(new_id(OperationId), kind, d.id, OperationState.QUEUED, actor, now)
                uow.operations.add(op)
                queued.append((op, d.name))
            done = Batch(tuple(queued), tuple((op, d.name) for d in devices
                                              if (op := active[d.id]) is not None))  # fmt: skip
            uow.audit.append(audit_event(done, devices, actor, rid, now))
            old = now - limits.KEEP_FINISHED
            uow.operations.purge_finished(before=old, keep=limits.MAX_FINISHED,
                                          limit=limits.PURGE_BATCH)  # fmt: skip
            uow.commit()
        return done

    def cancel(
        self, operation_id: OperationId, *, actor: str, request_id: str | None = None
    ) -> Operation:
        """Cancel a queued rediscovery, after giving up stale ones (E.49).

        Args:
            operation_id: The operation.
            actor: Who asks (SEC-018).
            request_id: API request ID for the audit record, if any.

        Returns:
            Operation: The cancelled operation.

        Raises:
            NotFoundError: If there is no such operation.
            NotQueuedError: If it is running or has ended; a running discovery is never stopped.
            StorageError: If the metadata store fails.
        """
        self.expire_stale()  # a stale operation is expired, as every read shows it
        return cancel_queued(self._factory, self._clock, operation_id, actor, request_id)

    def get(self, operation_id: OperationId) -> Operation | None:
        """Return one operation, after giving up stale queued ones.

        Args:
            operation_id: Its UUID.

        Returns:
            Operation | None: The operation, or ``None``.

        Raises:
            StorageError: If the metadata store fails.
        """
        return self.get_many([operation_id]).get(operation_id)

    def get_many(self, operation_ids: Sequence[OperationId]) -> dict[OperationId, Operation]:
        """Return operations by ID, after giving up stale queued ones once.

        Args:
            operation_ids: At most ``MAX_BATCH`` IDs.

        Returns:
            dict[OperationId, Operation]: The operations that exist.

        Raises:
            StorageError: If the metadata store fails.
        """
        self.expire_stale()
        with self._factory() as uow:
            return {i: op for i in operation_ids if (op := uow.operations.get(i)) is not None}

    def page(self, page: PageRequest, where: OperationFilter | None = None) -> Page[Operation]:
        """List operations newest first, after giving up stale queued ones.

        Args:
            page: Limit and cursor.
            where: Device and state filter.

        Returns:
            Page[Operation]: The page.

        Raises:
            ValidationError: If the cursor is invalid.
            StorageError: If the metadata store fails.
        """
        self.expire_stale()
        with self._factory() as uow:
            return uow.operations.list_page(page, where)

    def expire_stale(self) -> int:
        """Give up queued operations when no collector claimed any within ``PICKUP_LIMIT``.

        Args:
            None

        Returns:
            int: Operations that expired now.

        Raises:
            StorageError: If the metadata store fails.
        """
        now = self._clock.now_utc()
        cutoff = now - limits.PICKUP_LIMIT
        with self._factory() as uow:
            stale = [o for o in uow.operations.queued(limit=limits.MAX_ACTIVE)
                     if o.requested_at <= cutoff]  # fmt: skip
            if not stale or queue_moving(uow, cutoff):
                return 0
            expired = 0
            for op in stale:
                try:
                    uow.operations.update(op.expired(now, limits.EXPIRED_REASON))
                    expired += 1
                except ConflictError:  # a collector claimed it a moment ago
                    continue
            try:
                uow.commit()
            except ConflictError:  # claimed meanwhile; the next read tries again
                return 0
        return expired
