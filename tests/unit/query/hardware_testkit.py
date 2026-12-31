"""Store the simulator's hardware for a device, as discovery would (ADR-038 phase 1a).

The read side's tests (the query, the API, the CLI and the browser's seed)
need what discovery would have stored: the ``system``, ``entity-physical``
and ``cisco-stackwise`` sets of a shape of ``hardware_dataset``. The values
come from the reference read in ``test_observed_hardware``, so
the fixtures, the set files and the derivation stay checked together.

Dependencies:
    tests.unit.domain.test_observed_hardware: The reference read.
    vakr.ports.metadata: The store.

Example:
    >>> SHAPES
    ('stack3', 'stack_missing', 'router', 'none')
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime

import pytest

from tests.unit.domain.test_observed_hardware import sets
from vakr.adapters.memory.metadata_inventory_values import MemoryInventoryValueRepository
from vakr.domain.hardware import DeclaredHardware, DeclaredMember
from vakr.domain.ids import DeviceId
from vakr.domain.set_values import StoredSet
from vakr.ports.metadata import MetadataUnitOfWorkFactory

SHAPES = ("stack3", "stack_missing", "router", "none")


def store_hardware(metadata: MetadataUnitOfWorkFactory, device_id: DeviceId, shape: str, *,
                   at: datetime | None = None,
                   swap: Mapping[tuple[str, str], str | None] | None = None) -> None:  # fmt: skip
    """Store a shape's three sets for one device, and commit.

    A later read at another time adds a change for each value that differs.

    Args:
        metadata: Opens a metadata unit of work.
        device_id: The device.
        shape: One of ``SHAPES``; ``none`` has no ENTITY-MIB at all.
        at: When the reads ended; ``None`` for the reference read's time.
        swap: Other values by object and row index; ``None`` for a value not read.

    Returns:
        None

    Raises:
        None
    """
    with metadata() as uow:
        for stored in sets(shape).values():
            when = at or stored.read.read_at
            found: dict[tuple[str, str], str | None] = {
                (v.object_name, v.row_index): v.value for v in stored.values
            }
            found.update(swap or {})
            values = [replace(v, device_id=device_id, since=when, value=value)
                      for v in stored.values
                      if (value := found[v.object_name, v.row_index]) is not None]  # fmt: skip
            uow.inventory_values.replace_set(replace(stored.read, device_id=device_id,
                                                     read_at=when), values,
                                             source="discovery")  # fmt: skip
        uow.commit()


def count_reads(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count the memory store's reads of object sets, so a test can check there is one a page.

    Args:
        monkeypatch: Wraps ``MemoryInventoryValueRepository.sets``.

    Returns:
        list[int]: The number of devices of each read, in order.

    Raises:
        None
    """
    calls: list[int] = []
    real = MemoryInventoryValueRepository.sets

    def counted(
        self: MemoryInventoryValueRepository,
        device_ids: Sequence[DeviceId],
        set_names: Sequence[str] | None = None,
    ) -> dict[DeviceId, dict[str, StoredSet]]:
        """Count one read, then make it.

        Args:
            self: The repository.
            device_ids: The devices.
            set_names: The sets.

        Returns:
            dict[DeviceId, dict[str, StoredSet]]: What the store holds.

        Raises:
            None
        """
        calls.append(len(device_ids))
        return real(self, device_ids, set_names)

    monkeypatch.setattr(MemoryInventoryValueRepository, "sets", counted)
    return calls


def declared_stack(serials: dict[int, str], pid: str) -> DeclaredHardware:
    """Return what hirdir would declare of a stack of these members.

    Args:
        serials: Each member's serial number on record, by position.
        pid: The PID of every member and of the stack.

    Returns:
        DeclaredHardware: Vendor Cisco, the active member's serial, and the members.

    Raises:
        None
    """
    members = tuple(
        DeclaredMember(position=n, role="master" if n == 1 else "member", serial_number=s, pid=pid)
        for n, s in sorted(serials.items())
    )
    return DeclaredHardware(vendor="Cisco", pid=pid, model_name="Catalyst 9300 48-port PoE+",
                            type="switch", function="access", serial_number=serials[1],
                            expected_members=len(serials), members=members)  # fmt: skip
