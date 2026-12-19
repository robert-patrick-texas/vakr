r"""Show which object sets a device takes, and why, as text or JSON (POLICY-004).

``vakr policy explain`` prints this after the interfaces of each device in
its facts file. One structure, ``SetChoice``, feeds both forms.

Dependencies:
    vakr.policy.object_sets_match: The choices.

Safety:
    Pure. Values come from the facts file or the device; each is shown with
    ``repr``, so a control character cannot change the terminal.

Example:
    >>> from vakr.policy.object_sets_match import ChoiceReason, SetChoice
    >>> sets_text("sw1", (SetChoice("entity-physical", True, ChoiceReason.EVERY_DEVICE),))
    'object sets of sw1\n  entity-physical: read: every device takes it\n'
"""

from collections.abc import Sequence
from typing import Any

from vakr.domain.object_sets import MAX_SETS_PER_DEVICE
from vakr.policy.object_sets_match import ChoiceReason, SetChoice
from vakr.policy.trace import ConditionCheck


def _check(check: ConditionCheck) -> str:
    """Say what one condition tested and how it went.

    Args:
        check: The condition's result.

    Returns:
        str: Such as ``observed_form 'stack' matches 'exact:stack'``.

    Raises:
        None
    """
    field, patterns = check.field.value, ", ".join(map(repr, check.patterns))
    if check.matched:
        return f"{field} {check.value!r} matches {check.pattern!r}"
    seen = ", ".join(map(repr, check.values)) or "unknown"
    return f"{field} is {seen}, not {patterns}"


def _why(choice: SetChoice) -> str:
    """Say why a device takes a set or not.

    Args:
        choice: The choice.

    Returns:
        str: One line, without the set's name.

    Raises:
        None
    """
    if choice.reason is ChoiceReason.EVERY_DEVICE:
        return "read: every device takes it"
    if choice.reason is ChoiceReason.LEFT_OUT:
        return f"not read: left out by rule {choice.rule}"
    if choice.reason is ChoiceReason.OVER_LIMIT:
        return f"not read: a device takes at most {MAX_SETS_PER_DEVICE} sets (E.46)"
    if choice.table is not None:
        tests = "; ".join(_check(c) for c in choice.checks[choice.table])
        return f"read: match {choice.table + 1}: {tests}"
    failed = (next(c for c in t if not c.matched) for t in choice.checks)
    return "not read: " + "; ".join(f"match {i + 1}: {_check(c)}" for i, c in enumerate(failed))


def sets_text(device: str, choices: Sequence[SetChoice]) -> str:
    """Render one device's set choices as text.

    Args:
        device: The device's name.
        choices: Its choices.

    Returns:
        str: A heading and one line for each set.

    Raises:
        None
    """
    lines = [f"object sets of {device}"] + [f"  {c.name}: {_why(c)}" for c in choices]
    return "\n".join(lines) + "\n"


def sets_dict(device: str, choices: Sequence[SetChoice]) -> dict[str, Any]:
    """Render one device's set choices for JSON.

    Args:
        device: The device's name.
        choices: Its choices.

    Returns:
        dict[str, Any]: ``device`` and ``sets``, each with its reason and checks.

    Raises:
        None
    """
    return {"device": device, "sets": [{
        "name": c.name, "taken": c.taken, "reason": c.reason.value, "rule": c.rule,
        "match": None if c.table is None else c.table + 1, "why": _why(c),
        "checks": [[{"field": k.field.value, "patterns": list(k.patterns),
                     "values": list(k.values), "matched": k.matched} for k in t]
                   for t in c.checks],
    } for c in choices]}  # fmt: skip
