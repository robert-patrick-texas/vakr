"""What discovery would store of the hardware, for the ``hirdir`` scenario (ADR-038, E.46, E.49).

``core1`` is a stack of three, which hirdir records with switch 2's serial
number swapped, so the device page marks one difference in the members. Its
switch 3 went and came back, so it has 30 changes (E.46 #64), and its interface
``StackPort1/1`` has the ``ifIndex`` of a stack port (E.46 #65). ``edge-a`` is a
router with one chassis, and ``edge-b`` answers no ENTITY-MIB at all. The
values are the simulator's (``hardware_dataset``), with made-up serials.

The node holds the contract's example catalog (E.47). vakr recognizes ``core1``
as a C9300-48P by its PID, ``edge-a`` as a C8300 and ``edge-b`` as a C9300-48P
by its ``sysObjectID``. hirdir names the C9300-24P's entry for ``core1``, so its
Model row differs (E.49 #7).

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
from uuid import UUID

from tests.contract import contract_samples as samples
from tests.e2e.metadata import Seeded
from tests.simulators.snmp.hardware_dataset import PID, STACK_SERIALS
from tests.unit.inventory.source_bundles import CATALOG
from tests.unit.query.hardware_testkit import declared_stack, store_hardware
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.domain.source import HIRDIR
from vakr.inventory.source.bundle import read_bundle

SWAPPED = "FOC0000Z102"
"""The serial number hirdir records for switch 2 of ``core1``: not the one it reports."""
SHAPES = {"core1": "stack3", "edge-a": "router", "edge-b": "none"}
STACK_PORT = ("StackPort1/1", 63)
"""An interface of ``core1`` with the ``ifIndex`` of switch 1's first stack port."""
HIRDIR_MODEL = UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f000042")
"""The example catalog's C9300-24P: hirdir names it for ``core1``, which reports a C9300-48P."""


def seed_hardware(state_dir: Path, seeded: Seeded) -> None:
    """Store the hardware of three devices, hirdir's record of the stack, and the catalog.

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
            said = replace(
                declared_stack(STACK_SERIALS | {2: SWAPPED}, PID),
                catalog_entry_hid=HIRDIR_MODEL,
                model_name="Catalyst 9300",
                pid=None,
            )
            record = replace(core, from_source=replace(core.from_source, hardware=said))
            catalog = read_bundle(CATALOG.read_bytes()).catalog
            assert catalog is not None
            uow.model_catalog.replace(catalog)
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
