"""Find the collector that a person means by a name or a position (MPOS-009, E.83).

The command line, `inventory.toml` and a CSV file name a collector in text.
Its name is its key, so the exact name wins. A position, such as ``east``, is
the word that every page shows, but two collectors may share one. So a
position, or a name in other capitals, counts only where one collector fits.
The API takes its UUID too, as it does for a site.

Dependencies:
    vakr.domain.regions: How texts compare without regard to case.

Safety:
    Pure. A message echoes a bounded part of the text and lists a bounded
    number of collectors.

Example:
    >>> from vakr.domain.catalog import Collector
    >>> from vakr.domain.ids import CollectorId, new_id
    >>> from vakr.domain.ownership import API_MANAGED
    >>> east = Collector(new_id(CollectorId), "poller1", "east", API_MANAGED)
    >>> find_collector("East", [east]).name
    'poller1'
"""

from collections.abc import Sequence

from vakr.domain.catalog import Collector
from vakr.domain.errors import ValidationError
from vakr.domain.references import MAX_LISTED
from vakr.domain.regions import fold_case

_MAX_ECHO = 64  # as vakr.domain.references: long enough to show the mistake


def find_collector(text: str, collectors: Sequence[Collector]) -> Collector:
    """Return the collector that a text names.

    Args:
        text: Its name or its UUID, or a name or position in any capitals that fits no other
            collector.
        collectors: Every collector that this node knows.

    Returns:
        Collector: The collector.

    Raises:
        ValidationError: If no collector has the name or the position, or several have it.
            The message says which ones there are.
    """
    text = text.strip()
    shown = repr(text)[:_MAX_ECHO]
    for c in collectors:
        if text in (c.name, str(c.id)):
            return c
    plain = fold_case(text)
    found = [c for c in collectors if plain in (fold_case(c.name), fold_case(c.position))]
    if len(found) == 1:
        return found[0]
    if found:
        raise ValidationError(f"{shown} is the name or the position of {len(found)} collectors: "
                              f"{_listed(found)}; give the exact name")  # fmt: skip
    known = f"vakr knows {_listed(collectors)}" if collectors else "vakr knows none yet"
    raise ValidationError(f"no collector {shown}; {known}")


def _listed(collectors: Sequence[Collector]) -> str:
    """List collectors for a message, each by its name and its position.

    Args:
        collectors: At least one.

    Returns:
        str: Such as ``poller1 (east), poller2 (west)``; what is beyond ``MAX_LISTED`` is counted.

    Raises:
        None
    """
    names = sorted(c.name if c.name == c.position else f"{c.name} ({c.position})"
                   for c in collectors)  # fmt: skip
    rest = len(names) - MAX_LISTED
    return ", ".join(names[:MAX_LISTED]) + (f" and {rest} more" if rest > 0 else "")
