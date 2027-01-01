# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Write the sentences that say why a long test is due or not, and how long a run took.

Dependencies:
    longtests_record, longtests_model: A run, and an area of the map.

Safety:
    Pure.

Example:
    >>> age(7200.0)
    '2 h'
"""

from collections.abc import Sequence
from datetime import datetime

from longtests_model import Area
from longtests_record import Run


def age(seconds: float) -> str:
    """Write a length of time in its largest unit.

    Args:
        seconds: The length; a negative one reads as 0.

    Returns:
        str: Such as ``5 min``, ``7 h`` or ``3 days``.

    Raises:
        None
    """
    minutes = max(0, int(seconds // 60))
    if minutes < 120:
        return f"{minutes} min"
    return f"{minutes // 60} h" if minutes < 48 * 60 else f"{minutes // 1440} days"


def passed(run: Run, now: datetime) -> str:
    """Write the sentence of a pass.

    Args:
        run: The pass.
        now: The time.

    Returns:
        str: The size, the age and the commit.

    Raises:
        None
    """
    ago = age((now - run.started()).total_seconds())
    return f"It passed {ago} ago ({run.size}) at {run.commit[:12]}."


def failed(run: Run, now: datetime) -> str:
    """Write the sentence of a later failure.

    Args:
        run: The failure.
        now: The time.

    Returns:
        str: The age, the commit and the log.

    Raises:
        None
    """
    ago = age((now - run.started()).total_seconds())
    what = f"It failed {ago} ago ({run.size}) at {run.commit[:12]}"
    return f"{what} and did not pass at that size since: {run.log}"


def changed(changes: Sequence[tuple[str, Area]]) -> str:
    """Write the sentence of what changed.

    Args:
        changes: The changed paths of a test, with their areas.

    Returns:
        str: The number of paths, and one path of each of the first three areas.

    Raises:
        None
    """
    examples: dict[str, str] = {}
    for path, area in changes:
        examples.setdefault(area.name, path)
    shown = [f"{path} ({name})" for name, path in list(examples.items())[:3]]
    return f"Changed since, of its paths: {len(changes)}, such as {'; '.join(shown)}."


def length(seconds: float) -> str:
    """Write how long something took.

    Args:
        seconds: The length.

    Returns:
        str: Such as ``9 min 5 s``.

    Raises:
        None
    """
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"
