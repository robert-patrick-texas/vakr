"""Region storage parity: META-014, DB-001, DB-003, META-008, blueprint E.41.

Subclass ``MetadataRegionsContract`` in an adapter's test module; the
adapter's ``conftest.py`` supplies ``metadata_uow_factory``.

Dependencies:
    pytest; tests.contract.contract_samples; vakr.ports.metadata.

Example:
    $ uv run pytest tests/contract -k MetadataRegions
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

import pytest

from tests.contract import contract_samples as s
from vakr.domain.errors import (
    ConflictError,
    DuplicateError,
    NotFoundError,
    OwnershipError,
    ValidationError,
)
from vakr.domain.ids import RegionId, new_id
from vakr.domain.inventory import API_MANAGED
from vakr.domain.paging import PageRequest
from vakr.domain.regions import Region
from vakr.ports.metadata import MetadataUnitOfWork
from vakr.ports.metadata.regions import RegionRepositories


class RegionUnitOfWork(MetadataUnitOfWork, RegionRepositories, Protocol):
    """A metadata unit of work that also stores regions."""

    def __enter__(self) -> RegionUnitOfWork:
        """Begin the unit of work.

        Args:
            None

        Returns:
            RegionUnitOfWork: This unit of work.

        Raises:
            None
        """
        ...


type Factory = Callable[[], RegionUnitOfWork]


def _store(factory: Factory, *regions: Region) -> None:
    """Commit regions, each after its parent.

    Args:
        factory: Opens units of work on one store.
        *regions: The regions, in that order.

    Returns:
        None

    Raises:
        None
    """
    with factory() as uow:
        for region in regions:
            uow.regions.add(region)
        uow.commit()


class MetadataRegionsContract:
    """META-014 for any ``MetadataUnitOfWork`` implementation."""

    def test_meta014_regions_round_trip(self, metadata_uow_factory: Factory) -> None:
        """DB-001: a region reads back equal, with its parent and as a retired one.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        top = s.region()
        inner = s.region("Central é", code="AM-C", parent_id=top.id, description="two\nlines",
                         managed_by=s.FILE_OWNER)  # fmt: skip
        gone = s.region("Gone", retired=True)
        _store(metadata_uow_factory, top, inner, gone)
        with metadata_uow_factory() as uow:
            assert [uow.regions.get(r.id) for r in (top, inner, gone)] == [top, inner, gone]
            assert uow.regions.get(new_id(RegionId)) is None
            s.assert_no_row_ids(uow.regions.list_page(PageRequest()))

    def test_meta014_regions_list_by_name_in_pages(self, metadata_uow_factory: Factory) -> None:
        """API-005: pages follow ``(name, id)`` over every level, retired regions included.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        top = s.region("b")
        twins = [s.region("a", parent_id=top.id), s.region("a", retired=True)]
        _store(metadata_uow_factory, top, *twins)
        with metadata_uow_factory() as uow:
            first = uow.regions.list_page(PageRequest(limit=2))
            second = uow.regions.list_page(PageRequest(limit=2, cursor=first.next_cursor))
        assert [r.id for r in first.items] == sorted((r.id for r in twins), key=str)
        assert [r.id for r in second.items] == [top.id]
        assert (first.total, second.next_cursor) == (3, None)

    def test_cfg012_a_name_is_unique_in_its_parent(self, metadata_uow_factory: Factory) -> None:
        """CFG-012, E.41: the parent and the name, A to Z without case, are the natural key.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        top, other = s.region("Americas"), s.region("EMEA")
        taken = s.region("Central", parent_id=top.id, retired=True)
        elsewhere = s.region("central", parent_id=other.id)
        accents = [s.region("Évry"), s.region("évry")]  # only A to Z are folded
        _store(metadata_uow_factory, top, other, taken, elsewhere, *accents)
        with metadata_uow_factory() as uow:
            for clash in (s.region("AMERICAS"), s.region("CENTRAL", parent_id=top.id)):
                with pytest.raises(DuplicateError):
                    uow.regions.add(clash)
            with pytest.raises(DuplicateError):
                uow.regions.add(replace(top, name="New name"))
            with pytest.raises(DuplicateError):
                uow.regions.update(replace(other, name="americas"), writer=API_MANAGED)
            with pytest.raises(DuplicateError):  # the move, not the name, makes the clash
                uow.regions.update(replace(elsewhere, parent_id=top.id), writer=API_MANAGED)
            renamed = uow.regions.update(replace(top, name="AMERICAS"), writer=API_MANAGED)
            assert (renamed.name, renamed.version) == ("AMERICAS", 2)

    def test_meta014_a_parent_must_exist(self, metadata_uow_factory: Factory) -> None:
        """META-014: a region names a stored parent, when it is added and when it moves.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        top = s.region()
        _store(metadata_uow_factory, top)
        nowhere = new_id(RegionId)
        with metadata_uow_factory() as uow:
            with pytest.raises(NotFoundError, match=str(nowhere)):
                uow.regions.add(s.region("Inner", parent_id=nowhere))
            with pytest.raises(NotFoundError, match=str(nowhere)):
                uow.regions.update(replace(top, parent_id=nowhere), writer=API_MANAGED)

    def test_meta014_region_updates_check_owner_and_version(
        self, metadata_uow_factory: Factory
    ) -> None:
        """DB-003, META-008: a region changes as every inventory record does.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        ours, filed = s.region(), s.region("EMEA", managed_by=s.FILE_OWNER)
        _store(metadata_uow_factory, ours, filed)
        with metadata_uow_factory() as uow:
            stored = uow.regions.update(replace(ours, code="AM", retired=True), writer=API_MANAGED)
            uow.commit()
        with metadata_uow_factory() as uow:
            assert uow.regions.get(ours.id) == stored == replace(
                ours, code="AM", retired=True, version=2)  # fmt: skip
            with pytest.raises(ConflictError):
                uow.regions.update(replace(ours, code="X"), writer=API_MANAGED)
            with pytest.raises(OwnershipError):
                uow.regions.update(replace(filed, code="X"), writer=API_MANAGED)
            with pytest.raises(ValidationError):
                uow.regions.update(replace(stored, managed_by=s.FILE_OWNER), writer=API_MANAGED)
            with pytest.raises(NotFoundError):
                uow.regions.update(s.region("Ghost"), writer=API_MANAGED)
            with pytest.raises(ValidationError):
                uow.regions.add(s.region("New", version=2))

    def test_meta014_a_region_change_moves_the_change_counter(
        self, metadata_uow_factory: Factory
    ) -> None:
        """6.2, 12.9: a cached inventory index is read again after a region changes.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        region = s.region()
        with metadata_uow_factory() as uow:
            before = uow.change_counter()
            uow.regions.add(region)
            added = uow.change_counter()
            uow.regions.update(replace(region, code="AM"), writer=API_MANAGED)
            assert before < added < uow.change_counter()
