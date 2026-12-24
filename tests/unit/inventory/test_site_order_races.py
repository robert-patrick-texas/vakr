"""Two people who arrange one site at once: one is refused, and no order is lost (E.60 #21, DB-003).

A unit of work reads from one snapshot until its first write, so another person
can save between the read and the write. The store compares what a change rests
on under its write lock.

Dependencies:
    pytest; the SQLite metadata adapter; vakr.inventory.edits.site_order.

Example:
    $ uv run pytest tests/unit/inventory/test_site_order_races.py
"""

import threading
from collections.abc import Iterable, Iterator
from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.unit.adapters.sqlite.sqlite_testkit import factory, migrated_store
from tests.unit.query.query_testkit import Fleet
from vakr.adapters.sqlite.metadata.arrangement import SqlitePlaceRepository
from vakr.domain.ids import DeviceId, SiteId
from vakr.domain.paging import PageRequest
from vakr.domain.site_order import DevicePlace
from vakr.inventory.edits.site_order import Arranged, SiteOrderChangedError, set_site_order
from vakr.ports.metadata import MetadataUnitOfWorkFactory

ROUNDS = 20
DEVICES = 40

type Store = tuple[MetadataUnitOfWorkFactory, SiteId, list[DeviceId]]


@pytest.fixture
def dallas(tmp_path: Path) -> Iterator[Store]:
    """Open a migrated SQLite metadata store with a site of forty devices.

    Args:
        tmp_path: Directory for the database.

    Yields:
        Store: The units of work, the site and its devices.

    Returns:
        Iterator[Store]: The store, once.

    Raises:
        None
    """
    store = migrated_store(tmp_path / "metadata.db")
    uow, site = factory(store), samples.site("Dallas")
    devices = [samples.device(f"sw{n}", poll_address=f"192.0.2.{n + 1}", site_id=site.id,
                              tags=frozenset(), groups=frozenset())
               for n in range(DEVICES)]  # fmt: skip
    with uow() as w:
        w.sites.add(site)
        for device in devices:
            w.devices.add(device)
        w.commit()
    yield uow, site.id, [d.id for d in devices]
    store.close()


def stored_places(uow: MetadataUnitOfWorkFactory) -> dict[DeviceId, Arranged]:
    """Read the stored places.

    Args:
        uow: Opens units of work.

    Returns:
        dict[DeviceId, Arranged]: Each device's number and mark.

    Raises:
        None
    """
    with uow() as r:
        return {p.device_id: (p.place, p.key) for p in r.places.list_all(limit=DEVICES)}


def test_e60_21_of_two_orders_saved_at_once_one_is_refused(dallas: Store) -> None:
    """E.60 #21, DB-003: each round saves one whole order and refuses the other.

    Args:
        dallas: The store, the site and its devices.

    Returns:
        None

    Raises:
        None
    """
    uow, site, devices = dallas
    seen: dict[DeviceId, Arranged] = dict.fromkeys(devices, (None, False))
    for turn in range(ROUNDS):
        wishes: dict[str, dict[DeviceId, Arranged]] = {
            who: {d: (first + turn * 100 + n, False) for n, d in enumerate(devices)}
            for who, first in (("ann", 1), ("bob", 500_000))
        }
        start, results = threading.Barrier(len(wishes)), {}

        def save(who: str, wanted: dict[DeviceId, Arranged], was: dict[DeviceId, Arranged],
                 start: threading.Barrier, results: dict[str, bool]) -> None:  # fmt: skip
            """Save one person's order at the same moment as the other's.

            Args:
                who: The person.
                wanted: The order.
                was: What both of them read.
                start: Holds each of them until both are ready.
                results: Takes whether the order was saved.

            Returns:
                None

            Raises:
                None
            """
            start.wait(10)
            try:
                set_site_order(uow, Fleet().clock, site, wanted, was, actor=who)
                results[who] = True
            except SiteOrderChangedError:
                results[who] = False

        people = [threading.Thread(target=save, args=(who, wanted, seen, start, results))
                  for who, wanted in wishes.items()]  # fmt: skip
        for person in people:
            person.start()
        for person in people:
            person.join(30)
        assert sorted(results.values()) == [False, True], (turn, results)
        seen = stored_places(uow)
        assert seen == wishes[next(who for who, saved in results.items() if saved)]


def test_e60_21_a_save_between_the_read_and_the_write_is_not_lost(
    dallas: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.60 #21, SEC-018: the later one is refused by name, and the audit holds one change.

    Args:
        dallas: The store, the site and its devices.
        monkeypatch: Lets the other person save just before the write.

    Returns:
        None

    Raises:
        None
    """
    uow, site, (one, *_) = dallas
    none: dict[DeviceId, Arranged] = {one: (None, False)}
    real, fired = SqlitePlaceRepository.put, []

    def racing(self: SqlitePlaceRepository, places: Iterable[DevicePlace], *,
               seen: Iterable[DevicePlace] = ()) -> dict[DeviceId, DevicePlace]:  # fmt: skip
        """Let the other person save once, then go on.

        Args:
            self: The repository.
            places: The places.
            seen: What the change rests on.

        Returns:
            dict[DeviceId, DevicePlace]: What the real method returns.

        Raises:
            PlacesChangedError: From the real method.
        """
        if not fired:
            fired.append(True)
            set_site_order(uow, Fleet().clock, site, {one: (7, True)}, none, actor="bob")
        return real(self, places, seen=seen)

    monkeypatch.setattr(SqlitePlaceRepository, "put", racing)
    with pytest.raises(SiteOrderChangedError, match=r"changed the order of Dallas \(sw0\)"):
        set_site_order(uow, Fleet().clock, site, {one: (3, False)}, none, actor="ann")
    assert stored_places(uow) == {one: (7, True)}
    with uow() as r:
        events = r.audit.list_page(PageRequest()).items
    assert [e.summary for e in events if e.action == "device.order"] == [
        "sw0 at Dallas: no number -> 7, key device"
    ]
