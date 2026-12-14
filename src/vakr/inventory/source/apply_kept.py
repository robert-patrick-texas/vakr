"""Apply the kept bundle, one apply at a time, and remember it (META-018, E.43 #2, #14).

A person may take minutes to answer a question, and the timer may pull and apply
a newer bundle meanwhile. So the rule that no bundle is older than the one
applied last is checked again here, right before the write, while no other apply
can run.

Dependencies:
    vakr.inventory.source.apply, kept, pull: The writer, the lock and the record.

Safety:
    The lock is held for the write and its record alone, never while a person is asked.

Example:
    >>> plan = apply_kept(state_dir, factory, bundle, terms, "cli:netops", clock, check)
    ... # doctest: +SKIP
"""

from collections.abc import Callable
from pathlib import Path

from vakr.inventory.source.apply import apply_bundle
from vakr.inventory.source.files import applying
from vakr.inventory.source.kept import read_record
from vakr.inventory.source.plan_model import SourcePlan
from vakr.inventory.source.pull import applied, not_older
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.terms import Terms
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory


def apply_kept(state_dir: Path, factory: MetadataUnitOfWorkFactory, bundle: Bundle, terms: Terms,
               actor: str, clock: Clock, check: Callable[[SourcePlan], None]
               ) -> SourcePlan:  # fmt: skip
    """Apply a bundle that this node keeps or kept, unless a newer one was applied since.

    Args:
        state_dir: The state directory.
        factory: Opens units of work.
        bundle: What hirdir says.
        terms: What the configuration says.
        actor: Who applies.
        clock: Time source.
        check: Looks at the plan before anything is written, and raises to refuse it.

    Returns:
        SourcePlan: What was written, and what waits.

    Raises:
        BundleError: If a newer bundle was applied meanwhile; nothing is written.
        ValueError: If the node can't take the lock.
        Exception: What ``check`` raises; nothing is written.
        DomainError: If storage refuses a write; nothing is written.
    """
    with applying(state_dir):
        not_older(bundle, read_record(state_dir))
        plan = apply_bundle(factory, bundle, terms, actor, clock, check)
        applied(state_dir, clock, actor, bundle, len(plan.waiting))
    return plan
