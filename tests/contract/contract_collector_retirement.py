"""Contract test: a retired collector in the metadata store (MPOS-012, E.89).

Subclass ``CollectorRetirementContract`` in an adapter's test module; the
``metadata_uow_factory`` fixture there supplies units of work.

Dependencies:
    pytest, contract_samples.

Example:
    >>> CollectorRetirementContract.__name__
    'CollectorRetirementContract'
"""

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_samples import T0
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.collector_retirement import restored, retired
from vakr.domain.errors import ConflictError, DuplicateError
from vakr.domain.paging import PageRequest
from vakr.ports.metadata import CollectorFilter, MetadataUnitOfWorkFactory

EVERY = CollectorFilter(include_retired=True)


class CollectorRetirementContract:
    """MPOS-012: a retired collector, in every metadata backend."""

    def test_mpos012_a_retired_collector_is_in_no_list_and_keeps_its_record(
        self, metadata_uow_factory: MetadataUnitOfWorkFactory
    ) -> None:
        """MPOS-012: only a reader that asks for it gets it; its name is free; it comes back.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        east, west = s.collector("east"), s.collector("west")
        with metadata_uow_factory() as uow:
            uow.collectors.add(east)
            uow.collectors.add(west)
            uow.commit()
        with metadata_uow_factory() as uow:
            before = uow.change_counter()
            gone = uow.collectors.update(retired(west, T0, T0.date(), ()), writer=west.managed_by)
            # A node that was built again, and starts Off (MPOS-013).
            again = uow.collectors.add(s.collector("west", starts=CollectorMode.OFF))
            uow.commit()
        with metadata_uow_factory() as uow:
            page = uow.collectors.list_page(PageRequest())
            assert ([c.id for c in page.items], page.total) == ([east.id, again.id], 2)
            assert {c.id for c in uow.collectors.list_page(PageRequest(), EVERY).items} == {
                east.id, again.id, west.id}  # fmt: skip
            assert uow.collectors.get(west.id) == gone
            assert uow.collectors.get(again.id) == again
            assert (gone.retired_at, gone.enabled, gone.version) == (T0, False, 2)
            assert uow.change_counter() == before + 1 + 2  # a collector plans anew (the new: 2)
            back = restored(gone)
            with pytest.raises(DuplicateError):  # its name belongs to the new one
                uow.collectors.update(back, writer=west.managed_by)
            uow.collectors.update(retired(again, T0, T0.date(), {gone.name}),
                                  writer=again.managed_by)  # fmt: skip
            uow.collectors.update(back, writer=west.managed_by)
            uow.commit()
        with metadata_uow_factory() as uow:
            found = uow.collectors.list_page(PageRequest()).items
            assert [(c.id, c.name, c.retired_at) for c in found] == [
                (east.id, "east", None), (west.id, "west", None)]  # fmt: skip

    def test_mpos012_two_people_at_once(
        self, metadata_uow_factory: MetadataUnitOfWorkFactory
    ) -> None:
        """MPOS-012, DB-003: the second of two changes of one version is refused.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        west = s.collector("west")
        with metadata_uow_factory() as uow:
            uow.collectors.add(west)
            uow.commit()
        with metadata_uow_factory() as uow:
            uow.collectors.update(retired(west, T0, T0.date(), ()), writer=west.managed_by)
            uow.commit()
        with metadata_uow_factory() as uow, pytest.raises(ConflictError):
            uow.collectors.update(retired(west, T0, T0.date(), ()), writer=west.managed_by)
