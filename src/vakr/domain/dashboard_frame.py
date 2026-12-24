"""What every section of a custom page has: title, drawing, width and height (ADR-041, E.61).

A custom page is an ordered list of sections on a grid of two columns. A section fills
the whole width or half of it, and its graphs are low, middle or high. ``look`` names
the drawing: a section that can be drawn in one way only has the look ``standard``.

Dependencies:
    enum: Closed vocabularies.
    vakr.domain.checks, errors: Shared invariant checks.

Safety:
    Titles are display text, checked like names; nothing here is a secret.

Example:
    >>> require_title("WAN circuits")
    >>> Width("half") is Width.HALF, STANDARD
    (True, 'standard')
"""

from enum import StrEnum

from vakr.domain.checks import require_enum, require_name
from vakr.domain.errors import ValidationError

MAX_TITLE_LENGTH = 80
STANDARD = "standard"
"""The look of a section that has one drawing only."""


class PageAbout(StrEnum):
    """What a custom page is about (ADR-041)."""

    SET = "set"  # a set of devices, sites and circuits, as every dashboard before E.61
    DEVICE = "device"  # any device: made once, opened for one device by its address


class Width(StrEnum):
    """How much of the page's width a section takes."""

    FULL = "full"
    HALF = "half"


class Height(StrEnum):
    """How high a section draws its graphs, or how many rows it shows at first."""

    LOW = "low"
    MIDDLE = "middle"
    HIGH = "high"


def require_title(title: object) -> None:
    """Require a section's title: a name of at most ``MAX_TITLE_LENGTH`` characters.

    Args:
        title: Candidate title.

    Returns:
        None

    Raises:
        ValidationError: If it is empty, untrimmed, multi-line, or too long.
    """
    require_name(title, "title")
    if isinstance(title, str) and len(title) > MAX_TITLE_LENGTH:
        raise ValidationError(f"title must be at most {MAX_TITLE_LENGTH} characters", field="title")


def require_frame(title: object, width: object, height: object) -> None:
    """Require a section's title, width and height.

    Args:
        title: Candidate title.
        width: Candidate width.
        height: Candidate height.

    Returns:
        None

    Raises:
        ValidationError: If one breaks its rule.
    """
    require_title(title)
    require_enum(width, Width, "width")
    require_enum(height, Height, "height")
