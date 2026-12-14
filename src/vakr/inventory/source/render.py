"""The plan of a bundle as text and as JSON, in the form of the file's plan (META-018).

Dependencies:
    vakr.inventory.source.plan_model: The plan.

Safety:
    A name from hirdir may hold a control character; it is shown as ``?``.

Example:
    >>> source_lines(SourcePlan("hirdir", None))
    ['hirdir: no changes']
"""

from typing import Any

from vakr.inventory.source.kept import stamp
from vakr.inventory.source.plan_model import SourcePlan


def plain(text: str) -> str:
    """Make a text safe for a terminal.

    Args:
        text: The text.

    Returns:
        str: The same, with ``?`` for each character that doesn't print.

    Raises:
        None
    """
    return "".join(c if c.isprintable() else "?" for c in text)


def source_lines(plan: SourcePlan, when: str = "") -> list[str]:
    """Render a plan as text lines.

    Args:
        plan: The plan.
        when: When hirdir wrote the bundle, in the master time zone (TIME-002).

    Returns:
        list[str]: The summary, the changes, what waits, and the notes.

    Raises:
        None
    """
    lines = [f"{plan.source}{f' (bundle of {when})' if when else ''}: {plan.summary}"]
    lines += [f"  {c.step.value} {c.kind} {c.name}" + (f": {'; '.join(c.details)}" if c.details
              else "") for c in plan.changes]  # fmt: skip
    if plan.waiting:
        lines.append(f"waiting ({len(plan.waiting)} not applied yet):")
        lines += [f"  {w.kind} {w.name}: {w.reason}" for w in plan.waiting]
    if plan.notes:
        lines.append(f"to know ({len(plan.notes)}):")
        lines += [f"  {n.kind} {n.name}: {n.text}" for n in plan.notes]
    return [plain(line) for line in lines]


def source_dict(plan: SourcePlan) -> dict[str, Any]:
    """Render a plan as JSON-compatible data.

    Args:
        plan: The plan.

    Returns:
        dict[str, Any]: ``source``, ``generated_at``, ``summary``, ``unchanged``, ``changes``,
        ``waiting`` and ``notes``.

    Raises:
        None
    """
    return {
        "source": plan.source,
        "generated_at": stamp(plan.generated_at) if plan.generated_at else None,
        "summary": plan.summary,
        "unchanged": plan.unchanged,
        "changes": [{"action": c.step.value, "kind": c.kind, "name": c.name,
                     "id": str(c.record.id), "details": list(c.details)}
                    for c in plan.changes],
        "waiting": [{"kind": w.kind, "name": w.name, "hid": w.hid, "reason": w.reason}
                    for w in plan.waiting],
        "notes": [{"kind": n.kind, "name": n.name, "text": n.text} for n in plan.notes],
    }  # fmt: skip
