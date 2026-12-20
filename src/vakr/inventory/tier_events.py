"""Audit events of a move into or out of Ignored (E.45 #23, #25, E.48 #26).

The gaps report judges an interface from its last ``interface.unignore`` event,
so the time it was ignored is no gap. A keyword can now ignore an interface,
so every write that can move the tier that counts notes each move, with one
rule (``tier_action``): a keyword change on the Keywords page, a discovery that
reads a changed description, a file apply, a claim and hirdir's apply. The
tier edits name their own event with the same rule.

Dependencies:
    vakr.domain: Audit events and interfaces.
    vakr.inventory.plan_model: The tiers named in a summary with no reason given.

Safety:
    The summary holds the interface's name and a reason, each cut to ``SHOWN``
    characters; a name comes from a device and is untrusted.

Example:
    >>> SHOWN
    64
"""

from datetime import datetime

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome, InterestClass
from vakr.domain.ids import AuditEventId, new_id
from vakr.domain.interfaces import Interface
from vakr.inventory.plan_model import diff
from vakr.ports.metadata import MetadataUnitOfWork

SHOWN = 64
"""Characters of an interface name or a keyword that an audit summary keeps."""


def tier_action(had: InterestClass | None, mark: InterestClass | None) -> str:
    """Name the audit action of a change of an interface's tier (E.45 #23).

    It compares the tier that counts, not the mark: a keyword can ignore an
    interface too, so a mark of Primary on it ends its Ignored (E.48).

    Args:
        had: The tier before.
        mark: The tier after.

    Returns:
        str: ``interface.ignore``, ``interface.unignore``, or ``interface.annotate``.

    Raises:
        None
    """
    if (had is InterestClass.IGNORED) == (mark is InterestClass.IGNORED):
        return "interface.annotate"
    return "interface.ignore" if mark is InterestClass.IGNORED else "interface.unignore"


def note_tier_move(uow: MetadataUnitOfWork, had: Interface, now: Interface, *, actor: str,
                   at: datetime, why: str | None = None) -> None:  # fmt: skip
    """Add ``interface.ignore`` or ``interface.unignore`` when a write moves Ignored.

    Args:
        uow: The open unit of work.
        had: The interface before the write.
        now: The interface after it.
        actor: Who writes.
        at: When (UTC).
        why: The reason, such as ``by keyword shutdown``; ``None`` names the tiers.

    Returns:
        None

    Raises:
        DuplicateError: Never in practice; IDs are new.
    """
    action = tier_action(had.interest, now.interest)
    if action == "interface.annotate":
        return
    why = why or "; ".join(diff([("interest", had.interest, now.interest)]))
    summary = f"{(now.if_name or now.if_descr)[:SHOWN]}: {why[:SHOWN]}"
    uow.audit.append(AuditEvent(new_id(AuditEventId), at, actor, action, "interface", now.id,
                                AuditOutcome.SUCCESS, summary))  # fmt: skip
