"""Contract test: what keeps a process's copy of the inventory true (E.29, E.61 #22).

Subclass ``InventoryCopyContract`` in an adapter's test module; the
``metadata_uow_factory`` fixture there supplies units of work.

Dependencies:
    pytest, contract_samples, contract_inventory_values.

Example:
    >>> InventoryCopyContract.__name__
    'InventoryCopyContract'
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from uuid import uuid7

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_inventory_values import _read, _values
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.object_sets import ENTITY_SET, SYSTEM_SET
from vakr.domain.paging import PageRequest
from vakr.ports.metadata import InterfaceFilter, MetadataUnitOfWork

type Factory = Callable[[], MetadataUnitOfWork]


def _listed(uow: MetadataUnitOfWork, *, retired: bool = True) -> tuple[Interface, ...]:
    """Return the interfaces as the list gives them.

    Args:
        uow: An open unit of work.
        retired: Also the retired ones.

    Returns:
        tuple[Interface, ...]: In the order of the list.

    Raises:
        None
    """
    where = InterfaceFilter(include_retired=retired)
    return uow.interfaces.list_page(PageRequest(limit=500), where).items


def _seed(factory: Factory) -> tuple[Device, Device]:
    """Store two devices, one with a port in every state of the lifecycle.

    Args:
        factory: Opens units of work on one store.

    Returns:
        tuple[Device, Device]: The one with ports, and the one without.

    Raises:
        None
    """
    with factory() as uow:
        full, bare = (uow.devices.add(s.device(name)) for name in ("full", "bare"))
        for n, state in enumerate(InterfaceLifecycle):
            uow.interfaces.add(s.interface(full.id, f"Gi1/0/{9 - n}", if_index=n + 1,
                                           lifecycle=state))  # fmt: skip
        uow.commit()
    return full, bare


class InventoryCopyContract:
    """E.61 #22: the stamp, the interfaces that changed, the counts, in every backend."""

    def test_e61_22_the_stamp_moves_with_the_inventory_and_not_with_a_page(
        self, metadata_uow_factory: Factory
    ) -> None:
        """E.61 #22: any change moves the stamp; reading again does not.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        full, _ = _seed(metadata_uow_factory)
        with metadata_uow_factory() as uow:
            seen = [uow.inventory_copy.stamp()]
            assert uow.inventory_copy.stamp() == seen[0]
            uow.sites.add(s.site())
            seen.append(uow.inventory_copy.stamp())
            uow.devices.update(replace(full, comment="x"), writer=full.managed_by)
            seen.append(uow.inventory_copy.stamp())
            port = _listed(uow)[0]
            uow.interfaces.update_observed(replace(port, if_alias="new"))
            seen.append(uow.inventory_copy.stamp())
        assert len(set(seen)) == len(seen)
        assert {x.replaced for x in seen} == {seen[0].replaced}  # nothing was replaced whole

    def test_e61_22_a_copy_is_brought_up_to_date(self, metadata_uow_factory: Factory) -> None:
        """E.61 #22: from an old copy, the answer is the list: changed, new, moved in the order.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        full, bare = _seed(metadata_uow_factory)
        with metadata_uow_factory() as uow:
            held, more = uow.inventory_copy.interfaces((), 100)
            assert (held, more) == (_listed(uow), False)
            tag = uow.tags.add(s.tag())
            uow.interfaces.update_observed(replace(held[0], if_name="Te9/9/9"))  # to the end
            changed = replace(held[1], tags=frozenset({tag.id}))
            uow.interfaces.update(changed, writer=changed.managed_by)
            uow.interfaces.add(s.interface(bare.id, "Gi0/0/1"))
            uow.commit()
        with metadata_uow_factory() as uow:
            found, more = uow.inventory_copy.interfaces(held, 100)
            assert (found, more) == (_listed(uow), False)
            assert found != held
            assert uow.inventory_copy.interfaces(held, 2) == (_listed(uow)[:2], True)
            assert uow.inventory_copy.interfaces(found, len(found)) == (found, False)
        assert {i.device_id for i in found} == {full.id, bare.id}

    def test_e61_22_the_counts_are_those_of_the_list(self, metadata_uow_factory: Factory) -> None:
        """E.29, 7.5: active and all, without the retired ones, and as far as the limit.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        full, bare = _seed(metadata_uow_factory)
        with metadata_uow_factory() as uow:
            uow.interfaces.add(s.interface(bare.id, lifecycle=InterfaceLifecycle.RETIRED))
            uow.commit()
        with metadata_uow_factory() as uow:
            total = len(_listed(uow, retired=False))
            assert uow.inventory_copy.interface_counts(total) == ({full.id: (1, total)}, False)
            for limit in range(total):
                active = sum(i.lifecycle is InterfaceLifecycle.ACTIVE
                             for i in _listed(uow, retired=False)[:limit])  # fmt: skip
                expected = {full.id: (active, limit)} if limit else {}
                assert uow.inventory_copy.interface_counts(limit) == (expected, True)

    def test_e61_23_the_stamp_of_what_a_device_reports(self, metadata_uow_factory: Factory) -> None:
        """E.61 #23: a new read moves it, a read of another set or device does not.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            ValidationError: Caught: more devices than one read may name.
        """
        full, bare = _seed(metadata_uow_factory)
        ids = [bare.id, full.id]

        def store(device: DeviceId, minute: int, name: str = SYSTEM_SET) -> object:
            """Store one read, and return the stamps of the system set after it.

            Args:
                device: The device.
                minute: When the read began.
                name: The set.

            Returns:
                object: The stamps.

            Raises:
                None
            """
            at = s.T0 + timedelta(minutes=minute)
            with metadata_uow_factory() as uow:
                values = _values(device, at, sys_name="a") if name == SYSTEM_SET else []
                uow.inventory_values.replace_set(_read(device, at, set_name=name), values,
                                                 source="discovery")  # fmt: skip
                uow.commit()
            with metadata_uow_factory() as uow:
                return uow.inventory_copy.set_stamps(ids, (SYSTEM_SET,))

        with metadata_uow_factory() as uow:
            assert uow.inventory_copy.set_stamps(ids, (SYSTEM_SET,)) == {}
        first = store(full.id, 1)
        assert isinstance(first, dict)
        assert list(first) == [full.id]
        assert store(full.id, 1, ENTITY_SET) == first
        second = store(full.id, 2)
        assert isinstance(second, dict)
        assert second[full.id] != first[full.id]
        third = store(bare.id, 2)
        assert isinstance(third, dict)
        assert (third[full.id], set(third)) == (second[full.id], set(ids))
        with metadata_uow_factory() as uow:
            uow.inventory_values.drop_set(full.id, SYSTEM_SET)
            assert set(uow.inventory_copy.set_stamps(ids, (SYSTEM_SET,))) == {bare.id}
            assert uow.inventory_copy.set_stamps((), (SYSTEM_SET,)) == {}
            with pytest.raises(ValidationError):
                uow.inventory_copy.set_stamps([DeviceId(uuid7())] * 1001, (SYSTEM_SET,))
