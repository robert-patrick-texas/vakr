"""Hand a part of the end-to-end fleet to hirdir, for the ``hirdir`` scenario (META-020, E.43).

What ``vakr inventory match`` and ``apply`` leave behind: a stack (``core1``) and
a single device that hirdir stopped (``access2``), a site and its region, and one
circuit belong to hirdir. Everything else stays vakr's own or the file's.

Dependencies:
    vakr.adapters.sqlite: The seeded metadata database.
    tests.e2e.metadata: The fleet's records.

Example:
    >>> ADDRESS
    'https://hirdir.example.net'
"""

from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

from tests.e2e.metadata import Seeded
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.domain.enums import AdminState, DeviceForm
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.reads import all_regions, all_sites

ADDRESS = "https://hirdir.example.net"
CONFIG = f"""
[inventory.source]
kind = "hirdir"
bundle = "/nonexistent/hirdir.json"
address = "{ADDRESS}"
"""


def hid(number: int) -> UUID:
    """Return the key in hirdir of one record of the scenario.

    Args:
        number: 1 the stack, 2 the stopped device, 3 the site, 4 the region, 5 the circuit.

    Returns:
        UUID: A UUIDv7, which the browser tests write out.

    Raises:
        None
    """
    return UUID(f"0193a8e2-6c1f-7a10-8b2c-{number:012x}")


def _pass(store: Any, record: Any, at: Any, **fields: object) -> None:
    """Give one record to hirdir, with what hirdir says of it.

    Args:
        store: The repository.
        record: The stored record.
        at: When.
        **fields: The fields that hirdir sets.

    Returns:
        None

    Raises:
        None
    """
    held = store.transfer_owner(record.id, HIRDIR, expected_version=record.version, at=at)
    store.update(replace(held, **fields), writer=HIRDIR)


def join_hirdir(state_dir: Path, seeded: Seeded) -> None:
    """Hand the records over.

    Args:
        state_dir: The install's state directory.
        seeded: The stored fleet.

    Returns:
        None

    Raises:
        None
    """
    store = SqliteMetadataStore(state_dir / METADATA_FILE)
    stack, stopped = seeded.devices["core1"], seeded.devices["access2"]
    try:
        with sqlite_uow_factory(store)() as uow:
            site = next(s for s in all_sites(uow) if s.name == "Dallas DC1")
            region = next(r for r in all_regions(uow) if r.name == "Central")
            at = stack.updated_at
            _pass(uow.regions, region, at, hid=hid(4))
            _pass(uow.sites, site, at, hid=hid(3))
            _pass(uow.devices, stack, at, hid=hid(1),
                  from_source=FromSource("core1", form=DeviceForm.STACK))  # fmt: skip
            _pass(uow.devices, stopped, at, hid=hid(2),
                  from_source=FromSource("access2", form=DeviceForm.SINGLE,
                                         admin_state=AdminState.DISABLED))  # fmt: skip
            port = uow.interfaces.get(seeded.interfaces["core1/Gi0/0/1"].id)
            assert port is not None
            note = replace(port.annotation, circuit_hid=hid(5))
            uow.interfaces.update(replace(port, annotation=note), writer=HIRDIR)
            uow.commit()
    finally:
        store.close()
