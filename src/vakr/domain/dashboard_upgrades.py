"""Widget-schema upgrades of stored dashboards (DASH-007).

Dashboards store their widgets as JSON beside the ``widget_schema`` that
wrote them. When a release changes the widget JSON, it raises
``vakr.domain.dashboards.WIDGET_SCHEMA`` and adds ``UPGRADES[n]``, a pure
function from schema-``n`` JSON to schema ``n + 1``. Reading older JSON
applies the steps in order (``vakr.domain.dashboard_codec`` calls
``upgrade`` first); the next write stores the current schema. JSON from a
newer schema than this release knows is refused rather than guessed at,
so a downgrade never silently drops widgets.

Dependencies:
    vakr.domain.dashboards, errors: The current schema and the error type.

Safety:
    Pure functions over plain JSON values.

Example:
    >>> upgrade(1, [])
    []
"""

from collections.abc import Callable
from typing import Any

from vakr.domain import dashboards
from vakr.domain.errors import ValidationError


def _carrier(widgets: list[Any]) -> list[Any]:
    """Schema 1 to 2: the interface criterion ``provider`` is ``carrier`` (ADR-037, E.41).

    Anything that is not the shape schema 1 wrote passes unchanged, so the
    decoder refuses it and names its path.

    Args:
        widgets: Schema-1 widgets.

    Returns:
        list[Any]: The same widgets in schema 2.

    Raises:
        None
    """
    out = []
    for widget in widgets:
        criteria = widget.get("criteria") if isinstance(widget, dict) else None
        if isinstance(criteria, dict) and "provider" in criteria:
            named = {"carrier" if k == "provider" else k: v for k, v in criteria.items()}
            out.append({**widget, "criteria": named})
        else:
            out.append(widget)
    return out


def _high_priority(widgets: list[Any]) -> list[Any]:
    """Schema 2 to 3: the interest ``primary``, which meant High priority, is ``high`` (E.42 #13).

    Anything that is not the shape schema 2 wrote passes unchanged, as in schema 1.

    Args:
        widgets: Schema-2 widgets.

    Returns:
        list[Any]: The same widgets in schema 3.

    Raises:
        None
    """
    out = []
    for widget in widgets:
        criteria = widget.get("criteria") if isinstance(widget, dict) else None
        if isinstance(criteria, dict) and criteria.get("interest") == "primary":
            out.append({**widget, "criteria": {**criteria, "interest": "high"}})
        else:
            out.append(widget)
    return out


def _frame(widgets: list[Any]) -> list[Any]:
    """Schema 3 to 4: each widget names its drawing, its width and its height (E.61 #3).

    A stored dashboard keeps its look: one drawing for each kind, over the full width, in
    the middle height, which is what schema 3 drew. Anything that is not an object passes
    unchanged, as in schema 1.

    Args:
        widgets: Schema-3 widgets.

    Returns:
        list[Any]: The same widgets in schema 4.

    Raises:
        None
    """
    frame = {"look": "standard", "width": "full", "height": "middle"}
    return [{**frame, **w} if isinstance(w, dict) else w for w in widgets]


UPGRADES: dict[int, Callable[[list[Any]], list[Any]]] = {
    1: _carrier, 2: _high_priority, 3: _frame, 4: list,
}  # fmt: skip
"""Upgrade steps, by the schema they upgrade from.

Schema 5 adds the kinds ``combined`` and ``group_delay`` and changes nothing that schema 4 wrote.
It has a number of its own so that an older release says "update vakr", and not that the page is
damaged."""


def upgrade(schema: int, widgets: list[Any]) -> list[Any]:
    """Bring widget JSON of an older schema to the current one (DASH-007).

    Args:
        schema: The version that wrote ``widgets``.
        widgets: The stored array.

    Returns:
        list[Any]: The same widgets in the current schema.

    Raises:
        ValidationError: If the schema is newer than this release, below 1, or
            has no upgrade step.
    """
    current = dashboards.WIDGET_SCHEMA  # read at call time, so a test can move it
    if isinstance(schema, bool) or not isinstance(schema, int) or schema < 1:
        raise ValidationError("widget_schema must be a positive integer", field="widget_schema")
    if schema > current:
        raise ValidationError(
            f"these widgets use schema {schema}, newer than this release's {current}; "
            "update vakr before reading or changing this dashboard",
            field="widget_schema",
        )
    while schema < current:
        step = UPGRADES.get(schema)
        if step is None:
            raise ValidationError(f"no upgrade from widget schema {schema}", field="widget_schema")
        widgets, schema = step(widgets), schema + 1
    return widgets
