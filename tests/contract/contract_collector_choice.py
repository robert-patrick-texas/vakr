"""Contract test: what a person chose for each collector of a device (MPOS-009, E.83).

Subclass ``CollectorChoiceContract`` in an adapter's test module; the
``metadata_uow_factory`` fixture there supplies units of work.

Dependencies:
    pytest, contract_samples.

Example:
    >>> CollectorChoiceContract.__name__
    'CollectorChoiceContract'
"""

from dataclasses import replace
from datetime import timedelta

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_samples import T0
from vakr.domain.collector_choice import CollectorChoice, CollectorMode, chosen
from vakr.domain.errors import NotFoundError
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.inventory import API_MANAGED
from vakr.ports.metadata import MetadataUnitOfWorkFactory


class CollectorChoiceContract:
    """MPOS-009, MPOS-T09: the choices of a device, in every metadata backend."""

    def test_mpos_t09_a_choice_is_kept_and_moves_the_change_counter(
        self, metadata_uow_factory: MetadataUnitOfWorkFactory
    ) -> None:
        """MPOS-T09: each mode and the one before it come back, and a collector hears of a change.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        east, west = s.collector("east"), s.collector("west")
        plain = s.device(tags=frozenset(), groups=frozenset())
        with metadata_uow_factory() as uow:
            uow.collectors.add(east)
            uow.collectors.add(west)
            uow.devices.add(plain)
            uow.commit()
        with metadata_uow_factory() as uow:
            stored = uow.devices.get(plain.id)
            assert stored is not None
            assert stored.collector_choices == ()
            before = uow.change_counter()
        later = T0 + timedelta(microseconds=1)
        picked = chosen(stored.collector_choices, west.id, CollectorMode.OFF, T0)
        picked = chosen(picked, west.id, CollectorMode.PING, later)
        picked = chosen(picked, east.id, CollectorMode.OFF, later)
        with metadata_uow_factory() as uow:
            uow.devices.update(replace(stored, collector_choices=picked), writer=API_MANAGED)
            uow.commit()
        with metadata_uow_factory() as uow:
            found = uow.devices.get(plain.id)
            assert found is not None
            assert (found.version, uow.change_counter()) == (stored.version + 1, before + 1)
            assert found.choice_at(west.id) == CollectorChoice(
                west.id, CollectorMode.PING, later, ((CollectorMode.OFF, T0),))  # fmt: skip
            assert found.choice_at(east.id) == CollectorChoice(east.id, CollectorMode.OFF, later)
            uow.devices.update(replace(found, collector_choices=()), writer=API_MANAGED)
            uow.commit()
        with metadata_uow_factory() as uow:
            last = uow.devices.get(plain.id)
            assert last is not None
            assert (last.collector_choices, last.version) == ((), stored.version + 2)

    def test_mpos_t09_a_choice_names_a_collector_that_exists(
        self, metadata_uow_factory: MetadataUnitOfWorkFactory
    ) -> None:
        """MPOS-T09: a choice for a collector that vakr does not know is refused.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        choice = CollectorChoice(new_id(CollectorId), CollectorMode.OFF, T0)
        device = s.device(tags=frozenset(), groups=frozenset(), collector_choices=(choice,))
        with metadata_uow_factory() as uow, pytest.raises(NotFoundError):
            uow.devices.add(device)
