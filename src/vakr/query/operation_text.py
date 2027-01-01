"""Operator words for admin operations: where one is, or how it ended (API-011, DISC-T03).

``vakr inventory rediscover --wait``, ``vakr device check``, ``vakr inventory
operations``, and the overview's rediscovery events (12.2 item 7) say the
same thing the same way.

Dependencies:
    vakr.domain.operations: The record, its result, and a check's answers.
    vakr.query.text: Times.

Safety:
    Pure; operations hold no secret.

Example:
    >>> from vakr.domain.operations import OperationResult
    >>> result_words(OperationResult(24, new=1, missing=2, duration_ms=1800))
    '24 interfaces, 1 new, 0 renumbered, 2 missing, 0 identity reviews opened in 1.8 s'
"""

from collections.abc import Mapping

from vakr.domain.ids import CollectorId
from vakr.domain.operations import CheckAnswer, Operation, OperationResult
from vakr.domain.plurals import counted
from vakr.inventory.source.render import plain
from vakr.query.text import milliseconds, uptime_text

_MAX_SHOWN = 80
"""Characters of a device's text in one line: a description is often a whole paragraph."""


def result_words(result: OperationResult) -> str:
    """Describe a rediscovery's result in one line.

    Args:
        result: The counts.

    Returns:
        str: Interfaces, identity changes, reviews, and duration; capability
        changes and incompleteness only when there are any.

    Raises:
        None
    """
    words = (f"{counted(result.interfaces, 'interface')}, {result.new} new, "
             f"{result.renumbered} renumbered, {result.missing} missing, "
             f"{result.reviews_opened} identity reviews opened")  # fmt: skip
    if result.capability_changes:
        words += f", {result.capability_changes} capability changes"
    if result.partial:
        words += " (partial: some table came back incomplete)"
    return f"{words} in {result.duration_ms / 1000:.1f} s"


def answer_words(answer: CheckAnswer) -> str:
    """Say what one collector found in a check, or why it found nothing (MPOS-011).

    Args:
        answer: The answer.

    Returns:
        str: Such as ``ping 0.90 ms; SNMP 12.0 ms: edge1, up 14 d 6 h``, with the reason where
        there is no answer. What a device says of itself is on one line, and a character that
        could drive a terminal is a question mark.

    Raises:
        None
    """
    if answer.ping is None or answer.snmp is None:
        return f"no answer of this collector: {answer.error}"
    ping, snmp = answer.ping, answer.snmp
    if ping.rtt_us is None:
        words = f"no ping ({ping.error})"
    else:
        tries = f" at ping {ping.sent}" if ping.sent > 1 else ""
        words = f"ping {milliseconds(ping.rtt_us)}{tries}"
    if snmp.rtt_us is None:
        return f"{words}; no SNMP ({snmp.error})"
    up = None if snmp.uptime_ticks is None else f"up {uptime_text(snmp.uptime_ticks)}"
    said = [_shown(part) for part in (snmp.name, up, snmp.description, snmp.object_id) if part]
    return f"{words}; SNMP {milliseconds(snmp.rtt_us)}: {', '.join(said) or 'no value'}"


def _shown(text: str) -> str:
    """Put a device's text on one line, safe for a terminal.

    Args:
        text: The text.

    Returns:
        str: At most ``_MAX_SHOWN`` characters.

    Raises:
        None
    """
    line = plain(" ".join(text.split()))
    return line if len(line) <= _MAX_SHOWN else f"{line[: _MAX_SHOWN - 1]}…"


def check_lines(op: Operation, positions: Mapping[CollectorId, str]) -> list[str]:
    """List what each collector found in a check that has ended.

    Args:
        op: The check.
        positions: Each collector's position.

    Returns:
        list[str]: One line for each collector, with its position first.

    Raises:
        None
    """
    return [f"{positions.get(a.collector_id, a.collector_id)}: {answer_words(a)}"
            for a in op.answer]  # fmt: skip


def outcome_words(op: Operation, positions: Mapping[CollectorId, str] | None = None) -> str:
    """Say where an operation is, or how it ended.

    Args:
        op: The operation.
        positions: Each collector's position, for the answers of a check.

    Returns:
        str: Such as ``queued``, ``succeeded: 24 interfaces, ...``, or ``failed: why``.

    Raises:
        None
    """
    if op.answer:
        return f"{op.state.value}: {' | '.join(check_lines(op, positions or {}))}"
    if op.result is not None:
        return f"{op.state.value}: {result_words(op.result)}"
    if op.error is not None:
        return f"{op.state.value}: {op.error}"
    return op.state.value
