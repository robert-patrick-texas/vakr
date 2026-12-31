"""Dashboard widgets to and from plain JSON values, with widget-schema upgrades (DASH-007).

Widgets are stored as a JSON array beside the ``widget_schema`` version
that wrote them, and the API takes the same shape in request bodies, so
one decoder checks both. Schema 5 (schema 1 called ``carrier`` ``provider``;
in schema 2 ``interest`` ``primary`` meant ``high``; schema 3 had no ``look``,
``width`` or ``height``, which every widget has now; schema 5 adds two kinds):

- ``{"kind": "pinned_interfaces", "title", "interfaces": [uuid, ...], "graphs"}``
- ``{"kind": "interface_selection", "title", "criteria": {...}, "limit"}``
- ``{"kind": "device_selection", "title", "criteria": {...}, "limit"}``
- ``{"kind": "ranking", "title", "ranking", "criteria": {...}, "window", "limit"}``
- every other kind: ``vakr.domain.dashboard_section_codec``

Interface criteria are ``site_id``, ``region_id``, ``tag_id``, ``group_id``,
``carrier``, ``wan_only``, and ``interest``; device criteria the first four. Absent
keys take their defaults; unknown keys are refused, so a typo never
silently drops a filter.

**Upgrades.** Decoding first brings older widget JSON to the current
schema through ``vakr.domain.dashboard_upgrades`` (DASH-007), so the
rules below only ever see the current shape.

Dependencies:
    collections.abc: Mappings.
    vakr.domain.dashboard_section_codec, dashboard_upgrades, dashboard_widgets, enums,
    errors, ids.

Safety:
    Error messages name the field path (``widgets[2].criteria.site_id``).
    Only a rejected UUID is echoed, shortened, as ``parse_uuid`` does
    everywhere; no widget field holds a secret.

Example:
    >>> widgets = widgets_from_json(2, [{"kind": "device_selection", "title": "Core",
    ...     "criteria": {"site_id": "0190a3c4-0000-7000-8000-000000000001"}}])
    >>> widgets_to_json(widgets)[0]["limit"]
    25
"""

from collections.abc import Mapping
from typing import Any

from vakr.domain.dashboard_frame import STANDARD, Height, Width
from vakr.domain.dashboard_kinds import SectionKind
from vakr.domain.dashboard_section_codec import (
    FRAME,
    interface_ids,
    known_object,
    one_of,
    section_from_json,
    section_to_json,
)
from vakr.domain.dashboard_sections import Section
from vakr.domain.dashboard_upgrades import upgrade
from vakr.domain.dashboard_widgets import (
    DeviceCriteria,
    DeviceSelection,
    InterfaceCriteria,
    InterfaceSelection,
    PinnedInterfaces,
    RankingKind,
    RankingWidget,
    Widget,
    WidgetKind,
)
from vakr.domain.enums import InterestClass
from vakr.domain.errors import ValidationError
from vakr.domain.ids import GroupId, RegionId, SiteId, TagId, parse_uuid

type Json = Any
_ID_KEYS = {"site_id": SiteId, "region_id": RegionId, "tag_id": TagId, "group_id": GroupId}
_INTERFACE_KEYS = frozenset({*_ID_KEYS, "carrier", "wan_only", "interest"})
_WIDGET_KEYS = {
    WidgetKind.PINNED_INTERFACES: frozenset({"interfaces", "graphs"}),
    WidgetKind.INTERFACE_SELECTION: frozenset({"criteria", "limit"}),
    WidgetKind.DEVICE_SELECTION: frozenset({"criteria", "limit"}),
    WidgetKind.RANKING: frozenset({"ranking", "criteria", "window", "limit"}),
}


def _ids(value: Json, where: str) -> dict[str, Any]:
    """Decode the UUID filters of a criteria object.

    Args:
        value: The criteria object.
        where: Field path for messages.

    Returns:
        dict[str, Any]: Each key of ``_ID_KEYS`` as a typed ID or ``None``.

    Raises:
        ValidationError: If one is not a canonical UUID.
    """
    out: dict[str, Any] = {}
    for key, kind in _ID_KEYS.items():
        text = value.get(key)
        out[key] = None if text is None else kind(parse_uuid(text, f"{where}.{key}"))
    return out


def _interface_criteria(value: Json, where: str) -> InterfaceCriteria:
    """Decode interface criteria.

    Args:
        value: The criteria object, or ``None`` for no filter.
        where: Field path for messages.

    Returns:
        InterfaceCriteria: The criteria.

    Raises:
        ValidationError: If a field is invalid.
    """
    obj = known_object({} if value is None else value, where, _INTERFACE_KEYS)
    interest = obj.get("interest")
    graphed = {c.value for c in InterestClass if c is not InterestClass.IGNORED}  # E.45 #18
    if interest is not None and interest not in graphed:
        raise ValidationError(f"{where}.interest must be high, primary, or secondary", field=where)
    return InterfaceCriteria(
        **_ids(obj, where),
        carrier=obj.get("carrier"),
        wan_only=obj.get("wan_only", False),
        interest=None if interest is None else InterestClass(interest),
    )


def _widget(value: Json, where: str) -> Widget:
    """Decode one widget of the current schema.

    Args:
        value: The widget object.
        where: Field path for messages, such as ``widgets[0]``.

    Returns:
        Widget: The widget.

    Raises:
        ValidationError: If the kind is unknown or a field is invalid.
    """
    kind = value.get("kind") if isinstance(value, Mapping) else None
    if kind in [k.value for k in SectionKind]:
        return section_from_json(value, where)
    kinds = sorted(k.value for k in (*WidgetKind, *SectionKind))
    if kind not in [k.value for k in WidgetKind]:
        raise ValidationError(f"{where}.kind must be one of {', '.join(kinds)}",
                              field=f"{where}.kind")  # fmt: skip
    obj = known_object(value, where, _WIDGET_KEYS[WidgetKind(kind)] | {"kind", "title", *FRAME})
    title: Any = obj.get("title")  # any JSON value; the widget's own check refuses a non-name
    if obj.get("look", STANDARD) != STANDARD:
        raise ValidationError(f"{where}.look must be {STANDARD}", field=f"{where}.look")
    size: dict[str, Any] = {
        "width": one_of(Width, obj.get("width", Width.FULL.value), f"{where}.width"),
        "height": one_of(Height, obj.get("height", Height.MIDDLE.value), f"{where}.height"),
    }
    match WidgetKind(kind):
        case WidgetKind.PINNED_INTERFACES:
            ids = interface_ids(obj.get("interfaces"), f"{where}.interfaces")
            return PinnedInterfaces(title, ids, obj.get("graphs", True), **size)
        case WidgetKind.INTERFACE_SELECTION:
            criteria = _interface_criteria(obj.get("criteria"), f"{where}.criteria")
            return InterfaceSelection(title, criteria, obj.get("limit", 25), **size)
        case WidgetKind.DEVICE_SELECTION:
            crit = known_object(obj.get("criteria") or {}, f"{where}.criteria", frozenset(_ID_KEYS))
            device = DeviceCriteria(**_ids(crit, f"{where}.criteria"))
            return DeviceSelection(title, device, obj.get("limit", 25), **size)
        case WidgetKind.RANKING:
            ranking = one_of(RankingKind, obj.get("ranking"), f"{where}.ranking")
            criteria = _interface_criteria(obj.get("criteria"), f"{where}.criteria")
            return RankingWidget(title, ranking, criteria, obj.get("window", "15m"),
                                 obj.get("limit", 10), **size)  # fmt: skip


def _located(exc: ValidationError, where: str) -> ValidationError:
    """Return the error with its field path under ``where``.

    Args:
        exc: The error a widget raised.
        where: The widget's path, such as ``widgets[2]``.

    Returns:
        ValidationError: The same message and field, both prefixed with the path.

    Raises:
        None
    """
    field = exc.field or ""
    if not field.startswith(where):
        field = f"{where}.{field}" if field else where
    text = str(exc) if str(exc).startswith(where) else f"{where}: {exc}"
    return ValidationError(text, field=field)


def widgets_from_json(schema: int, value: Json) -> tuple[Widget, ...]:
    """Decode a widget array, upgrading it first when it is older (DASH-007).

    Args:
        schema: The widget schema that wrote ``value``.
        value: A JSON array of widget objects.

    Returns:
        tuple[Widget, ...]: The widgets, in order.

    Raises:
        ValidationError: If the array or a widget is invalid; ``field`` names its path.
    """
    if not isinstance(value, list):
        raise ValidationError("widgets must be an array", field="widgets")
    current = upgrade(schema, value)
    out: list[Widget] = []
    for n, item in enumerate(current):
        where = f"widgets[{n}]"
        try:
            out.append(_widget(item, where))
        except ValidationError as exc:
            raise _located(exc, where) from None
    return tuple(out)


def _criteria_json(criteria: InterfaceCriteria | DeviceCriteria) -> dict[str, Json]:
    """Encode criteria, leaving out filters that are not set.

    Args:
        criteria: Interface or device criteria.

    Returns:
        dict[str, Json]: The object.

    Raises:
        None
    """
    out: dict[str, Json] = {k: str(getattr(criteria, k)) for k in _ID_KEYS
                            if getattr(criteria, k) is not None}  # fmt: skip
    if isinstance(criteria, InterfaceCriteria):
        if criteria.carrier is not None:
            out["carrier"] = criteria.carrier
        if criteria.wan_only:
            out["wan_only"] = True
        if criteria.interest is not None:
            out["interest"] = criteria.interest.value
    return out


def widgets_to_json(widgets: tuple[Widget, ...]) -> list[Json]:
    """Encode widgets as schema-``WIDGET_SCHEMA`` JSON values.

    Args:
        widgets: The widgets.

    Returns:
        list[Json]: One object per widget, every field explicit.

    Raises:
        None
    """
    out: list[Json] = []
    for w in widgets:
        if isinstance(w, Section):
            out.append(section_to_json(w))
            continue
        base: dict[str, Json] = {"kind": w.kind.value, "title": w.title, "look": STANDARD,
                                 "width": w.width.value, "height": w.height.value}  # fmt: skip
        match w:
            case PinnedInterfaces():
                base |= {"interfaces": [str(i) for i in w.interfaces], "graphs": w.graphs}
            case InterfaceSelection() | DeviceSelection():
                base |= {"criteria": _criteria_json(w.criteria), "limit": w.limit}
            case RankingWidget():
                base |= {"ranking": w.ranking.value, "criteria": _criteria_json(w.criteria),
                         "window": w.window, "limit": w.limit}  # fmt: skip
        out.append(base)
    return out
