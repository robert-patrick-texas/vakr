"""Set the number that orders many interfaces of one device, audited (LIFE-007, E.49 #12).

``set_order`` gives 1 to ``MAX_TIER_INTERFACES`` interfaces of one device a
number from 0 to 1,000,000, or clears it, in one unit of work, all or nothing:
the number boxes of a device's page and ``vakr interface order``. The
number orders an interface inside its tier, after sticky and WAN circuits
(E.42 #4). An interface that ``inventory.toml`` governs is refused by its
place in the request (META-008): the file keeps setting ``display_rank``.
Each changed interface gets one ``interface.annotate`` audit event (SEC-018).
A caller that names the numbers it saw is refused whole where a stored number
differs, so nobody undoes another person's order without a word (E.56 #18).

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

from collections.abc import Mapping, Sequence

from vakr.domain.errors import DomainError, NotFoundError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.inventory.edits.annotation_tiers import change_many
from vakr.inventory.edits.bulk import TagOutcome
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory


class OrderChangedError(DomainError):
    """Someone changed the order after the caller read it (E.56 #18).

    Attributes:
        interfaces: Each interface whose stored number differs from the one seen.
    """

    def __init__(self, device: str, changed: Sequence[Interface]) -> None:
        """Create the error.

        Args:
            device: The device's name.
            changed: The interfaces whose number differs, at least one.

        Returns:
            None

        Raises:
            None
        """
        first = changed[0].if_name or changed[0].if_descr
        more = f" and {len(changed) - 1} more" if len(changed) > 1 else ""
        super().__init__(f"someone else changed the order of {device} ({first}{more}); "
                         "read it again, then change it")  # fmt: skip
        self.interfaces = tuple(i.id for i in changed)


def _refuse_unseen(seen: Mapping[InterfaceId, int | None], device: str,
                   mine: Mapping[InterfaceId, Interface]) -> None:  # fmt: skip
    """Refuse a change that rests on numbers which are no longer stored (E.56 #18).

    Args:
        seen: The numbers that the caller read.
        device: The device's name.
        mine: Its interfaces by ID.

    Returns:
        None

    Raises:
        NotFoundError: If the device has no such interface.
        OrderChangedError: If a stored number differs.
    """
    for interface_id in seen:
        if interface_id not in mine:
            raise NotFoundError("interface", interface_id)
    changed = [mine[i] for i, n in seen.items() if mine[i].annotation.display_rank != n]
    if changed:
        raise OrderChangedError(device, changed)


def set_order(metadata: MetadataUnitOfWorkFactory, clock: Clock, device_id: DeviceId,
              numbers: Sequence[tuple[InterfaceId, int | None]], *, actor: str,
              request_id: str | None = None,
              seen: Mapping[InterfaceId, int | None] | None = None) -> TagOutcome:  # fmt: skip
    """Set or clear the number of interfaces of one device, all or nothing (E.49 #12).

    Args:
        metadata: Opens metadata units of work.
        clock: Time source for ``updated_at`` and the audit events.
        device_id: The device.
        numbers: 1 to ``MAX_TIER_INTERFACES`` distinct interfaces of it, each with
            its number, or ``None`` to clear it.
        actor: Who changes them.
        request_id: The API request, if any.
        seen: The numbers that the caller read, which must still be the stored ones;
            ``None`` checks nothing.

    Returns:
        TagOutcome: Which interfaces changed, and which had the number already.

    Raises:
        ValidationError: Too many or too few interfaces, one named twice, or a number
            outside 0 to 1,000,000 (422).
        NotFoundError: The device, or an interface of it, does not exist (404).
        FileManagedError: ``inventory.toml`` governs some of them (409).
        OrderChangedError: A stored number is not the one seen (409).
    """
    wanted = dict(numbers)
    return change_many(metadata, clock, device_id, [i for i, _ in numbers],
                       ("display_rank", lambda i: wanted[i.id]),
                       lambda device, _, mine: _refuse_unseen(seen or {}, device, mine),
                       who=(actor, request_id))  # fmt: skip
