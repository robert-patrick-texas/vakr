"""The display settings: which moves from usual count, and how many devices get a shadow (E.60).

A network where a few milliseconds more or less mean nothing would fill a
latency map with shadows, so one record for the whole installation says how
small a move still counts, and how many devices of a view show where they were.
Everybody reads it, and only an admin changes it (SEC-006).

Dependencies:
    vakr.domain.checks, timestamps: Shared invariant checks.

Safety:
    Two choices from fixed lists; no free text.

Example:
    >>> DisplaySettings().moves.value, DisplaySettings().shadows.most
    ('large', 12)
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from vakr.domain.checks import require_enum, require_int
from vakr.domain.timestamps import require_utc


class Moves(StrEnum):
    """Which moves away from the usual delay count (E.60 #4)."""

    LARGE = "large"
    MS_10 = "10ms"
    MS_5 = "5ms"

    @property
    def least_us(self) -> int | None:
        """The smallest move that counts beside the large ones, in microseconds.

        Args:
            None

        Returns:
            int | None: ``None`` when only large moves count.

        Raises:
            None
        """
        return {Moves.MS_10: 10_000, Moves.MS_5: 5_000}.get(self)


class Shadows(StrEnum):
    """How many devices of one collector show where they were (E.60 #6)."""

    FIVE = "5"
    TWELVE = "12"
    ALL = "all"

    @property
    def most(self) -> int | None:
        """The limit as a number.

        Args:
            None

        Returns:
            int | None: ``None`` for every device of the answer.

        Raises:
            None
        """
        return None if self is Shadows.ALL else int(self.value)


@dataclass(frozen=True, slots=True)
class DisplaySettings:
    """The one record of display settings.

    Attributes:
        moves: Which moves count.
        shadows: The most shadows of a view.
        version: Optimistic-concurrency version (DB-003); 1 until somebody changes it.
        updated_at: When it was changed (UTC); ``None`` for the values vakr came with.
    """

    moves: Moves = Moves.LARGE
    shadows: Shadows = Shadows.TWELVE
    version: int = 1
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        """Validate the settings.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a value is not one of its list.
        """
        require_enum(self.moves, Moves, "moves")
        require_enum(self.shadows, Shadows, "shadows")
        require_int(self.version, "version", minimum=1)
        if self.updated_at is not None:
            require_utc(self.updated_at, "updated_at")
