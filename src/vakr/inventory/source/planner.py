"""Work out what taking a bundle would change (META-018, blueprint E.43).

The kinds of record are worked out in the order in which they need each other:
regions, sites, devices, circuits. Then the places that hirdir ended are
retired, where nothing is left in them. What vakr should hold is compared with
what it has, and each difference is a change of the plan.

Dependencies:
    vakr.inventory.source: The draft, its four parts, and the comparison (``changes``).

Safety:
    Pure: storage was read before, and nothing is written here. The same bundle and
    the same storage give the same plan, but for the IDs of new records.

Example:
    >>> from vakr.inventory.source.stored import Stored
    >>> empty = Bundle("hirdir", "0.9.20", datetime(2026, 12, 13))
    >>> make_source_plan(empty, Stored(), Terms(), datetime(2026, 12, 13)).changes
    ()
"""

from datetime import datetime

from vakr.domain.source import HIRDIR
from vakr.inventory.source.changes import compared
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.end_places import end_places
from vakr.inventory.source.plan_model import SourcePlan
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.settle import POLLED
from vakr.inventory.source.stored import Stored
from vakr.inventory.source.terms import Terms
from vakr.inventory.source.want_circuits import want_circuits
from vakr.inventory.source.want_devices import want_devices
from vakr.inventory.source.want_places import want_regions, want_sites

ORDER = ("region", "site", "device", "circuit")


def make_source_plan(bundle: Bundle, stored: Stored, terms: Terms, now: datetime) -> SourcePlan:
    """Compare a bundle with storage.

    Args:
        bundle: What hirdir says; it passed ``bundle.check_pull``.
        stored: What vakr has.
        terms: What the configuration says.
        now: The time of a new record (UTC).

    Returns:
        SourcePlan: The changes in the order in which they are written, and what waits.

    Raises:
        None
    """
    draft = Draft(bundle, stored, terms)
    want_regions(draft)
    want_sites(draft)
    want_devices(draft, now)
    want_circuits(draft)
    end_places(draft)
    changes, unchanged = [], 0
    for change in compared(draft):
        if change is None:
            unchanged += 1
        else:
            changes.append(change)
    passing = {c.record.id for c in changes if c.kind == "device"}  # all hirdir's after it
    polled = sum(d.admin_state in POLLED and (d.managed_by == HIRDIR or d.id in passing)
                 for d in stored.devices.values())  # fmt: skip
    waiting = sorted(draft.waiting.values(), key=lambda w: ORDER.index(w.kind))
    proposals = sorted(draft.matches.proposals.values(), key=lambda p: ORDER.index(p.kind))
    return SourcePlan(bundle.producer, bundle.generated_at, tuple(changes), tuple(waiting),
                      tuple(draft.notes), unchanged, tuple(proposals), draft.matches.new,
                      frozenset(r.id for kind in ORDER[:3] for r in draft.free(kind)),
                      polled)  # fmt: skip
