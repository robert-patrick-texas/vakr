"""The stored content of a custom page: what it is about, and its sections (ADR-041, E.61 #3).

Up to widget schema 3 a dashboard stored an array of widgets. From schema 4 it stores an
object, ``{"about": "device", "widgets": [...]}``, in the same column, beside the number
of the schema that wrote it. So the kind of a page needed no migration of the database,
and a release before schema 4 refuses such a page as it refuses any newer schema.

Dependencies:
    vakr.domain.dashboard_codec, dashboard_frame, dashboard_section_codec,
    dashboard_upgrades, dashboard_widgets.

Safety:
    Plain JSON values; nothing here is a secret.

Example:
    >>> page_from_json(3, []), page_from_json(4, {"about": "device", "widgets": []})[0].value
    ((<PageAbout.SET: 'set'>, ()), 'device')
"""

from typing import Any

from vakr.domain.dashboard_codec import widgets_from_json, widgets_to_json
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_section_codec import known_object, one_of
from vakr.domain.dashboard_upgrades import upgrade
from vakr.domain.dashboard_widgets import Widget

type Json = Any
LAST_ARRAY_SCHEMA = 3
"""The last schema whose stored value is the array of widgets alone."""


def page_from_json(schema: int, value: Json) -> tuple[PageAbout, tuple[Widget, ...]]:
    """Decode the stored content of a page of any schema.

    Args:
        schema: The widget schema that wrote it.
        value: The stored value.

    Returns:
        tuple: What the page is about, and its sections in the current schema.

    Raises:
        ValidationError: If it is not valid, or its schema is newer than this release's.
    """
    upgrade(schema, [])  # says that a newer release wrote it, before its shape is judged
    if (isinstance(schema, int) and schema <= LAST_ARRAY_SCHEMA) or isinstance(value, list):
        return PageAbout.SET, widgets_from_json(schema, value)
    page = known_object(value, "page", frozenset({"about", "widgets"}))
    widgets = widgets_from_json(schema, page.get("widgets"))
    return one_of(PageAbout, page.get("about"), "about"), widgets


def page_to_json(about: PageAbout, widgets: tuple[Widget, ...]) -> dict[str, Json]:
    """Encode the content of a page in the current schema.

    Args:
        about: What it is about.
        widgets: Its sections.

    Returns:
        dict[str, Json]: The object to store.

    Raises:
        None
    """
    return {"about": about.value, "widgets": widgets_to_json(widgets)}
