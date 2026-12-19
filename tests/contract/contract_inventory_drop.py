"""Contract test: dropping a set a device no longer takes (ADR-038, E.46).

Subclass ``InventoryDropContract`` in an adapter's test module; the
``metadata_uow_factory`` fixture there supplies units of work.

Dependencies:
    tests.contract.contract_inventory_values: The store's test helpers.
    vakr.domain: The set records.

Example:
    >>> InventoryDropContract.__name__
    'InventoryDropContract'
"""

from datetime import timedelta

from tests.contract.contract_inventory_values import T0, Factory, _device, _read, _store, _values
from vakr.domain.object_sets import SYSTEM_SET


class InventoryDropContract:
    """``drop_set`` on any metadata adapter."""

    def test_e46_a_dropped_set_leaves_values_and_read(self, metadata_uow_factory: Factory) -> None:
        """E.46 #29: drop_set removes the values and the read, and keeps the history.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        dev, later = _device(metadata_uow_factory), T0 + timedelta(hours=1)
        _store(metadata_uow_factory, _read(dev, T0), _values(dev, T0, sys_name="sw-1"))
        _store(metadata_uow_factory, _read(dev, later), _values(dev, later, sys_name="sw-2"))
        with metadata_uow_factory() as uow:
            uow.inventory_values.drop_set(dev, SYSTEM_SET)
            uow.inventory_values.drop_set(dev, "never-read")
            uow.commit()
        with metadata_uow_factory() as uow:
            assert uow.inventory_values.sets([dev]) == {}
            assert [c.new_value for c in uow.inventory_values.history(dev)] == ["sw-2"]
        found = _store(metadata_uow_factory, _read(dev, later), _values(dev, later, sys_name="x"))
        assert found == ()  # read again: a new baseline
