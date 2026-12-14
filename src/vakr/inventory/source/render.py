"""The plan of a bundle, and its open matches, as text and as JSON (META-018, META-019).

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


def source_lines(plan: SourcePlan, when: str = "", *, brief: bool = False) -> list[str]:
    """Render a plan as text lines.

    Args:
        plan: The plan.
        when: When hirdir wrote the bundle, in the master time zone (TIME-002).
        brief: Only the summary and the changes, for a command that runs every hour.

    Returns:
        list[str]: The summary, the changes, what waits, and the notes.

    Raises:
        None
    """
    lines = [f"{plan.source}{f' (bundle of {when})' if when else ''}: {plan.summary}"]
    lines += [f"  {c.step.value} {c.kind} {c.name}" + (f": {'; '.join(c.details)}" if c.details
              else "") for c in plan.changes]  # fmt: skip
    if plan.waiting and not brief:
        lines.append(f"waiting ({len(plan.waiting)} not applied yet):")
        lines += [f"  {w.kind} {w.name}: {w.reason}" for w in plan.waiting]
    if plan.notes and not brief:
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


def match_lines(plan: SourcePlan) -> list[str]:
    """Render the first matches that wait for a person.

    Args:
        plan: The plan.

    Returns:
        list[str]: One line for each, what would change under it, and what to run.

    Raises:
        None
    """
    unclear = [w for w in plan.waiting if w.choice]
    if not plan.proposals and not unclear:
        return ["no match to confirm"]
    lines = [f"to confirm ({len(plan.proposals)}):"] if plan.proposals else []
    for p in plan.proposals:
        lines.append(f"  {p.kind} {p.name} is vakr's {p.label}? The same {p.agrees}")
        lines += [f"      {change}" for change in p.differs]
        lines.append(f"      vakr inventory match {p.hid}")
    if any(p.kind != "circuit" for p in plan.proposals):
        lines.append("  if the two are not the same: vakr inventory match --new HID")
    if unclear:
        lines.append(f"to choose ({len(unclear)}):")
        lines += [f"  {w.kind} {w.name}: {w.reason}" for w in unclear]
    if sure := sum(p.sure for p in plan.proposals):
        of = f"{sure} of {len(plan.proposals)}"
        lines.append(f"`vakr inventory match --all` confirms {of}: those where only the name "
                     "differs, or where vakr has no value")  # fmt: skip
    return [plain(line) for line in lines]


def match_dict(plan: SourcePlan) -> dict[str, Any]:
    """Render the first matches as JSON-compatible data.

    Args:
        plan: The plan.

    Returns:
        dict[str, Any]: ``proposals`` and ``choices``.

    Raises:
        None
    """
    return {
        "proposals": [{"kind": p.kind, "name": p.name, "hid": p.hid, "id": str(p.record.id),
                       "label": p.label, "agrees": p.agrees, "differs": list(p.differs),
                       "sure": p.sure} for p in plan.proposals],
        "choices": [{"kind": w.kind, "name": w.name, "hid": w.hid, "reason": w.reason}
                    for w in plan.waiting if w.choice],
    }  # fmt: skip
