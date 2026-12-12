"""A rule's ``sites`` and ``match.site`` find a site by name, code, or path: POLICY-003, E.41.

Dependencies:
    pytest; vakr.policy; vakr.inventory.planning; the in-memory adapter.

Example:
    $ uv run pytest tests/unit/policy/test_site_names.py
"""

from dataclasses import replace

import pytest

from tests.contract import contract_samples as samples
from tests.unit.policy.policy_fixtures import rules
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.inventory import API_MANAGED
from vakr.inventory.planning import device_context, stored_facts
from vakr.policy.engine import decide
from vakr.policy.keywords import KeywordSet

AMERICAS = samples.region("Americas")
CENTRAL = samples.region("Central", parent_id=AMERICAS.id)
HERE = samples.site("lab", code="LAB1", region_id=CENTRAL.id)
THERE = samples.site("lab", code=None)


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("lab", (True, True)),  # the name of both
        ("lab1", (True, False)),
        ("Americas > Central > lab", (True, False)),
        ("americas > *", (True, False)),
        ("Central", (False, False)),  # a region is not a site
        ("exact:LAB1", (True, False)),
    ],
)
@pytest.mark.parametrize("by_scope", [True, False], ids=["sites", "match.site"])
def test_policy003_a_rule_names_a_site_by_name_code_or_path(
    by_scope: bool, pattern: str, expected: tuple[bool, bool]
) -> None:
    """POLICY-003, E.41: a shared name matches both sites; a code or a path matches one.

    Args:
        by_scope: Whether ``sites`` selects, or ``match.site``.
        pattern: What it selects.
        expected: Whether it excludes the interface at each of the two sites.

    Returns:
        None

    Raises:
        None
    """
    selector = {"sites": [pattern]} if by_scope else {"match": {"site": [pattern]}}
    policy = rules({"name": "r", "action": "exclude", **selector})
    found = []
    for site in (HERE, THERE):
        factory, device = memory_uow_factory(), samples.device(site_id=site.id)
        with factory() as uow:
            uow.regions.add(AMERICAS)
            uow.regions.add(CENTRAL)
            uow.sites.add(site)
            uow.devices.add(device)
            facts = stored_facts(device_context(uow, device), samples.interface(device.id))
        found.append(not decide(facts, policy, KeywordSet()).monitored)
    assert tuple(found) == expected


def test_policy003_damaged_regions_end_the_path() -> None:
    """E.41: a loop among the regions stops no collector; the name and the code still match.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = samples.device(site_id=HERE.id)
    with memory_uow_factory()() as uow:
        uow.regions.add(AMERICAS)
        uow.regions.add(CENTRAL)
        uow.regions.update(replace(AMERICAS, parent_id=CENTRAL.id), writer=API_MANAGED)
        uow.sites.add(HERE)
        uow.devices.add(device)
        assert device_context(uow, device).site == ("lab", "LAB1", "Americas > Central > lab")
        assert device_context(uow, samples.device()).site == ()
