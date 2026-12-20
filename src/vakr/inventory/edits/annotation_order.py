"""Set the number that orders many interfaces of one device, audited (LIFE-007, E.49 #12).

``set_order`` gives 1 to ``MAX_TIER_INTERFACES`` interfaces of one device a
number from 0 to 1,000,000, or clears it, in one unit of work, all or nothing:
the number boxes of a device's page and ``vakr interface order``. The
number orders an interface inside its tier, after sticky and WAN circuits
(E.42 #4). An interface that ``inventory.toml`` governs is refused by its
place in the request (META-008): the file keeps setting ``display_rank``.
Each changed interface gets one ``interface.annotate`` audit event (SEC-018).

Dependencies:
    vakr.inventory.edits.annotation_tiers: ``change_many``, shared with the tier change.

Safety:
    Synchronous: the API calls it in a worker thread. One read of the device's
    interfaces, and at most ``MAX_TIER_INTERFACES`` writes.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.domain.ids import DeviceId, new_id
    >>> from vakr.ports.clock import SystemClock
    >>> set_order(memory_uow_factory(), SystemClock(), new_id(DeviceId), [], actor="doc")
    Traceback (most recent call last):
    ...
    vakr.domain.errors.ValidationError: name 1 to 1000 interfaces
"""

from collections.abc import Sequence

from vakr.domain.ids import DeviceId, InterfaceId
from vakr.inventory.edits.annotation_tiers import change_many
from vakr.inventory.edits.bulk import TagOutcome
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory


def set_order(metadata: MetadataUnitOfWorkFactory, clock: Clock, device_id: DeviceId,
              numbers: Sequence[tuple[InterfaceId, int | None]], *, actor: str,
              request_id: str | None = None) -> TagOutcome:  # fmt: skip
    """Set or clear the number of interfaces of one device, all or nothing (E.49 #12).

    Args:
        metadata: Opens metadata units of work.
        clock: Time source for ``updated_at`` and the audit events.
        device_id: The device.
        numbers: 1 to ``MAX_TIER_INTERFACES`` distinct interfaces of it, each with
            its number, or ``None`` to clear it.
        actor: Who changes them.
        request_id: The API request, if any.

    Returns:
        TagOutcome: Which interfaces changed, and which had the number already.

    Raises:
        ValidationError: Too many or too few interfaces, one named twice, or a number
            outside 0 to 1,000,000 (422).
        NotFoundError: The device, or an interface of it, does not exist (404).
        FileManagedError: ``inventory.toml`` governs some of them (409).
    """
    wanted = dict(numbers)
    return change_many(metadata, clock, device_id, [i for i, _ in numbers],
                       ("display_rank", lambda i: wanted[i.id]),
                       who=(actor, request_id))  # fmt: skip
