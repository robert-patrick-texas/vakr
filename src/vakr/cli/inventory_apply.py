"""Write hirdir's part of ``vakr inventory apply``, with a question before a large stop (E.43 #14).

The first try refuses a plan that would stop many devices. Then the person is
asked, and the second try may stop those devices and no others. So what is
written is what the person agreed to, also when the inventory changes meanwhile.
``--yes`` answers the question, but not for a bundle that came after the plan
which the person read.

Dependencies:
    vakr.inventory.source.apply_kept, brake: The writer, and what it may not do alone.

Safety:
    Without a terminal nobody can be asked, so the plan is refused unless ``--yes`` was given.

Example:
    $ sudo vakr inventory apply --yes
"""

import sys
from collections.abc import Callable
from datetime import datetime
from functools import partial
from pathlib import Path

from vakr.cli.inventory_support import local_actor
from vakr.inventory.source.apply_kept import apply_kept
from vakr.inventory.source.brake import HeldError, brake
from vakr.inventory.source.kept import SourceRecord
from vakr.inventory.source.plan_model import SourcePlan
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.rows import BundleError
from vakr.inventory.source.terms import Terms
from vakr.ports.clock import SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

NOTHING = "nothing of hirdir's was applied"


def newer_note(record: SourceRecord, bundle: Bundle, shown: Callable[[datetime], str]
               ) -> str | None:  # fmt: skip
    """Say that a pull brought another bundle since the person ran ``vakr inventory plan``.

    Args:
        record: What the node remembers.
        bundle: The bundle that is applied.
        shown: Writes a time in the master time zone (TIME-002).

    Returns:
        str | None: One sentence; ``None`` when it is the one planned last, or none was planned.

    Raises:
        None
    """
    if record.planned_from is None:
        return None
    planned = datetime.fromisoformat(record.planned_from)
    if bundle.generated_at <= planned:
        return None
    return (f"this bundle is newer than the one that you planned last, of {shown(planned)}; "
            "a pull brought it since")  # fmt: skip


def write_by_hand(state_dir: Path, factory: MetadataUnitOfWorkFactory, bundle: Bundle,
                  terms: Terms, percent: int, *, yes: bool, note: str | None
                  ) -> SourcePlan:  # fmt: skip
    """Apply a bundle for a person, who is asked before many devices stop.

    Args:
        state_dir: The state directory.
        factory: Opens units of work.
        bundle: What hirdir says.
        terms: What the configuration says.
        percent: The share of hirdir's devices that may stop without a question.
        yes: ``--yes``: the answer to the question.
        note: That the bundle is newer than the one planned last, if it is (``newer_note``).

    Returns:
        SourcePlan: What was written.

    Raises:
        ValueError: If the person said no, nobody could be asked, or a newer bundle was
            applied meanwhile; nothing is written.
        DomainError: If storage refuses a write; nothing is written.
    """
    write = partial(apply_kept, state_dir, factory, bundle, terms, local_actor(), SystemClock())
    if yes and note is None:
        return write(lambda _: None)
    try:
        return write(lambda plan: brake(plan, percent))
    except HeldError as exc:
        asked = exc
    if yes:
        raise ValueError(f"{NOTHING}: {asked}, and {note}. Read `vakr inventory plan` again, then "
                         "run `vakr inventory apply --yes`")  # fmt: skip
    if not (sys.stdin and sys.stdin.isatty()):
        raise ValueError(f"{NOTHING}: {asked}. Read `vakr inventory plan`, then run "
                         "`vakr inventory apply --yes`")  # fmt: skip
    if not _agrees(asked, note):
        raise ValueError(NOTHING)
    try:
        return write(lambda plan: brake(plan, percent, asked.stops))
    except BundleError:
        raise ValueError(f"{NOTHING}: a newer bundle was applied while you answered. Read "
                         "`vakr inventory plan` again") from None  # fmt: skip
    except HeldError as exc:
        raise ValueError(f"{NOTHING}: the inventory changed while you answered, and now {exc}. "
                         "Run the command again") from None  # fmt: skip


def _agrees(held: HeldError, note: str | None) -> bool:
    """Ask at the terminal, on standard error, so that ``--json`` stays JSON.

    Args:
        held: What the plan would stop.
        note: What the person should know, if anything.

    Returns:
        bool: Whether the person said yes.

    Raises:
        None
    """
    said = f"vakr: hirdir: {held}" + (f"\nvakr: hirdir: {note}" if note else "")
    print(f"{said}\nApply it? [y/N]: ", end="", file=sys.stderr, flush=True)
    try:
        return input().strip().lower() in ("y", "yes")
    except EOFError:
        return False
