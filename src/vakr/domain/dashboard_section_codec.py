"""Sections of a custom page to and from plain JSON values (ADR-041, E.61, DASH-007).

A section's JSON holds ``kind``, ``title``, ``look``, ``width`` and ``height``, and the
choices that ``vakr.domain.dashboard_kinds.SPECS`` gives its kind: ``collector``,
``devices``, ``per_site``, ``which``, ``interfaces``, ``limit``, ``text`` and
``site_id``. A choice that is left out takes its default. An unknown key, and a choice
that the kind does not take, is refused.

A term of ``devices`` is ``{"by": "site", "id": uuid}``, or ``{"by": "pattern", "text":
"*-rtr-*"}`` for a pattern and a kind, each with ``"without": true`` to take devices out.

Dependencies:
    collections.abc: Mappings.
    vakr.domain: The records, their table, and the ID parser.

Safety:
    Error messages name the field path. A rejected ID is echoed shortened.

Example:
    >>> section = section_from_json({"kind": "note", "title": "Shift", "text": "Read me"}, "w")
    >>> section_to_json(section)["text"]
    'Read me'
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Any
from uuid import UUID

from vakr.domain.dashboard_frame import STANDARD, Height, Width
from vakr.domain.dashboard_kinds import SPECS, PerSite, SectionKind, Which
from vakr.domain.dashboard_sections import Section, make_section
from vakr.domain.device_terms import TEXT_TERMS, UNKNOWN_KIND, DeviceTerm, TermBy
from vakr.domain.errors import ValidationError
from vakr.domain.ids import InterfaceId, SiteId, parse_uuid
from vakr.domain.name_patterns import require_pattern

type Json = Any
FRAME = ("look", "width", "height")
_FIRST_LOOK = {SectionKind.ATTENTION: "list"}
"""The drawing of a stored section from before its kind had a choice of drawings (E.63 #31)."""
_CHOICES: dict[str, type[StrEnum]] = {"width": Width, "height": Height, "per_site": PerSite,
                                      "which": Which}  # fmt: skip


def known_object(value: Json, where: str, allowed: frozenset[str]) -> dict[str, Any]:
    """Require a JSON object with only known keys.

    Args:
        value: Candidate object.
        where: Field path for messages.
        allowed: Keys it may have.

    Returns:
        dict[str, Any]: The object; its values are checked by the records built from it.

    Raises:
        ValidationError: If it is not an object or has an unknown key.
    """
    if not isinstance(value, Mapping):
        raise ValidationError(f"{where} must be an object", field=where)
    unknown = sorted(str(k) for k in value if k not in allowed)
    if unknown:
        raise ValidationError(f"{where} has unknown field {unknown[0][:40]!r}", field=where)
    return dict(value)


def one_of[E: StrEnum](kind: type[E], value: Json, field: str) -> E:
    """Decode a word of a closed vocabulary.

    Args:
        kind: The vocabulary.
        value: Candidate word.
        field: Field path for messages.

    Returns:
        E: The member.

    Raises:
        ValidationError: If it is not one of the words; the message lists them.
    """
    words = [m.value for m in kind]
    if not isinstance(value, str) or value not in words:
        raise ValidationError(f"{field} must be one of {', '.join(words)}", field=field)
    return kind(value)


def interface_ids(value: Json, where: str) -> tuple[InterfaceId, ...]:
    """Decode an array of interface UUIDs.

    Args:
        value: Candidate array.
        where: Field path for messages.

    Returns:
        tuple[InterfaceId, ...]: The IDs, in order.

    Raises:
        ValidationError: If it is not an array of canonical UUIDs.
    """
    if not isinstance(value, list):
        raise ValidationError(f"{where} must be an array", field=where)
    return tuple(InterfaceId(parse_uuid(text, where)) for text in value)


def terms_from_json(value: Json, where: str) -> tuple[DeviceTerm, ...]:
    """Decode a selection of devices.

    Args:
        value: Candidate array of terms.
        where: Field path for messages, such as ``widgets[1].devices``.

    Returns:
        tuple[DeviceTerm, ...]: The terms, in order.

    Raises:
        ValidationError: If a term is not valid; ``field`` names its path.
    """
    if not isinstance(value, list):
        raise ValidationError(f"{where} must be an array", field=where)
    out = []
    for n, item in enumerate(value):
        path = f"{where}[{n}]"
        by = one_of(TermBy, item.get("by") if isinstance(item, Mapping) else None, f"{path}.by")
        key = "text" if by in TEXT_TERMS else "id"
        obj = known_object(item, path, frozenset({"by", key, "without"}))
        out.append(DeviceTerm(by, _term_value(by, obj.get(key), path), obj.get("without", False)))
    return tuple(out)


def _term_value(by: TermBy, given: Json, path: str) -> UUID | str:
    """Decode what a term names.

    Args:
        by: The sort of term.
        given: Its ``id`` or ``text``.
        path: The term's path, for messages.

    Returns:
        UUID | str: The ID, the pattern, or the kind in lower case.

    Raises:
        ValidationError: If it is not valid.
    """
    if by is TermBy.PATTERN:
        return require_pattern(given, f"{path}.text")
    if by is not TermBy.KIND:
        return parse_uuid(given, f"{path}.id")
    if not isinstance(given, str) or not given.strip():
        raise ValidationError(f"{path}.text must be a kind, such as router", field=f"{path}.text")
    kind = given.strip().casefold()
    return UNKNOWN_KIND if kind == UNKNOWN_KIND.casefold() else kind


def section_from_json(value: Mapping[str, Json], where: str) -> Section:
    """Decode one section of the current schema.

    Args:
        value: The section's object, whose ``kind`` is a ``SectionKind``.
        where: Field path for messages, such as ``widgets[0]``.

    Returns:
        Section: The section.

    Raises:
        ValidationError: If a field is unknown or invalid.
    """
    kind = SectionKind(value["kind"])
    obj = known_object(value, where, frozenset({"kind", "title", *FRAME, *SPECS[kind].has}))
    given: dict[str, Any] = {k: v for k, v in obj.items() if k not in ("kind", "title")}
    for name, words in _CHOICES.items():
        if name in given:
            given[name] = one_of(words, given[name], f"{where}.{name}")
    if "devices" in given:
        given["devices"] = terms_from_json(given["devices"], f"{where}.devices")
    if "interfaces" in given:
        given["interfaces"] = interface_ids(given["interfaces"], f"{where}.interfaces")
    if "site_id" in given:
        given["site_id"] = SiteId(parse_uuid(given["site_id"], f"{where}.site_id"))
    if given.get("look") == STANDARD:
        given["look"] = _FIRST_LOOK.get(kind, STANDARD)
    title: Any = obj.get("title")  # any JSON value; the record's own check refuses a non-name
    return make_section(kind, title, **given)


def _term_json(term: DeviceTerm) -> dict[str, Json]:
    """Encode one term.

    Args:
        term: The term.

    Returns:
        dict[str, Json]: The object.

    Raises:
        None
    """
    key = "text" if term.by in TEXT_TERMS else "id"
    return {"by": term.by.value, key: str(term.value), "without": term.without}


def section_to_json(section: Section) -> dict[str, Json]:
    """Encode a section, with every choice that its kind takes.

    Args:
        section: The section.

    Returns:
        dict[str, Json]: The object.

    Raises:
        None
    """
    out: dict[str, Json] = {"kind": section.kind.value, "title": section.title,
                            "look": section.look, "width": section.width.value,
                            "height": section.height.value}  # fmt: skip
    encode = {
        "devices": lambda: [_term_json(t) for t in section.devices],
        "interfaces": lambda: [str(i) for i in section.interfaces],
        "site_id": lambda: str(section.site_id),
    }
    for name in sorted(SPECS[section.kind].has):
        value = encode[name]() if name in encode else getattr(section, name)
        out[name] = value.value if isinstance(value, StrEnum) else value
    return out
