"""Storage parity for object-set values and declared hardware: ADR-038, META-001, DISC-008.

Subclass ``InventoryValuesContract`` in an adapter's test module; the
adapter's ``conftest.py`` supplies ``metadata_uow_factory``.

Dependencies:
    pytest; tests.contract.contract_samples; vakr.ports.metadata.

Example:
    $ uv run pytest tests/contract -k InventoryValues
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid7

import pytest

from tests.contract import contract_samples as s
from vakr.domain.enums import DeviceForm
from vakr.domain.errors import ValidationError
from vakr.domain.hardware import DeclaredHardware, DeclaredMember
from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import ENTITY_SET, MAX_CHANGES_PER_DEVICE, SYSTEM_SET
from vakr.domain.set_values import ReadOutcome, SetRead, SetValue
from vakr.domain.source import FromSource
from vakr.ports.metadata import MetadataUnitOfWork

type Factory = Callable[[], MetadataUnitOfWork]

T0 = datetime(2026, 12, 1, tzinfo=UTC)
DECLARED = DeclaredHardware(
    "Cisco", "C9300-48P", "Catalyst 9300 48-port PoE+", uuid7(), "hardware", "switch", "access",
    "FOC0000A101", 3,
    (DeclaredMember(uuid7(), 1, "master", "FOC0000A101", "C9300-48P"),
     DeclaredMember(uuid7(), 2, "member", "FOC0000A102", "C9300-48P", "sw-2")),
)  # fmt: skip


def _device(factory: Factory) -> DeviceId:
    """Store a device and return its ID.

    Args:
        factory: The unit-of-work factory.

    Returns:
        DeviceId: The device.

    Raises:
        None
    """
    with factory() as uow:
        device = uow.devices.add(s.device("stack-1", poll_address="stack-1.example.net"))
        uow.commit()
    return device.id


def _read(device: DeviceId, at: datetime, outcome: ReadOutcome = ReadOutcome.COMPLETE,
          set_name: str = SYSTEM_SET, failed: tuple[str, ...] = ()) -> SetRead:  # fmt: skip
    """Build a read.

    Args:
        device: The device.
        at: When it began.
        outcome: How it went.
        set_name: The set.
        failed: The objects whose read failed.

    Returns:
        SetRead: The read.

    Raises:
        None
    """
    return SetRead(device, set_name, at, outcome, failed=failed)


def _values(device: DeviceId, at: datetime, **texts: str) -> list[SetValue]:
    """Build scalar values of the ``system`` set.

    Args:
        device: The device.
        at: The read time.
        **texts: Object name to value.

    Returns:
        list[SetValue]: The values.

    Raises:
        None
    """
    return [SetValue(device, SYSTEM_SET, name, "0", text, at) for name, text in texts.items()]


def _store(factory: Factory, read: SetRead, values: list[SetValue]) -> tuple:
    """Store one read and commit.

    Args:
        factory: The unit-of-work factory.
        read: The read.
        values: Its values.

    Returns:
        tuple: The changes.

    Raises:
        None
    """
    with factory() as uow:
        found = uow.inventory_values.replace_set(read, values, source="discovery")
        uow.commit()
    return found


class InventoryValuesContract:
    """The object-set store and declared hardware on any metadata adapter."""

    def test_adr038_declared_hardware_round_trips(self, metadata_uow_factory: Factory) -> None:
        """ADR-038, META-016: every declared field and member is stored as given.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        said = FromSource(form=DeviceForm.STACK, hardware=DECLARED)
        with metadata_uow_factory() as uow:
            stored = uow.devices.add(s.device("stack-2", poll_address="192.0.2.12",
                                              from_source=said))  # fmt: skip
            uow.commit()
        with metadata_uow_factory() as uow:
            again = uow.devices.get(stored.id)
        assert again is not None
        assert again.from_source.hardware == DECLARED

    def test_disc004_a_first_read_is_the_baseline(self, metadata_uow_factory: Factory) -> None:
        """DISC-004, ADR-038: the first read stores values and writes no history.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        dev = _device(metadata_uow_factory)
        first = _values(dev, T0, sys_name="stack-1.example.net", sys_location="Lab 1")
        found = _store(metadata_uow_factory, _read(dev, T0), first)
        assert found == ()
        with metadata_uow_factory() as uow:
            stored = uow.inventory_values.sets([dev])[dev][SYSTEM_SET]
            assert [(v.object_name, v.value) for v in stored.values] == [
                ("sys_location", "Lab 1"),
                ("sys_name", "stack-1.example.net"),
            ]
            assert stored.read.outcome is ReadOutcome.COMPLETE
            assert uow.inventory_values.history(dev) == ()

    def test_adr038_changes_appear_and_go_in_the_history(self, metadata_uow_factory: Factory
                                                          ) -> None:  # fmt: skip
        """ADR-038 decision 1: a change, an appearance and a disappearance; ``since`` stays.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        dev, t1 = _device(metadata_uow_factory), T0 + timedelta(days=1)
        _store(
            metadata_uow_factory, _read(dev, T0), _values(dev, T0, sys_name="a", sys_contact="x")
        )
        second = _values(dev, t1, sys_name="b", sys_location="Lab", sys_contact="x")
        found = _store(metadata_uow_factory, _read(dev, t1), second)
        assert {(c.object_name, c.old_value, c.new_value) for c in found} == {
            ("sys_name", "a", "b"),
            ("sys_location", None, "Lab"),
        }
        with metadata_uow_factory() as uow:
            values = {
                v.object_name: v for v in uow.inventory_values.sets([dev])[dev][SYSTEM_SET].values
            }
            assert values["sys_contact"].since == T0
            assert values["sys_name"].since == t1
            assert len(uow.inventory_values.history(dev)) == 2
        gone = _store(metadata_uow_factory, _read(dev, t1 + timedelta(days=1)), [])
        assert {(c.object_name, c.new_value) for c in gone} == {
            ("sys_name", None),
            ("sys_location", None),
            ("sys_contact", None),
        }

    def test_disc008_a_failed_read_keeps_what_was_read(self, metadata_uow_factory: Factory
                                                       ) -> None:  # fmt: skip
        """DISC-008: a failed read, or a failed object, never erases earlier values.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        dev, t1 = _device(metadata_uow_factory), T0 + timedelta(days=1)
        _store(
            metadata_uow_factory, _read(dev, T0), _values(dev, T0, sys_name="a", sys_contact="x")
        )
        assert _store(metadata_uow_factory, _read(dev, t1, ReadOutcome.FAILED), []) == ()
        part = _read(dev, t1, ReadOutcome.PARTIAL, failed=("sys_contact",))
        _store(metadata_uow_factory, part, _values(dev, t1, sys_name="a"))
        with metadata_uow_factory() as uow:
            stored = uow.inventory_values.sets([dev])[dev][SYSTEM_SET]
            assert [(v.object_name, v.value) for v in stored.values] == [
                ("sys_contact", "x"),
                ("sys_name", "a"),
            ]
            assert stored.read.failed == ("sys_contact",)

    def test_e46_history_keeps_the_newest_changes(self, metadata_uow_factory: Factory) -> None:
        """E.46: a device's history is pruned to its newest ``MAX_CHANGES_PER_DEVICE``.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        dev = _device(metadata_uow_factory)
        _store(metadata_uow_factory, _read(dev, T0), _values(dev, T0, sys_name="n0"))
        for n in range(1, MAX_CHANGES_PER_DEVICE + 6):
            at = T0 + timedelta(minutes=n)
            _store(metadata_uow_factory, _read(dev, at), _values(dev, at, sys_name=f"n{n}"))
        with metadata_uow_factory() as uow:
            kept = uow.inventory_values.history(dev)
        assert len(kept) == MAX_CHANGES_PER_DEVICE
        assert kept[0].new_value == f"n{MAX_CHANGES_PER_DEVICE + 5}"
        assert kept[-1].old_value == "n5"

    def test_meta001_sets_read_many_devices_and_some_sets(self, metadata_uow_factory: Factory
                                                          ) -> None:  # fmt: skip
        """META-001: one call reads a page of devices; a set never read is absent.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        dev = _device(metadata_uow_factory)
        with metadata_uow_factory() as uow:
            other = uow.devices.add(s.device("rtr-9", poll_address="192.0.2.9")).id
            uow.commit()
        _store(metadata_uow_factory, _read(dev, T0), _values(dev, T0, sys_name="a"))
        bare = _read(other, T0, ReadOutcome.UNSUPPORTED, set_name=ENTITY_SET)
        _store(metadata_uow_factory, bare, [])
        with metadata_uow_factory() as uow:
            both = uow.inventory_values.sets([dev, other])
            only = uow.inventory_values.sets([dev, other], [ENTITY_SET])
        assert set(both) == {dev, other}
        assert set(both[dev]) == {SYSTEM_SET}
        assert set(only) == {other}
        assert only[other][ENTITY_SET].values == ()

    def test_e46_a_read_keeps_the_address_and_key_it_began_with(self, metadata_uow_factory: Factory
                                                                ) -> None:  # fmt: skip
        """E.46 #39, #59: the device's address and hirdir key go with each read, as given.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        dev, key = _device(metadata_uow_factory), uuid7()
        first = replace(_read(dev, T0), poll_address="stack-1.example.net", hid=key)
        _store(metadata_uow_factory, first, _values(dev, T0, sys_name="a"))
        with metadata_uow_factory() as uow:
            assert uow.inventory_values.sets([dev])[dev][SYSTEM_SET].read == first
        later = replace(first, read_at=T0 + timedelta(days=1), poll_address="192.0.2.12", hid=None)
        _store(metadata_uow_factory, later, _values(dev, later.read_at, sys_name="a"))
        with metadata_uow_factory() as uow:
            assert uow.inventory_values.sets([dev])[dev][SYSTEM_SET].read == later
        with pytest.raises(ValidationError):
            replace(first, poll_address="not an address")

    def test_adr038_a_value_of_another_set_is_refused(self, metadata_uow_factory: Factory
                                                      ) -> None:  # fmt: skip
        """ADR-038: a read stores only its own device's and set's values.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        dev = _device(metadata_uow_factory)
        wrong = [replace(v, set_name=ENTITY_SET) for v in _values(dev, T0, sys_name="a")]
        with pytest.raises(ValidationError), metadata_uow_factory() as uow:
            uow.inventory_values.replace_set(_read(dev, T0), wrong, source="discovery")
