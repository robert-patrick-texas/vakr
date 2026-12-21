"""Store the tier that policy rules give an interface, so the pages count it (META-012, E.52).

The collector works out every interface's rules each time it plans a device
(``build_plan``). So a plan is where a change of ``policies.toml``, a tag, a
site or a description reaches the rules. ``record_rule_tiers`` stores the
interfaces whose tier from the rules moved, in one unit of work, through
``update_observed``, as discovery stores what it finds. The write moves the
metadata change counter, so the collectors plan once more and find nothing
to write. A peer never writes: it copies the primary's rows (ADR-024). A rule
never ignores an interface (E.48 #20), so no write here moves one into or out
of Ignored, and none needs E.45 #23's audit event.

Dependencies:
    vakr.ports.metadata: Units of work.

Safety:
    Bounded by one device's interfaces (E.29). A write that meets another
    writer, or a store that fails, is dropped and logged; the plan stands.
    The caller then moves its own change counter, so the next plan tries
    again even when nothing else changed (``InventoryService.poll_plan``).

Example:
    >>> record_rule_tiers(factory, moved, now)  # doctest: +SKIP
    3
"""

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime

from vakr.domain.errors import ConflictError, StorageError
from vakr.domain.interfaces import Interface
from vakr.ports.metadata import MetadataUnitOfWorkFactory

_LOG = logging.getLogger(__name__)


def record_rule_tiers(
    factory: MetadataUnitOfWorkFactory, moved: Sequence[Interface], now: datetime
) -> int:
    """Store each interface with the tier its rules give now, in one unit of work.

    Args:
        factory: Opens units of work.
        moved: The interfaces as the plan read them, each with its new ``rule_interest``.
        now: When (UTC).

    Returns:
        int: How many were stored; 0 when another writer came first or the store failed.

    Raises:
        None
    """
    try:
        with factory() as uow:
            for interface in moved:
                uow.interfaces.update_observed(
                    replace(interface, updated_at=max(now, interface.updated_at))
                )
            uow.commit()
    except (ConflictError, StorageError) as exc:  # the plan stands; the caller plans again
        _LOG.warning("rule tiers not stored: %s", type(exc).__name__,
                     extra={"event_id": "inventory.rule_tiers_unsaved"})  # fmt: skip
        return 0
    return len(moved)
