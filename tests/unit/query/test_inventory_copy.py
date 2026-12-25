"""One answer, two ways: from the copy in memory, and read anew from the store (E.61 #22, #23).

``as_before`` is the way that vakr read the inventory for each answer until the copy served
it: every record from its list, and every interface decoded to be counted. It stays here as
the reference. A service that lives through a long line of changes must give, after each
one, what the reference and a service that starts now give.

Dependencies:
    pytest; tests.unit.query.query_testkit, hardware_testkit; tests.unit.replication.

Example:
    $ uv run pytest tests/unit/query/test_inventory_copy.py
"""

import json
import random
import threading
from collections.abc import Callable, Iterator, Sequence
from dataclasses import fields, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.hardware_testkit import SHAPES, store_hardware
from tests.unit.query.query_testkit import NOW, Fleet
from tests.unit.replication.repl_testkit import FakePrimary, open_store, puller
from vakr.adapters.sqlite.metadata.reader import SqliteReader
from vakr.domain.enums import AdminState, InterestClass, InterfaceLifecycle
from vakr.domain.ids import DeviceId
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.lifecycle import LifecycleReason, LifecycleSource, LifecycleTransition
from vakr.domain.object_sets import ENTITY_SET, SYSTEM_SET
from vakr.domain.paging import MAX_PAGE_LIMIT
from vakr.domain.region_tree import RegionTree
from vakr.domain.site_order import DevicePlace
from vakr.ports.metadata import (
    DeviceFilter,
    InterfaceFilter,
    MetadataUnitOfWork,
    MetadataUnitOfWorkFactory,
)
from vakr.query import (
    DeviceListRequest,
    DeviceScope,
    DeviceSort,
    IndexCache,
    OverviewQueries,
    QueryLimits,
    QuerySettings,
    to_jsonable,
)
from vakr.query.delay_views import DelayRequest
from vakr.query.snapshot import Inventory, pages

UTC_SETTINGS = QuerySettings(timezone="UTC")
CHANGES = 60
"""Changes in one line: each kind of change comes some times, and in many orders."""


def as_before(uow: MetadataUnitOfWork, settings: QuerySettings, *, retired: bool) -> Inventory:
    """Read the inventory of a device list from the lists of the store, every record anew.

    Args:
        uow: An open unit of work.
        settings: The read bounds.
        retired: Also the retired devices.

    Returns:
        Inventory: The records and the counts.

    Raises:
        None
    """
    limits, where = settings.limits, DeviceFilter(include_retired=retired)
    devices, cut = pages(lambda p: uow.devices.list_page(p, where), limits.max_devices)
    sites, _ = pages(uow.sites.list_page, limits.max_sites)
    regions, _ = pages(uow.regions.list_page, limits.max_sites)
    tags, _ = pages(uow.tags.list_page, limits.max_devices)
    collectors, _ = pages(uow.collectors.list_page, MAX_PAGE_LIMIT)
    interfaces, too_many = pages(
        lambda p: uow.interfaces.list_page(p, InterfaceFilter()), limits.max_interfaces_counted
    )
    counts: dict[DeviceId, tuple[int, int]] = {}
    for i in interfaces:
        active, total = counts.get(i.device_id, (0, 0))
        counts[i.device_id] = (active + (i.lifecycle is InterfaceLifecycle.ACTIVE), total + 1)
    return Inventory(
        tuple(devices), cut, {s.id: s for s in sites}, RegionTree(regions),
        {t.id: t for t in tags}, tuple(collectors), counts, too_many,
        uow.interfaces.last_changes(limits.max_devices),
        {p.device_id: p for p in uow.places.list_all(limit=limits.max_sites)},
    )  # fmt: skip


def plain(record: Any, *skip: str) -> dict[str, Any]:
    """Return a record's fields to compare, with the order of what a page lists in order.

    Args:
        record: An ``Inventory`` or a ``CatalogIndex``.
        *skip: Fields to leave out.

    Returns:
        dict[str, Any]: The fields; a tree of regions as its regions.

    Raises:
        None
    """
    found = {f.name: getattr(record, f.name) for f in fields(record) if f.name not in skip}
    found["regions"] = found["regions"].regions
    for name in ("devices", "sites", "tags"):
        if isinstance(found[name], dict):
            found[name] = list(found[name].items())
    return found


def same_inventory(cache: IndexCache, factory: MetadataUnitOfWorkFactory,
                   settings: QuerySettings = UTC_SETTINGS) -> None:  # fmt: skip
    """Compare what a cache gives with what the store's lists give.

    Args:
        cache: The cache that was there before the change.
        factory: Opens units of work.
        settings: The read bounds of both.

    Returns:
        None

    Raises:
        AssertionError: If one record or one count differs.
    """
    for retired in (False, True):
        with factory() as uow:
            expected = as_before(uow, settings, retired=retired)
        assert plain(cache.inventory(include_retired=retired)) == plain(expected)
    every = InterfaceFilter(include_retired=True)
    with factory() as uow:
        listed, _ = pages(lambda p: uow.interfaces.list_page(p, every),
                          settings.limits.max_interfaces_counted)  # fmt: skip
    assert cache.get().interfaces == tuple(listed)
    fresh = IndexCache(factory, settings).get()
    assert plain(cache.get(), "order") == plain(fresh, "order")


def answers(service: OverviewQueries) -> str:
    """Return every answer that judges the devices, as JSON.

    Args:
        service: The services.

    Returns:
        str: The answers.

    Raises:
        None
    """
    site = next(iter(service.catalog.inventory().sites))
    lists = [
        service.device_list(DeviceListRequest(sort=sort, include_retired=retired))
        for sort in (DeviceSort.STATUS, DeviceSort.OURS)
        for retired in (False, True)
    ]
    return json.dumps(to_jsonable([
        *lists, service.overview(), service.boards.view(), service.browse(DeviceScope(site)),
        service.delays.view(None, DelayRequest()), service.catalog.interface_list(),
    ]))  # fmt: skip


@pytest.fixture(params=["memory", "sqlite"])
def fleet(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Fleet]:
    """Two sites in two regions, five devices, and ports in every state, in either store.

    Args:
        request: Which metadata store.
        tmp_path: Where a database lives.

    Returns:
        Iterator[Fleet]: The fleet.

    Raises:
        None
    """
    kit, store = Fleet(()), None
    if request.param == "sqlite":
        store, kit.uow = open_store(tmp_path / "meta.db")
    kit.collectors["east"] = kit.add("collectors", samples.collector("east"))
    outer = kit.add("regions", samples.region("Outer"))
    inner = kit.add("regions", samples.region("Inner", parent_id=outer.id))
    sites = [kit.add("sites", samples.site(name, code=name[:3].upper(), region_id=region.id))
             for name, region in (("Mesa", inner), ("Elm", outer))]  # fmt: skip
    kit.add("tags", samples.tag("key"))
    for n, name in enumerate(("sw10", "sw2", "bare", "gone", "old")):
        state = AdminState.RETIRED if name == "gone" else AdminState.ENABLED
        device = kit.device(name, site_id=sites[n % 2].id, own_admin_state=state)
        kit.poll(device, ago=30 + n)
        states = {"bare": (), "old": (InterfaceLifecycle.RETIRED,)}.get(name, InterfaceLifecycle)
        for port, lifecycle in enumerate(states):
            kit.interface(device, f"Gi1/0/{12 - port}", if_type=6, if_high_speed=1000,
                          lifecycle=lifecycle)  # fmt: skip
    kit.health()
    yield kit
    if store is not None:
        store.close()


def _some[T](chance: random.Random, items: Sequence[T]) -> T:
    """Choose one record.

    Args:
        chance: The source of the choice.
        items: The records.

    Returns:
        T: One of them.

    Raises:
        None
    """
    return items[chance.randrange(len(items))]


def _port(uow: MetadataUnitOfWork, chance: random.Random, at: datetime) -> None:
    """Change one port: its name, its marks, or its state, as discovery and people do.

    Args:
        uow: An open unit of work.
        chance: The source of the choice.
        at: When.

    Returns:
        None

    Raises:
        None
    """
    every = InterfaceFilter(include_retired=True)
    port = _some(chance, pages(lambda p: uow.interfaces.list_page(p, every), 500)[0])
    sites, _ = pages(uow.sites.list_page, 500)
    tags, _ = pages(uow.tags.list_page, 500)
    what = chance.randrange(4)
    if what == 0:
        uow.interfaces.update_observed(replace(port, if_name=f"Te{chance.randrange(30)}/1"))
    elif what == 1:
        marks = InterfaceAnnotation(
            interest=InterestClass.HIGH,
            is_wan_circuit=chance.random() < 0.5,
            carrier="Example ISP",
            site_override=_some(chance, sites).id,
        )
        uow.interfaces.update(replace(port, annotation=marks), writer=port.managed_by)
    elif what == 2:
        tagged = replace(port, tags=port.tags ^ {_some(chance, tags).id})
        uow.interfaces.update(tagged, writer=port.managed_by)
    else:
        new = _some(chance, [x for x in InterfaceLifecycle if x is not port.lifecycle])
        since = at if new in (InterfaceLifecycle.INACTIVE, InterfaceLifecycle.STALE) else None
        moved = LifecycleTransition(port.lifecycle, new, LifecycleReason.RECONCILED, at,
                                    LifecycleSource.DISCOVERY)  # fmt: skip
        uow.interfaces.set_lifecycle(port.id, new, expected_version=port.version, at=at,
                                     inactive_since=since, transitions=(moved,))  # fmt: skip


def _place(uow: MetadataUnitOfWork, chance: random.Random, at: datetime) -> None:
    """Change one device, site, region, tag or collector, or add one.

    Args:
        uow: An open unit of work.
        chance: The source of the choice.
        at: When.

    Returns:
        None

    Raises:
        None
    """
    n, what = chance.randrange(10**6), chance.randrange(8)
    where = DeviceFilter(include_retired=True)
    device = _some(chance, pages(lambda p: uow.devices.list_page(p, where), 500)[0])
    site = _some(chance, pages(uow.sites.list_page, 500)[0])
    region = _some(chance, pages(uow.regions.list_page, 500)[0])
    tag = _some(chance, pages(uow.tags.list_page, 500)[0])
    if what == 0:
        state = _some(chance, (AdminState.RETIRED, AdminState.ENABLED, AdminState.DISABLED))
        changed = replace(device, name=f"d{n}", site_id=site.id, own_admin_state=state,
                          updated_at=at)  # fmt: skip
        uow.devices.update(changed, writer=device.managed_by)
    elif what == 1:
        added = uow.devices.add(samples.device(f"new{n}", site_id=site.id))
        uow.interfaces.add(samples.interface(added.id, f"Gi0/{n}"))
    elif what == 2:
        moved = replace(site, name=f"Site {n}", region_id=region.id, retired=n % 3 == 0)
        uow.sites.update(moved, writer=site.managed_by)
    elif what == 3:
        uow.regions.update(replace(region, name=f"Region {n}"), writer=region.managed_by)
    elif what == 4:
        uow.tags.update(replace(tag, name=f"tag {n}"), writer=tag.managed_by)
    elif what == 5:  # neither a collector nor our order moves the stamp
        uow.collectors.add(samples.collector(f"west{n}"))
    elif what == 6 and device.site_id is not None:
        uow.places.put([DevicePlace(device.id, device.site_id, n, chance.random() < 0.5)])
    else:
        uow.devices.update(replace(device, tags=device.tags ^ {tag.id}), writer=device.managed_by)


def test_e61_22_every_answer_is_the_same_both_ways(fleet: Fleet) -> None:
    """E.61 #22, #23: after each of many changes, in any order, and with the reads of models.

    Args:
        fleet: The fleet, in memory and in SQLite.

    Returns:
        None

    Raises:
        None
    """
    chance = random.Random(61)  # noqa: S311 - the same line of changes in every run

    def service() -> OverviewQueries:
        """Start the services, with nothing in memory.

        Args:
            None

        Returns:
            OverviewQueries: The services.

        Raises:
            None
        """
        return OverviewQueries(fleet.uow, fleet.telemetry, UTC_SETTINGS, fleet.clock)

    lasting = service()
    told = [answers(lasting)]
    for n in range(CHANGES):
        at = NOW - timedelta(hours=1) + timedelta(seconds=n)
        kind = chance.randrange(5)
        if kind == 4:
            device = _some(chance, tuple(lasting.catalog.inventory().devices))
            store_hardware(fleet.uow, device, _some(chance, SHAPES), at=at)
        else:
            with fleet.uow() as uow:
                (_port if kind < 2 else _place)(uow, chance, at)
                if kind == 3:
                    gone = _some(chance, tuple(lasting.catalog.inventory().devices))
                    uow.inventory_values.drop_set(gone, _some(chance, (SYSTEM_SET, ENTITY_SET)))
                uow.commit()
        same_inventory(lasting._index, fleet.uow)
        told.append(answers(lasting))
        assert told[-1] == answers(service()), f"after change {n}"
    assert len(set(told)) > CHANGES * 0.6  # the changes do show


@pytest.mark.parametrize("devices", [2, 3, 4, 5, 50])
@pytest.mark.parametrize("ports", [1, 5, 9, 12, 50])
def test_e29_the_bounds_cut_both_ways_alike(fleet: Fleet, devices: int, ports: int) -> None:
    """E.29: with more records than a list reads, the same are left out and it is said.

    The retired ones count for the copy and not for the list, so a full copy may lack a
    device that the list has.

    Args:
        fleet: Five devices with twelve ports, some of them retired.
        devices: Most devices.
        ports: Most ports.

    Returns:
        None

    Raises:
        None
    """
    limits = QueryLimits(max_devices=devices, max_interfaces_counted=ports)
    settings = replace(UTC_SETTINGS, limits=limits)
    cache = IndexCache(fleet.uow, settings)
    same_inventory(cache, fleet.uow, settings)
    with fleet.uow() as uow:
        _port(uow, random.Random(1), NOW)  # noqa: S311
        uow.devices.add(samples.device("a-first"))
        uow.commit()
    same_inventory(cache, fleet.uow, settings)


def test_mpos003_a_resync_that_keeps_every_version_is_seen(tmp_path: Path) -> None:
    """MPOS-003, E.61 #22: two edits made apart have one version; the copy takes the primary's.

    Args:
        tmp_path: Where both databases live.

    Returns:
        None

    Raises:
        None
    """
    primary, pf = open_store(tmp_path / "east.db")
    demoted, qf = open_store(tmp_path / "west.db")
    device = samples.device("sw1")
    port = samples.interface(device.id)
    with pf() as uow:
        uow.devices.add(device)
        uow.interfaces.add(port)
        uow.commit()
    puller(FakePrimary(pf), qf, tmp_path / "pull.json").pull_once()
    for factory, alias in ((pf, "theirs"), (qf, "mine")):  # while the nodes were apart
        with factory() as uow:
            uow.interfaces.update_observed(replace(port, if_alias=alias))
            uow.devices.update(replace(device, comment=alias), writer=device.managed_by)
            uow.commit()
    cache = IndexCache(qf)
    assert [i.if_alias for i in cache.get().interfaces] == ["mine"]
    with pf() as uow, qf() as peer:
        before = peer.change_counter()
        pages_of = {t: (uow.replica.page(t, None, 1000),) for t in uow.replica.tables()}
        peer.replica.apply(pages_of, uow.replica.state().digest, replace=True)
        peer.commit()
    with qf() as uow:
        assert uow.change_counter() == before  # so the counter alone would say: no change
    same_inventory(cache, qf)
    assert [i.if_alias for i in cache.get().interfaces] == ["theirs"]
    primary.close()
    demoted.close()


def test_e61_22_only_what_changed_is_decoded_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.61 #22: one changed port of forty is one record to decode, for any number of threads.

    Args:
        tmp_path: Where the database lives.
        monkeypatch: Counts the records read by key.

    Returns:
        None

    Raises:
        None
    """
    store, factory = open_store(tmp_path / "meta.db")
    read: list[int] = []
    real: Callable[..., dict[bytes, Any]] = SqliteReader.by_keys

    def counted(self: SqliteReader, keys: Sequence[bytes]) -> dict[bytes, Any]:
        """Count the records of one read, then make it.

        Args:
            self: The reader.
            keys: The records.

        Returns:
            dict[bytes, Any]: The records.

        Raises:
            None
        """
        read.append(len(keys))
        return real(self, keys)

    monkeypatch.setattr(SqliteReader, "by_keys", counted)
    device = samples.device("sw1")
    ports = [samples.interface(device.id, f"Gi1/0/{n}", if_index=n) for n in range(1, 41)]
    with factory() as uow:
        uow.devices.add(device)
        for port in ports:
            uow.interfaces.add(port)
        uow.commit()
    cache = IndexCache(factory)
    cache.inventory()
    cache.get()
    assert read == [40]
    with factory() as uow:
        uow.interfaces.update_observed(replace(ports[7], if_alias="new"))
        uow.commit()
    ready, seen = threading.Barrier(8), []

    def ask() -> None:
        """Ask for the inventory together with the other threads.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        ready.wait()
        seen.append(cache.get().interfaces)

    threads = [threading.Thread(target=ask) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert read == [40, 1]
    assert all(s == seen[0] for s in seen)
    same_inventory(cache, factory)
    store.close()
