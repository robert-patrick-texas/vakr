"""What discovery would store of the hardware, for the ``hirdir`` scenario (ADR-038, E.46).

``core1`` is a stack of three, which hirdir records with switch 2's serial
number swapped, so the device page marks one difference. Its switch 3 went
and came back, so it has 30 changes (E.46 #64), and its interface
``StackPort1/1`` has the ``ifIndex`` of a stack port (E.46 #65). ``edge-a`` is a
router with one chassis, and ``edge-b`` answers no ENTITY-MIB at all. The
values are the simulator's (``hardware_dataset``), with made-up serials.

Dependencies:
    vakr.adapters.sqlite: The seeded metadata database.
    tests.contract.contract_samples: The interface record.
    tests.unit.query.hardware_testkit: The stored sets and what hirdir declares.

Example:
    >>> SHAPES["edge-b"]
    'none'
"""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from tests.contract import contract_samples as samples
from tests.e2e.metadata import Seeded
from tests.simulators.snmp.hardware_dataset import PID, STACK_SERIALS
from tests.unit.query.hardware_testkit import declared_stack, store_hardware
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.domain.source import HIRDIR

SWAPPED = "FOC0000Z102"
"""The serial number hirdir records for switch 2 of ``core1``: not the one it reports."""
SHAPES = {"core1": "stack3", "edge-a": "router", "edge-b": "none"}
STACK_PORT = ("StackPort1/1", 63)
"""An interface of ``core1`` with the ``ifIndex`` of switch 1's first stack port."""


def seed_hardware(state_dir: Path, seeded: Seeded) -> None:
    """Store the hardware of three devices, and hirdir's record of the stack.

    Args:
        state_dir: The install's state directory.
        seeded: The stored fleet, with ``core1`` already hirdir's.

    Returns:
        None

    Raises:
        None
    """
    store = SqliteMetadataStore(state_dir / METADATA_FILE)
    try:
        factory = sqlite_uow_factory(store)
        with factory() as uow:
            core = uow.devices.get(seeded.devices["core1"].id)
            assert core is not None
            said = declared_stack(STACK_SERIALS | {2: SWAPPED}, PID)
            record = replace(core, from_source=replace(core.from_source, hardware=said))
            uow.devices.update(record, writer=HIRDIR)
            name, if_index = STACK_PORT
            uow.interfaces.add(samples.interface(core.id, name, if_index=if_index))
            uow.commit()
        for name, shape in SHAPES.items():
            store_hardware(factory, seeded.devices[name].id, shape)
        for day, shape in ((2, "stack_missing"), (3, "stack3")):  # switch 3 goes and comes back
            at = datetime(2026, 12, day, tzinfo=UTC)
            store_hardware(factory, seeded.devices["core1"].id, shape, at=at)
    finally:
        store.close()
