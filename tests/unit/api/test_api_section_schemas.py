"""The bodies of sections follow the table of kinds, so OpenAPI never lies (API-008, E.61 #4).

Dependencies:
    pytest, pydantic; vakr.api.schemas_sections; vakr.domain.dashboard_kinds.

Example:
    $ uv run pytest tests/unit/api/test_api_section_schemas.py
"""

import typing

import pytest
from pydantic import BaseModel

from tests.contract.contract_dashboards import every_section
from vakr.api.schemas_dashboards import DashboardCreate, widgets_json
from vakr.api.schemas_sections import SECTIONS
from vakr.domain.dashboard_codec import widgets_from_json, widgets_to_json
from vakr.domain.dashboard_kinds import SPECS, PerSite, SectionKind, Which
from vakr.domain.dashboards import WIDGET_SCHEMA

K = SectionKind
NEEDS = {
    K.BANDS: {"interfaces"},
    K.COMBINED: {"interfaces"},
    K.SITE_FACTS: {"site_id"},
    K.NOTE: {"text"},
}
"""What a body must give beside its kind and title; every other choice has a default."""


def kind_of(model: type[BaseModel]) -> SectionKind:
    """Return the kind that a body model declares.

    Args:
        model: The model.

    Returns:
        SectionKind: Its kind.

    Raises:
        None
    """
    return SectionKind(typing.get_args(model.model_fields["kind"].annotation)[0])


@pytest.mark.parametrize("model", SECTIONS, ids=lambda m: m.__name__)
def test_api008_each_body_model_follows_the_table_of_kinds(model: type[BaseModel]) -> None:
    """API-008: the looks, the choices, the defaults and the bounds are those of the table.

    Args:
        model: One section's body model.

    Returns:
        None

    Raises:
        None
    """
    kind, fields = kind_of(model), model.model_fields
    spec = SPECS[kind]
    assert set(fields) == {"kind", "title", "look", "width", "height"} | spec.has
    assert typing.get_args(fields["look"].annotation) == spec.looks
    assert fields["look"].default == spec.looks[0]
    if "limit" in spec.has:
        bounds = {type(m).__name__: m for m in fields["limit"].metadata}
        assert (fields["limit"].default, bounds["Le"].le) == spec.limit
    rules = [w for w in Which if w is not Which.IGNORED or kind is K.INTERFACE_TABLE]
    for name, words in (("which", rules), ("per_site", PerSite)):
        if name in spec.has:
            assert typing.get_args(fields[name].annotation) == tuple(w.value for w in words)
    if spec.chosen[1]:
        sizes = {type(m).__name__: m for m in fields["interfaces"].metadata}
        assert (sizes["MinLen"].min_length, sizes["MaxLen"].max_length) == spec.chosen
    required = {name for name, field in fields.items() if field.is_required()}
    assert required == {"kind", "title"} | NEEDS.get(kind, set())


def test_api008_every_kind_has_one_body_model() -> None:
    """API-008: no kind is missing from the union of bodies, and none is there twice.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert sorted(map(kind_of, SECTIONS)) == sorted(SectionKind)


def test_api008_a_stored_section_is_a_valid_body() -> None:
    """API-008: what ``GET`` answers can be sent back, and means the same.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    every = every_section()
    for sections in (every[:12], every[12:]):  # more kinds than one page holds
        body = DashboardCreate(name="x", about="device", widgets=widgets_to_json(sections))
        assert widgets_from_json(WIDGET_SCHEMA, widgets_json(body.widgets)) == sections
