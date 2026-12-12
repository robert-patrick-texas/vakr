"""How a region or a site is named: META-015, CFG-013, blueprint E.41 decision 5.

Dependencies:
    pytest; vakr.domain.references, region_tree; tests.contract.contract_samples for builders.

Example:
    $ uv run pytest tests/unit/domain/test_references.py
"""

from typing import Any

import pytest

from tests.contract import contract_samples as s
from vakr.domain.errors import ValidationError
from vakr.domain.ids import RegionId, SiteId, new_id
from vakr.domain.references import Place, References, region_references, site_references
from vakr.domain.region_tree import RegionTree

AMERICAS = s.region("Americas", code="AM")
EMEA = s.region("EMEA", code="EU")
CENTRAL = s.region("Central", code="AM-C", parent_id=AMERICAS.id)
CENTRAL_EU = s.region("Central", code="EU-C", parent_id=EMEA.id)
TREE = RegionTree([AMERICAS, EMEA, CENTRAL, CENTRAL_EU])


def place(
    name: str, code: str | None = None, region_id: RegionId | None = None, *, retired: bool = False
) -> Place[SiteId]:
    """Build a site as references see it.

    Args:
        name: Site name.
        code: Site code.
        region_id: Its region in ``TREE``.
        retired: Whether it is retired.

    Returns:
        Place[SiteId]: The site.

    Raises:
        None
    """
    return Place(new_id(SiteId), name, code, (*TREE.names(region_id), name), retired)


def refusal(references: References[Any], text: str) -> str:
    """Return why a reference is refused.

    Args:
        references: The records.
        text: The reference.

    Returns:
        str: The message.

    Raises:
        AssertionError: If the reference is accepted.
    """
    with pytest.raises(ValidationError) as refused:
        references.read(text)
    return str(refused.value)


def test_cfg013_a_region_is_named_by_uuid_name_code_or_path() -> None:
    """E.41 #5: a region's name, code and path are read without regard to case.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    regions = region_references(TREE)
    for text in (str(AMERICAS.id), str(AMERICAS.id).upper(), "americas", "am"):
        assert regions.read(text) == AMERICAS.id
    for text in ("am-c", "Americas > Central", "AMERICAS>central", " americas  >  Central "):
        assert regions.read(text) == CENTRAL.id
    assert refusal(regions, "APAC") == "no region 'APAC'"
    for text in ("", ">", "Americas >", "> Central", str(new_id(RegionId))):
        assert refusal(regions, text).startswith("no region ")


def test_cfg013_two_sites_of_one_name_are_told_apart_by_code_or_path() -> None:
    """CFG-013, META-015: the bare name is refused naming both paths; code and path are read.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    one, two = place("Lab", "LAB1", CENTRAL.id), place("Lab", "LAB2", CENTRAL_EU.id)
    sites = site_references([one, two])
    why = refusal(sites, "Lab")
    assert "2 sites" in why
    assert "Americas > Central > Lab, EMEA > Central > Lab" in why
    assert str(one.id) not in why
    assert sites.read("lab1") == one.id
    assert sites.read("emea > central > Lab") == two.id
    assert sites.read(str(two.id)) == two.id


def test_cfg013_a_site_name_is_compared_exactly() -> None:
    """E.41 #5: a site's own name keeps its case, also at the end of a path.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    upper, lower = place("LAB", None, EMEA.id), place("lab", None, EMEA.id)
    sites = site_references([upper, lower])
    assert (sites.read("LAB"), sites.read("lab")) == (upper.id, lower.id)
    assert (sites.read("emea > LAB"), sites.read("emea > lab")) == (upper.id, lower.id)
    assert refusal(sites, "Lab") == "no site 'Lab'"


def test_cfg013_the_first_kind_of_match_decides() -> None:
    """E.41 #5: a UUID, then a name, then a code, then a path; a later kind is not looked at.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    named, coded = place("DAL1"), place("Dallas", "DAL1")
    sites = site_references([named, coded])
    assert sites.read("DAL1") == named.id
    assert sites.read("dal1") == coded.id  # no site has this exact name
    legacy, nested = place("EMEA > Lab"), place("Lab", None, EMEA.id)
    old_names = site_references([legacy, nested])
    assert old_names.read("EMEA > Lab") == legacy.id  # a name is read before a path
    posing = place(str(named.id))
    assert site_references([named, posing]).read(str(named.id)) == named.id


def test_cfg013_only_records_in_use_are_named() -> None:
    """E.41 #5: a retired record is never matched, hides no other, and the refusal says why.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    gone, here = place("Lab", "OLD", CENTRAL.id, retired=True), place("Lab", None, EMEA.id)
    sites = site_references([gone, here])
    assert sites.read("Lab") == here.id
    for text in ("OLD", "Americas > Central > Lab", str(gone.id)):
        assert refusal(sites, text) == f"site {text!r} is retired"
    retired = s.region("Old", retired=True)
    assert refusal(region_references(RegionTree([retired])), "old") == "region 'old' is retired"


def test_cfg013_an_export_writes_the_shortest_reference_that_reads_back() -> None:
    """E.41 #5: the name where it is enough, else the code, else the path.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    only = place("Dallas", "DAL1", CENTRAL.id)
    coded, bare = place("Lab", "LAB1", CENTRAL.id), place("Lab", None, EMEA.id)
    sites = site_references([only, coded, bare])
    assert [sites.write(p.id) for p in (only, coded, bare)] == ["Dallas", "LAB1", "EMEA > Lab"]
    regions = region_references(TREE)
    assert [regions.write(r.id) for r in (AMERICAS, CENTRAL)] == ["Americas", "AM-C"]
    everything = [only, coded, bare]
    assert [sites.read(sites.write(p.id)) for p in everything] == [p.id for p in everything]


def test_cfg013_a_name_at_the_top_that_repeats_below_needs_its_uuid() -> None:
    """E.41 #5: the path of a site with no region is its name, so only the UUID tells it apart.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    top, nested = place("Lab"), place("Lab", None, EMEA.id)
    sites = site_references([top, nested])
    assert sites.write(top.id) == str(top.id)
    assert sites.read(sites.write(top.id)) == top.id
    why = refusal(sites, "Lab")
    assert f"EMEA > Lab, Lab ({top.id})" in why


def test_cfg013_a_refusal_lists_a_bounded_number_of_paths() -> None:
    """E.41: at 1,000 sites of one name the message lists five paths and counts the rest.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    regions = [s.region(f"R{n:04}") for n in range(1_000)]
    tree = RegionTree(regions)
    places = [
        Place(new_id(SiteId), "Lab", None, (*tree.names(r.id), "Lab"), retired=False)
        for r in regions
    ]
    sites = site_references(places)
    why = refusal(sites, "Lab")
    assert "1000 sites" in why
    assert "R0004 > Lab and 995 more" in why
    assert "R0005" not in why
    assert sites.read("r0999 > Lab") == places[-1].id
    assert len(refusal(sites, "x" * 10_000)) < 200
