"""Storage parity for an inventory source: META-016, META-020, META-021, CFG-020, blueprint E.43.

Subclass ``MetadataSourceContract`` in an adapter's test module; the
adapter's ``conftest.py`` supplies ``metadata_uow_factory``.

Dependencies:
    pytest; tests.contract.contract_samples; vakr.ports.metadata.

Example:
    $ uv run pytest tests/contract -k MetadataSource
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Any
from uuid import uuid7

import pytest

from tests.contract import contract_samples as s
from vakr.domain.decides import DECIDED
from vakr.domain.enums import AdminState, DeviceForm, InterestClass
from vakr.domain.errors import DuplicateError, OwnershipError
from vakr.domain.ids import TagId
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Device, Site
from vakr.domain.ownership import API_MANAGED, ManagedBy
from vakr.domain.regions import Region
from vakr.domain.source import HIRDIR, FromSource
from vakr.ports.metadata import MetadataUnitOfWork

type Factory = Callable[[], MetadataUnitOfWork]

FILE = ManagedBy.file("inventory.toml")
SAID = FromSource("core1", "core1.example.net", uuid7(), "Example Ops", DeviceForm.STACK,
                  AdminState.MAINTENANCE)  # fmt: skip
CIRCUIT = InterfaceAnnotation(
    is_wan_circuit=True, carrier="Example Carrier", carrier_circuit_id="ABC/1",
    enterprise_circuit_id="EXC-1", circuit_type="Satellite", port_bps=10**9, down_bps=10**8,
    up_bps=10**7, circuit_hid=uuid7(), carrier_hid=uuid7(),
)  # fmt: skip


def known(**overrides: Any) -> Device:
    """Build a device that hirdir manages.

    Args:
        **overrides: Field values to replace.

    Returns:
        Device: The device, with a key in hirdir.

    Raises:
        None
    """
    base: dict[str, Any] = {"managed_by": HIRDIR, "hid": uuid7(), "from_source": SAID}
    return s.device(**base | overrides)


def add(factory: Factory, device: Device, *interfaces: Interface) -> None:
    """Commit a device and its interfaces.

    Args:
        factory: Opens units of work on one store.
        device: The device.
        *interfaces: Its interfaces.

    Returns:
        None

    Raises:
        None
    """
    with factory() as uow:
        uow.devices.add(device)
        for interface in interfaces:
            uow.interfaces.add(interface)
        uow.commit()


class MetadataSourceContract:
    """What every metadata adapter holds about a record that an inventory source manages."""

    def test_meta016_every_field_of_a_source_round_trips(self, metadata_uow_factory: Factory
                                                         ) -> None:  # fmt: skip
        """META-016: the keys, the source's fields and a free circuit type come back as stored.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        device = known(own_admin_state=AdminState.ENABLED)
        port = s.interface(device.id, annotation=CIRCUIT)
        region = s.region(hid=uuid7(), managed_by=HIRDIR)
        site = s.site(hid=uuid7(), managed_by=HIRDIR, region_id=region.id)
        add(metadata_uow_factory, device, port)
        with metadata_uow_factory() as uow:
            uow.regions.add(region)
            uow.sites.add(site)
            uow.commit()
        with metadata_uow_factory() as uow:
            assert uow.devices.get(device.id) == device
            assert uow.interfaces.get(port.id) == port
            assert uow.regions.get(region.id) == region
            assert uow.sites.get(site.id) == site
        assert device.admin_state is AdminState.MAINTENANCE  # the stricter of the two (META-021)

    def test_e45_hirdirs_ping_is_kept(self, metadata_uow_factory: Factory) -> None:
        """META-021, E.45 #11: a source's ``ping`` comes back as stored, beside vakr's own state.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        device = known(from_source=replace(SAID, admin_state=AdminState.PING))
        add(metadata_uow_factory, device)
        with metadata_uow_factory() as uow:
            assert uow.devices.get(device.id) == device
        assert (device.own_admin_state, device.admin_state) == (AdminState.ENABLED, AdminState.PING)

    def test_meta016_a_key_is_unique_among_the_records_in_use(self, metadata_uow_factory: Factory
                                                              ) -> None:  # fmt: skip
        """META-016: two devices in use never share a key; a retired one may keep it.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        first = known()
        add(metadata_uow_factory, first)
        second = known(name="core2", hid=first.hid)
        with metadata_uow_factory() as uow, pytest.raises(DuplicateError, match="hid"):
            uow.devices.add(second)
        ended = replace(first, from_source=replace(SAID, admin_state=AdminState.RETIRED))
        with metadata_uow_factory() as uow:
            uow.devices.update(ended, writer=HIRDIR)
            uow.devices.add(second)
            uow.commit()
        assert first.hid is not None
        with metadata_uow_factory() as uow:
            found = uow.devices.get_by_hid(first.hid)
            assert uow.devices.get_by_hid(uuid7()) is None
        assert found == second  # the one in use comes before the retired one

    @pytest.mark.parametrize(
        "change",
        [
            {"name": "core9"},
            {"poll_address": "192.0.2.99"},
            {"site_id": None},
            {"hid": None},
            {"from_source": FromSource()},
            {"own_admin_state": AdminState.RETIRED},
        ],
        ids=lambda c: next(iter(c)),
    )
    def test_cfg020_an_admin_cannot_change_what_hirdir_decides(
        self, metadata_uow_factory: Factory, change: dict[str, object]
    ) -> None:
        """CFG-020, META-020: each closed field of a device is refused, whoever else writes.

        Args:
            metadata_uow_factory: Opens units of work on one store.
            change: The field that changes.

        Returns:
            None

        Raises:
            None
        """
        site = s.site()
        device = known(site_id=site.id)
        with metadata_uow_factory() as uow:
            uow.sites.add(site)
            uow.devices.add(device)
            uow.commit()
        for writer in (API_MANAGED, FILE):
            with metadata_uow_factory() as uow, pytest.raises(OwnershipError):
                uow.devices.update(replace(device, **change), writer=writer)
        with metadata_uow_factory() as uow:
            assert uow.devices.update(replace(device, **change), writer=HIRDIR).version == 2

    def test_cfg020_an_admin_changes_what_is_vakrs_own(self, metadata_uow_factory: Factory
                                                       ) -> None:  # fmt: skip
        """CFG-020, META-020, META-021: credential, intervals, tags, comment and vakr's state.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        device, label = known(), s.tag("lab")
        add(metadata_uow_factory, device)
        mine: dict[str, Any] = {
            "credential_ref": "network-v2c", "poll_interval_s": 120, "comment": "Watch it.",
            "tags": frozenset({TagId(label.id)}), "own_admin_state": AdminState.DISABLED,
        }  # fmt: skip
        with metadata_uow_factory() as uow:
            uow.tags.add(label)
            changed = uow.devices.update(replace(device, **mine), writer=API_MANAGED)
            uow.commit()
        assert changed.admin_state is AdminState.DISABLED  # stricter than hirdir's maintenance
        with metadata_uow_factory() as uow, pytest.raises(OwnershipError):
            uow.devices.update(replace(changed, comment=""), writer=FILE)  # a file may not

    @pytest.mark.parametrize("owner", [API_MANAGED, FILE], ids=str)
    def test_cfg020_only_a_source_writes_a_key(self, metadata_uow_factory: Factory,
                                               owner: ManagedBy) -> None:  # fmt: skip
        """CFG-020: nobody types a ``hid``, also on a record that hirdir does not manage.

        Args:
            metadata_uow_factory: Opens units of work on one store.
            owner: The owner of every record.

        Returns:
            None

        Raises:
            None
        """
        device, site = s.device(managed_by=owner), s.site(managed_by=owner)
        port = s.interface(device.id, managed_by=owner)
        add(metadata_uow_factory, device, port)
        with metadata_uow_factory() as uow:
            uow.sites.add(site)
            uow.commit()
        keyed = replace(port, annotation=InterfaceAnnotation(circuit_hid=uuid7()))
        with metadata_uow_factory() as uow:
            for repository, record in ((uow.devices, replace(device, hid=uuid7())),
                                       (uow.sites, replace(site, hid=uuid7())),
                                       (uow.interfaces, keyed)):  # fmt: skip
                with pytest.raises(OwnershipError):
                    repository.update(record, writer=owner)  # ty: ignore[invalid-argument-type]

    @pytest.mark.parametrize("owner", [API_MANAGED, FILE], ids=str)
    def test_cfg020_hirdir_decides_the_circuit_alone(self, metadata_uow_factory: Factory,
                                                     owner: ManagedBy) -> None:  # fmt: skip
        """CFG-020: with a circuit from hirdir the owner keeps the tier, and hirdir the circuit.

        Args:
            metadata_uow_factory: Opens units of work on one store.
            owner: The interface's owner.

        Returns:
            None

        Raises:
            None
        """
        device = s.device()
        port = s.interface(device.id, managed_by=owner)
        add(metadata_uow_factory, device, port)
        with metadata_uow_factory() as uow:
            port = uow.interfaces.update(replace(port, annotation=CIRCUIT), writer=HIRDIR)
            uow.commit()
        marked = replace(port, annotation=replace(CIRCUIT, interest=InterestClass.HIGH))
        with metadata_uow_factory() as uow:
            with pytest.raises(OwnershipError):  # the tier is not hirdir's
                uow.interfaces.update(marked, writer=HIRDIR)
            port = uow.interfaces.update(marked, writer=owner)
            uow.commit()
        closed: list[dict[str, object]] = [
            {"carrier": "Other"}, {"up_bps": None}, {"is_wan_circuit": False},
            {"circuit_type": "mpls"}, {"circuit_hid": None, "carrier_hid": None},
        ]  # fmt: skip
        with metadata_uow_factory() as uow:
            for change in closed:
                note = replace(port.annotation, **change)
                with pytest.raises(OwnershipError):
                    uow.interfaces.update(replace(port, annotation=note), writer=owner)

    @pytest.mark.parametrize("kind", [Region, Site, Device], ids=lambda k: k.__name__)
    def test_cfg020_every_field_that_hirdir_decides_is_closed(
        self, metadata_uow_factory: Factory, kind: type
    ) -> None:
        """CFG-020: each entry of ``DECIDED`` is refused to an admin, and allowed to hirdir.

        Args:
            metadata_uow_factory: Opens units of work on one store.
            kind: The kind of record.

        Returns:
            None

        Raises:
            None
        """
        home, other = s.region("Home"), s.region("Other")
        place, elsewhere = s.site("Place", code=None), s.site("Elsewhere", code=None)
        samples: dict[type, tuple[Any, dict[str, Any]]] = {
            Region: (s.region("Inner", parent_id=home.id, managed_by=HIRDIR, hid=uuid7()),
                     {"name": "x", "code": "x", "parent_id": other.id, "retired": True}),
            Site: (s.site("Alpha", region_id=home.id, managed_by=HIRDIR, hid=uuid7()),
                   {"name": "x", "code": "x", "region_id": other.id, "time_zone": "Etc/UTC",
                    "retired": True}),
            Device: (known(site_id=place.id),
                     {"name": "x", "poll_address": "192.0.2.9", "site_id": elsewhere.id,
                      "from_source": FromSource()}),
        }  # fmt: skip
        stored, new = samples[kind]
        new["hid"] = uuid7()
        assert set(new) == DECIDED[kind]  # a field added to the rule needs a value here
        with metadata_uow_factory() as uow:
            for region in (home, other):
                uow.regions.add(region)
            for site in (place, elsewhere):
                uow.sites.add(site)
            stores: dict[type, Any] = {
                Region: uow.regions, Site: uow.sites, Device: uow.devices}  # fmt: skip
            repository = stores[kind]
            repository.add(stored)
            for field, value in new.items():
                with pytest.raises(OwnershipError):
                    repository.update(replace(stored, **{field: value}), writer=API_MANAGED)
            assert repository.update(replace(stored, **new), writer=HIRDIR).version == 2
