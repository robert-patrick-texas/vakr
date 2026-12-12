"""Regions as records and as a tree: META-014, CFG-012, blueprint E.41 decisions 6 to 8.

Dependencies:
    pytest; vakr.domain.regions, region_tree; tests.contract.contract_samples for builders.

Example:
    $ uv run pytest tests/unit/domain/test_regions.py
"""

from dataclasses import replace
from typing import Any

import pytest

from tests.contract import contract_samples as s
from vakr.domain.errors import NotFoundError, ValidationError
from vakr.domain.ids import RegionId, new_id
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import (
    MAX_REGION_DEPTH,
    MAX_REGIONS,
    Region,
    fold_case,
    name_problem,
)


def chain(levels: int, prefix: str = "L") -> list[Region]:
    """Build regions nested one inside the other, the top one first.

    Args:
        levels: How many.
        prefix: Start of each name, such as ``L`` for ``L1``, ``L2``.

    Returns:
        list[Region]: The regions.

    Raises:
        None
    """
    found: list[Region] = []
    for level in range(1, levels + 1):
        found.append(s.region(f"{prefix}{level}", parent_id=found[-1].id if found else None))
    return found


@pytest.mark.parametrize(
    "overrides",
    [
        {"id": "r1"},
        {"name": ""},
        {"name": " Americas"},
        {"name": "two\nlines"},
        {"code": ""},
        {"code": "AM\t"},
        {"parent_id": "r1"},
        {"description": None},
        {"retired": 1},
        {"version": 0},
        {"managed_by": "api"},
    ],
)
def test_meta014_region_invariants(overrides: dict[str, Any]) -> None:
    """META-014: an invalid region cannot be built.

    Args:
        overrides: Field values that break a rule.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError):
        s.region(**overrides)


def test_meta014_a_region_is_never_its_own_parent() -> None:
    """META-014: the smallest loop is refused by the record itself, at ``parent_id``.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    region = s.region()
    assert (region.code, region.parent_id, region.retired, region.version) == (None, None, False, 1)
    with pytest.raises(ValidationError, match="inside itself") as refused:
        replace(region, parent_id=region.id)
    assert refused.value.field == "parent_id"


def test_e41_case_is_folded_for_the_letters_a_to_z_only() -> None:
    """E.41: names compare as SQLite's ``NOCASE`` does, so other letters keep their case.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert fold_case("US-South_1") == "us-south_1"
    assert fold_case("ÉVRY") == "Évry"  # the accented letter keeps its case


def test_e41_a_new_name_may_not_hold_the_path_separator() -> None:
    """E.41 #6: ``>`` is refused in a new name; a stored name that holds one stays.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert name_problem("Americas") is None
    assert "'>'" in (name_problem("US > South") or "")
    assert "'>'" in (name_problem("US > South", stored="US > North") or "")
    assert name_problem("US > South", stored="US > South") is None


def test_meta014_a_path_runs_from_the_top_region_down() -> None:
    """E.41 #5: the path of a region names each region around it, the top one first.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    top, middle, inner = chain(3)
    tree = RegionTree([inner, top, middle])
    assert tree.path(inner.id) == (top, middle, inner)
    assert tree.names(inner.id) == ("L1", "L2", "L3")
    assert tree.names(None) == ()
    with pytest.raises(NotFoundError):
        tree.path(new_id(RegionId))


def test_meta014_a_region_holds_every_region_inside_it() -> None:
    """META-014: a filter by a region includes inner regions, at every level.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    top, middle, inner = chain(3)
    side, other = s.region("Side", parent_id=top.id), s.region("Other")
    tree = RegionTree([top, middle, inner, side, other])
    assert tree.inside(top.id) == {top.id, middle.id, inner.id, side.id}
    assert tree.inside(inner.id) == {inner.id}
    with pytest.raises(NotFoundError):
        tree.inside(new_id(RegionId))


def test_cfg012_a_move_that_makes_a_loop_is_refused() -> None:
    """CFG-012, E.41 #7: a region never moves into a region that is inside it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    top, middle, inner = chain(3)
    tree = RegionTree([top, middle, inner])
    assert tree.problems(top.id) == ()
    ((field, reason),) = tree.having(replace(top, parent_id=inner.id)).problems(top.id)
    assert field == "parent"
    assert "inside itself" in reason
    assert "L1 > L2 > L3 > L1" in reason


def test_cfg012_the_seventeenth_level_is_refused() -> None:
    """CFG-012, E.41: 16 levels are allowed, a 17th is not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    regions = chain(MAX_REGION_DEPTH)
    tree = RegionTree(regions)
    assert tree.problems(regions[-1].id) == ()
    deeper = s.region("Too deep", parent_id=regions[-1].id)
    ((field, reason),) = tree.having(deeper).problems(deeper.id)
    assert field == "parent"
    assert "16 levels" in reason
    assert "17" in reason


def test_cfg012_the_depth_of_everything_inside_a_moved_region_counts() -> None:
    """E.41 #7: a move is refused when an inner region would pass level 16.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    outer, moved = chain(14), chain(3, "M")
    tree = RegionTree([*outer, *moved])
    fits = replace(moved[0], parent_id=outer[12].id)
    assert tree.having(fits).problems(fits.id) == ()
    too_deep = replace(moved[0], parent_id=outer[13].id)
    ((field, reason),) = tree.having(too_deep).problems(too_deep.id)
    assert field == "parent"
    assert "17" in reason


def test_cfg012_a_name_is_unique_in_its_parent() -> None:
    """CFG-012, E.41: one name in one parent without regard to case, retired regions included.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    top, other = s.region("Americas"), s.region("EMEA")
    taken = s.region("Central", parent_id=top.id, retired=True)
    free = s.region("central", parent_id=other.id)
    tree = RegionTree([top, other, taken, free])
    assert tree.problems(free.id) == ()
    ((field, reason),) = tree.having(replace(free, parent_id=top.id)).problems(free.id)
    assert field == "name"
    assert "Americas > Central" in reason
    assert "restore it" in reason
    ((field, reason),) = tree.having(replace(other, name="AMERICAS")).problems(other.id)
    assert field == "name"
    assert "Americas" in reason
    assert "restore" not in reason


def test_e41_a_region_in_use_is_never_inside_a_retired_one() -> None:
    """E.41 #7, #8: a region moves into, and is restored in, a region in use only.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    gone = s.region("Gone", retired=True)
    inner = s.region("Inner", parent_id=gone.id, retired=True)
    tree = RegionTree([gone, inner])
    assert tree.problems(inner.id) == ()
    ((field, reason),) = tree.having(replace(inner, retired=False)).problems(inner.id)
    assert field == "parent"
    assert "Gone is retired" in reason


def test_cfg012_every_problem_of_a_region_is_listed() -> None:
    """CFG-012: one run names every problem, so a person fixes a file in one pass.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    regions = chain(MAX_REGION_DEPTH)
    last = replace(regions[-1], retired=True)
    twins = [s.region("Twin", parent_id=last.id) for _ in range(2)]
    tree = RegionTree([*regions[:-1], last, *twins])
    assert [field for field, _ in tree.problems(twins[0].id)] == ["parent", "parent", "name"]


def test_meta014_a_stored_loop_breaks_no_walk() -> None:
    """E.41: damaged data with a loop ends every walk, is named as a loop, and can be repaired.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    a = s.region("A")
    b = s.region("B", parent_id=a.id)
    leaf = s.region("Leaf", parent_id=b.id)
    tree = RegionTree([replace(a, parent_id=b.id), b, leaf])
    assert tree.names(leaf.id) == ("A", "B", "Leaf")
    assert tree.inside(a.id) == tree.inside(b.id) == {a.id, b.id, leaf.id}
    for region in (a, b, leaf):  # the leaf is not in the loop, but every path to it is
        ((field, reason),) = tree.problems(region.id)
        assert field == "parent"
        assert "inside itself" in reason
    repaired = tree.having(a)
    assert [repaired.problems(r.id) for r in (a, b, leaf)] == [(), (), ()]


def test_meta014_a_missing_parent_ends_the_path() -> None:
    """E.41: a parent that is not among the regions ends the path; nothing raises.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    orphan = s.region("Orphan", parent_id=new_id(RegionId))
    tree = RegionTree([orphan])
    assert tree.names(orphan.id) == ("Orphan",)
    assert tree.problems(orphan.id) == ()


def test_meta014_the_tree_holds_the_most_regions_in_any_shape() -> None:
    """E.41: 1,000 regions work side by side, and nested far past the limit.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    top = s.region("Top")
    flat = [s.region(f"R{n}", parent_id=top.id) for n in range(MAX_REGIONS - 1)]
    tree = RegionTree([top, *flat])
    assert len(tree.inside(top.id)) == MAX_REGIONS
    assert all(tree.problems(r.id) == () for r in flat)
    deep = chain(MAX_REGIONS)
    nested = RegionTree(deep)
    assert len(nested.path(deep[-1].id)) == len(nested.inside(deep[0].id)) == MAX_REGIONS
    assert "1000" in nested.problems(deep[0].id)[0][1]
