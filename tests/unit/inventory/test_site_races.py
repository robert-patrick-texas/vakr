"""Races on SQLite: no retired site holds a device, and bulk changes stay all or nothing (E.37).

A unit of work reads from one snapshot until its first write, so another
admin can commit between an editor's checks and its writes. Each test makes
that happen: through the ``checks`` callable, which the editors call after
their first read and before their first write, or by wrapping the next
write. E.37 decision 14 says a device never ends at a retired site, so each
writer reads the site again by UUID after its write (``vakr.inventory.writes``).
Bulk moves and retirements are one unit of work, so a refusal of a later
device leaves the earlier ones unchanged (decision 15). Addresses are RFC
5737 documentation addresses.

Dependencies:
    pytest; the SQLite metadata adapter; vakr.inventory.edits, apply, import_apply.

Example:
    $ uv run pytest tests/unit/inventory/test_site_races.py
"""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.adapters.sqlite.sqlite_testkit import factory, migrated_store
from tests.unit.query.query_testkit import Fleet
from vakr.adapters.sqlite.metadata.devices import SqliteDeviceRepository
from vakr.api.error_handlers import _domain_answer
from vakr.domain.enums import AdminState
from vakr.domain.errors import ConflictError
from vakr.domain.inventory import Device
from vakr.inventory.apply import apply_inventory
from vakr.inventory.edits import device_bulk
from vakr.inventory.edits.device_bulk import DeviceBulkEditor
from vakr.inventory.edits.devices import DeviceEditor
from vakr.inventory.edits.sites import SiteEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.import_apply import apply_import
from vakr.inventory.import_file import parse_import
from vakr.inventory.model import DeviceEntry, InventoryFile
from vakr.inventory.validate import Checks
from vakr.ports.metadata import MetadataUnitOfWorkFactory

CHECKS = Checks(frozenset({"network-v2c"}))
"""One credential name; no secret is involved (SEC-001)."""


@pytest.fixture
def uow(tmp_path: Path) -> Iterator[MetadataUnitOfWorkFactory]:
    """Open a migrated SQLite metadata store with the site ``dal1``.

    Args:
        tmp_path: Directory for the database.

    Yields:
        MetadataUnitOfWorkFactory: Opens units of work on it.

    Returns:
        Iterator[MetadataUnitOfWorkFactory]: The factory, once.

    Raises:
        None
    """
    store = migrated_store(tmp_path / "metadata.db")
    made = factory(store)
    SiteEditor(made, Fleet().clock).create({"name": "dal1"}, actor="alice")
    yield made
    store.close()


def add(uow: MetadataUnitOfWorkFactory, name: str, address: str) -> Device:
    """Commit an API-managed device with a credential and no site.

    Args:
        uow: Opens units of work.
        name: Device name.
        address: Poll address.

    Returns:
        Device: The stored device.

    Raises:
        None
    """
    with uow() as w:
        device = w.devices.add(samples.device(name, poll_address=address,
                                              credential_ref="network-v2c", tags=frozenset(),
                                              groups=frozenset()))  # fmt: skip
        w.commit()
    return device


def retire_dal1(uow: MetadataUnitOfWorkFactory, rename: bool = False) -> None:
    """Act as another admin: retire ``dal1``, renaming it in the same change if asked.

    Args:
        uow: Opens units of work.
        rename: Also rename it, which a lookup by name would miss.

    Returns:
        None

    Raises:
        None
    """
    with uow() as r:
        site = samples.site_named(r, "dal1")
    assert site is not None
    change: dict[str, Any] = {"retired": True} | ({"name": "dal1-old"} if rename else {})
    SiteEditor(uow, Fleet().clock).update(site.id, change, version=None, actor="bob")


def before_add(monkeypatch: pytest.MonkeyPatch, act: Callable[[], None]) -> None:
    """Run ``act`` once, just before the next device is added: after the reads, before the write.

    Args:
        monkeypatch: Pytest's patcher.
        act: What the other admin does.

    Returns:
        None

    Raises:
        None
    """
    real, fired = SqliteDeviceRepository.add, []

    def racing(self: SqliteDeviceRepository, entity: Device) -> Device:
        """Let the other admin act once, then add the device.

        Args:
            self: The repository.
            entity: The device.

        Returns:
            Device: What the real ``add`` stored.

        Raises:
            None
        """
        if not fired:
            fired.append(act())
        return real(self, entity)

    monkeypatch.setattr(SqliteDeviceRepository, "add", racing)


def site_of(uow: MetadataUnitOfWorkFactory, name: str) -> tuple[bool, bool]:
    """Tell whether a device exists and whether its site is retired.

    Args:
        uow: Opens units of work.
        name: Device name.

    Returns:
        tuple[bool, bool]: It exists; it sits at a retired site.

    Raises:
        None
    """
    with uow() as r:
        device = r.devices.get_by_name(name)
        site = r.sites.get(device.site_id) if device and device.site_id else None
    return device is not None, bool(site and site.retired)


def test_e37_a_rename_and_retirement_do_not_hide_a_retired_site(
    uow: MetadataUnitOfWorkFactory,
) -> None:
    """E.37 #14: the device's new site is read again by UUID, so the rename cannot hide it.

    Args:
        uow: The store.

    Returns:
        None

    Raises:
        None
    """
    a = add(uow, "a", "192.0.2.1")

    def racing() -> Checks:
        """Rename and retire ``dal1`` after the editor's read, then give the checks.

        Args:
            None

        Returns:
            Checks: The usual checks.

        Raises:
            None
        """
        retire_dal1(uow, rename=True)
        return CHECKS

    devices = DeviceEditor(uow, Fleet().clock, racing)
    with pytest.raises(InventoryError, match="retired while this change was made"):
        devices.update(a.id, {"site": "dal1"}, version=None, actor="alice")
    with uow() as r:
        stored = r.devices.get(a.id)
    assert stored is not None
    assert stored.site_id is None


def test_e37_a_new_device_refuses_a_site_retired_after_the_read(
    uow: MetadataUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.37 #14: ``DeviceEditor.create`` checks the site again after its write.

    Args:
        uow: The store.
        monkeypatch: Pytest's patcher.

    Returns:
        None

    Raises:
        None
    """
    before_add(monkeypatch, lambda: retire_dal1(uow))
    devices = DeviceEditor(uow, Fleet().clock, lambda: CHECKS)
    with pytest.raises(InventoryError, match="retired while this change was made") as caught:
        devices.create({"name": "edge9", "address": "192.0.2.9", "site": "dal1"}, actor="alice")
    assert [i.path for i in caught.value.issues] == ["site"]
    assert site_of(uow, "edge9") == (False, False)


def test_e37_inventory_apply_refuses_a_site_retired_while_it_runs(
    uow: MetadataUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.37 #14, DB-002: ``vakr inventory apply`` checks the site after its writes.

    Args:
        uow: The store.
        monkeypatch: Pytest's patcher.

    Returns:
        None

    Raises:
        None
    """
    before_add(monkeypatch, lambda: retire_dal1(uow, rename=True))
    entry = DeviceEntry("devices[0]", "edge9", "192.0.2.9", site="dal1", credential="network-v2c")
    with pytest.raises(InventoryError) as caught:
        apply_inventory(uow, InventoryFile("inventory.toml", devices=(entry,)), CHECKS,
                        "cli:netops", Fleet().clock)  # fmt: skip
    assert [i.path for i in caught.value.issues] == ["devices[0].site"]
    assert site_of(uow, "edge9") == (False, False)


def test_e37_inventory_import_refuses_a_site_retired_while_it_runs(
    uow: MetadataUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.37 #14, E.38 #6: ``vakr inventory import --apply`` checks the site after its writes.

    Args:
        uow: The store.
        monkeypatch: Pytest's patcher.

    Returns:
        None

    Raises:
        None
    """
    before_add(monkeypatch, lambda: retire_dal1(uow))
    raw = b"name,address,site,credential\nedge9,192.0.2.9,dal1,network-v2c\n"
    with pytest.raises(InventoryError) as caught:
        apply_import(uow, parse_import(raw, "devices.csv", None, None), CHECKS, "cli:netops",
                     Fleet().clock)  # fmt: skip
    assert [i.path for i in caught.value.issues] == ["row 2.site"]  # as the CSV rows count
    assert "retired while this change was made" in caught.value.issues[0].reason
    assert site_of(uow, "edge9") == (False, False)


def test_e37_a_bulk_move_writes_nothing_when_a_later_device_changed(
    uow: MetadataUnitOfWorkFactory,
) -> None:
    """E.37 #15, DB-003: device ``b`` changed meanwhile, so ``a`` does not move either; 409.

    Args:
        uow: The store.

    Returns:
        None

    Raises:
        None
    """
    a, b = add(uow, "a", "192.0.2.1"), add(uow, "b", "192.0.2.2")
    devices = DeviceEditor(uow, Fleet().clock, lambda: CHECKS)

    def racing() -> Checks:
        """Change ``b`` after the bulk editor's read, then give the checks.

        Args:
            None

        Returns:
            Checks: The usual checks.

        Raises:
            None
        """
        devices.update(b.id, {"comment": "someone else"}, version=None, actor="bob")
        return CHECKS

    bulk = DeviceBulkEditor(uow, Fleet().clock, racing)
    with pytest.raises(ConflictError) as caught:
        bulk.move([a.id, b.id], "dal1", actor="alice")
    assert _domain_answer(caught.value)[:2] == (409, "conflict")
    with uow() as r:
        assert [d.site_id for d in (r.devices.get(a.id), r.devices.get(b.id)) if d] == [None, None]


def test_e37_a_bulk_retirement_writes_nothing_when_a_later_device_changed(
    uow: MetadataUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.37 #15, META-009, DB-003: ``b`` changed meanwhile, so ``a`` is not retired either; 409.

    Args:
        uow: The store.
        monkeypatch: Pytest's patcher.

    Returns:
        None

    Raises:
        None
    """
    a, b = add(uow, "a", "192.0.2.1"), add(uow, "b", "192.0.2.2")
    devices = DeviceEditor(uow, Fleet().clock, lambda: CHECKS)
    real, fired = device_bulk.store_retire, []

    def racing(*args: Any, **kwargs: Any) -> Any:
        """Change ``b`` once, before the first retirement is written, then retire.

        Args:
            *args: ``store_retire``'s arguments.
            **kwargs: Its keyword arguments.

        Returns:
            Any: What the real ``store_retire`` returned.

        Raises:
            None
        """
        if not fired:  # before the first write, so the other admin can commit
            fired.append(devices.update(b.id, {"comment": "x"}, version=None, actor="bob"))
        return real(*args, **kwargs)

    monkeypatch.setattr(device_bulk, "store_retire", racing)
    bulk = DeviceBulkEditor(uow, Fleet().clock, lambda: CHECKS)
    with pytest.raises(ConflictError) as caught:
        bulk.retire([a.id, b.id], actor="alice")
    assert _domain_answer(caught.value)[:2] == (409, "conflict")
    with uow() as r:
        states = [d.admin_state for d in (r.devices.get(a.id), r.devices.get(b.id)) if d]
    assert states == [AdminState.ENABLED, AdminState.ENABLED]
