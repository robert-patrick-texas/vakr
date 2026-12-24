"""Shapes of the endpoints about sets of devices: latency, display settings, our order (E.60).

The latency answer is the query service's own view with paging facts. The
display settings are one record with a ``version`` (DB-003). The order of a
site's devices is a body that names each device with its number and its key
mark, and what the page showed before the change.

Dependencies:
    pydantic: Bodies, refused when they hold an unknown field.
    vakr.query.delay_views: The latency view.

Safety:
    Every list is bounded where it is declared (SEC-019).

Example:
    >>> DisplayPatch(version=1, moves="5ms").moves.value
    '5ms'
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.api.paging import PageInfo
from vakr.domain.display import DisplaySettings, Moves, Shadows
from vakr.domain.interest import MAX_DISPLAY_RANK, MIN_DISPLAY_RANK
from vakr.inventory.edits.site_order import MAX_ORDER_DEVICES
from vakr.query.delay_views import DelayView

_STRICT = ConfigDict(extra="forbid")
Place = Annotated[int, Field(ge=MIN_DISPLAY_RANK, le=MAX_DISPLAY_RANK, strict=True)]


@dataclass(frozen=True, slots=True)
class DelayPage(DelayView):
    """The latency view plus paging facts (API-005).

    Attributes:
        page: Paging facts; ``next_cursor`` continues the same order.
    """

    page: PageInfo


class DisplayOut(BaseModel):
    """The display settings (E.60 #4, #6)."""

    moves: Moves = Field(description="Which moves from usual count: large ones only, or also "
                         "those of 10 ms or 5 ms and more.")  # fmt: skip
    shadows: Shadows = Field(description="The most devices of one collector with a shadow.")
    version: int = Field(description="Send it back with a change (DB-003).")
    updated_at: datetime | None = Field(description="null: the values that vakr came with.")

    @classmethod
    def of(cls, s: DisplaySettings) -> DisplayOut:
        """Build the answer.

        Args:
            s: The settings.

        Returns:
            DisplayOut: Their shape.

        Raises:
            None
        """
        return cls(moves=s.moves, shadows=s.shadows, version=s.version, updated_at=s.updated_at)


class DisplayPatch(BaseModel):
    """Body of ``PATCH /api/v1/settings/display``; an absent field keeps its value."""

    model_config = _STRICT

    version: int = Field(ge=1, description="The version this change is based on (DB-003).")
    moves: Moves | None = None
    shadows: Shadows | None = None


class SiteOrderChange(BaseModel):
    """Body of ``POST /api/v1/sites/{uuid}/devices/order``: our order of a site's devices."""

    model_config = _STRICT

    devices: dict[UUID, Place | None] = Field(
        min_length=1, max_length=MAX_ORDER_DEVICES,
        description="Devices of this site, each with its number: 0 to 1,000,000, a lower number "
        "first; null: none.",
    )  # fmt: skip
    key: list[UUID] = Field(
        default_factory=list, max_length=MAX_ORDER_DEVICES,
        description="Which of them are key devices. A device named in devices and not here has no "
        "mark after the change.",
    )  # fmt: skip
    seen: dict[UUID, Place | None] = Field(
        min_length=1, max_length=MAX_ORDER_DEVICES,
        description="The numbers that the page showed, null for none: for every device named in "
        "devices, and any other whose place the change rests on. Where a stored number or mark "
        "differs, nothing changes and the answer is 409 conflict.",
    )  # fmt: skip
    seen_key: list[UUID] = Field(
        default_factory=list, max_length=MAX_ORDER_DEVICES,
        description="Which devices of seen the page showed with the mark of a key device.",
    )  # fmt: skip


class SiteOrderOut(BaseModel):
    """What a change of the order did."""

    changed: list[UUID]
    unchanged: list[UUID]
