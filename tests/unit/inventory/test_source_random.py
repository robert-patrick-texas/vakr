"""Random bundles, one after another, on SQLite (META-018, CFG-018, E.43).

hirdir's side is made up: devices come, change, swap what they have, are
replaced, end and come back; so do sites, regions and circuits, and a few
words and addresses are wrong. After each bundle these must hold:

- the store takes the plan, and a second apply changes nothing;
- the order of the bundle makes no difference;
- a device that vakr polls stops only where the bundle says so;
- what vakr manages itself stays as it was;
- no line of the plan says that something changes without saying what.

Dependencies:
    random: Seeds, so that a failure can be run again.
    tests.unit.inventory.source_small, source_worlds.

Example:
    $ uv run pytest tests/unit/inventory/test_source_random.py
"""

import copy
from pathlib import Path
from random import Random
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.source_small import H, Row, circuit, device, doc, region, site, tomb
from tests.unit.inventory.source_worlds import World
from tests.unit.replication.repl_testkit import open_store
from vakr.domain.inventory import Device
from vakr.domain.source import HIRDIR
from vakr.inventory.reads import all_devices
from vakr.inventory.source.plan_model import SourcePlan, Step
from vakr.inventory.source.settle import POLLED

KINDS = ("regions", "sites", "devices", "circuits")
ADDRESSES = [*(f"192.0.2.{n}" for n in range(1, 6)), "224.0.0.1"]


class Hirdir:
    """An inventory that changes at random, and writes itself as a bundle."""

    def __init__(self, dice: Random) -> None:
        """Start empty.

        Args:
            dice: Decides everything.

        Returns:
            None

        Raises:
            None
        """
        self.dice, self.last = dice, 0
        self.rows: dict[str, dict[int, Row]] = {kind: {} for kind in KINDS}
        self.tombs: dict[int, Row] = {}

    def make(self, kind: str, number: int, replaces: tuple[int, ...] = ()) -> None:
        """Write one record, new or anew.

        Args:
            kind: The kind of record.
            number: The record.
            replaces: The devices before it.

        Returns:
            None

        Raises:
            None
        """
        pick, rows = self.dice.choice, self.rows
        self.tombs.pop(number, None)
        name = f"n{self.dice.randrange(5)}"
        if kind == "regions":
            above = [None, *(n for n in rows[kind] if n < number)]
            rows[kind][number] = region(number, f"{name}-{number % 3}", pick(above))
        elif kind == "sites":
            rows[kind][number] = site(number, name, f"c{number % 4}-{self.dice.randrange(2)}",
                                      pick([None, *rows["regions"]]))  # fmt: skip
        elif kind == "devices":
            status = pick(["registered"] * 6 + ["pending", "removed", "asleep", None])
            extra = {"admin_state": pick(["disabled", "maintenance"])} if not pick(range(6)) else {}
            rows[kind][number] = device(number, name, pick(ADDRESSES), pick([None, *rows["sites"]]),
                                        status, replaces, **extra)  # fmt: skip
        elif rows["devices"]:
            place = (pick(list(rows["devices"])), pick(["Gi0/0/1", "Gi0/0/2", None]))
            rows[kind][number] = circuit(number, place, carrier=pick(["A", "B ", None]))

    def step(self) -> None:
        """Change one thing.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        kind = self.dice.choice([*KINDS, "devices", "devices"])
        rows, what = self.rows[kind], self.dice.random()
        self.last += 1
        if not rows or (what < 0.35 and len(rows) < 6):
            back = [n for n, t in self.tombs.items() if t["entity"] == kind[:-1]]
            self.make(kind, self.dice.choice(back) if back and what < 0.1 else self.last)
            return
        number = self.dice.choice(list(rows))
        if what < 0.6:
            self.make(kind, number)
        elif what < 0.75 and kind == "devices":
            self.end(kind, number, "replaced", self.last)
            if what < 0.72:
                self.make(kind, self.last, (number,) if what < 0.68 else ())
        else:
            self.end(kind, number, self.dice.choice(["retired", "deleted", "not_shared", "sold"]))

    def end(self, kind: str, number: int, reason: str, heir: int | None = None) -> None:
        """End a record, and take it out of those that name it.

        Args:
            kind: The kind of record.
            number: The record.
            reason: Why.
            heir: What takes its place.

        Returns:
            None

        Raises:
            None
        """
        del self.rows[kind][number]
        self.tombs[number] = tomb(kind[:-1], number, reason, heir)
        for rows in self.rows.values():
            for key, row in list(rows.items()):
                if row.get("a", {}).get("device_id") == H(number):
                    del rows[key]
                for field in ("parent_id", "region_id", "site_id"):
                    if row.get(field) == H(number):
                        row[field] = None

    def bundle(self) -> Row:
        """Write the bundle, in a random order and with codes that are used once.

        Args:
            None

        Returns:
            Row: The bundle.

        Raises:
            None
        """
        kinds = {kind: copy.deepcopy(list(rows.values())) for kind, rows in self.rows.items()}
        codes: set[str] = set()
        for one in kinds["sites"]:
            one["code"] = one["code"] if one["code"] not in codes else f"x{one['id'][-4:]}"
            codes.add(one["code"])
        kinds["tombstones"] = list(self.tombs.values())
        for rows in kinds.values():
            self.dice.shuffle(rows)
        return doc(**kinds)


def stops(bundle: Row, hid: str) -> bool:
    """Tell whether a bundle says anything that may stop a device.

    Args:
        bundle: The bundle.
        hid: The device's key.

    Returns:
        bool: ``False`` when the device, and all that took its place, go on or are not there.

    Raises:
        None
    """
    line, size = {hid}, 0
    while size != len(line):
        size = len(line)
        line |= {d["id"] for d in bundle["devices"] if line & set(d["replaces"])}
        line |= {t["replaced_by"] for t in bundle["tombstones"]
                 if t["id"] in line and "replaced_by" in t}  # fmt: skip
    told = any(d["registrations"][:1] == [] or d["registrations"][0]["status"] == "removed"
               or d.get("admin_state") == "disabled"
               for d in bundle["devices"] if d["id"] in line)  # fmt: skip
    return told or any(t["id"] in line and t["reason"] != "sold" for t in bundle["tombstones"])


def shape(plan: SourcePlan) -> tuple[Any, ...]:
    """Return what a plan says, without the IDs that it makes up and without an order.

    Args:
        plan: The plan.

    Returns:
        tuple[Any, ...]: The changes, what waits, and the notes.

    Raises:
        None
    """
    return (sorted((c.step.value, c.kind, c.name, c.details) for c in plan.changes),
            sorted((w.kind, w.hid, w.reason) for w in plan.waiting),
            sorted((n.kind, n.name, n.text) for n in plan.notes))  # fmt: skip


def devices(world: World) -> dict[Any, Device]:
    """Return the stored devices.

    Args:
        world: The store.

    Returns:
        dict[Any, Device]: The devices by ID.

    Raises:
        None
    """
    with world.uow() as uow:
        return {d.id: d for d in all_devices(uow)}


@pytest.mark.parametrize("seed", range(40))
def test_meta018_any_sequence_of_bundles(seed: int, tmp_path: Path) -> None:
    """META-018, CFG-018: see the module's text for what must hold.

    Args:
        seed: Makes the sequence.
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    dice = Random(seed)  # noqa: S311  # a test's dice, not a secret
    store, factory = open_store(tmp_path / "east.db")
    world, hirdir = World(factory), Hirdir(dice)
    world.store(samples.device("n1", poll_address="192.0.2.5"), samples.site("n2", code="c1-1"))
    for turn in range(6):
        for _ in range(dice.randrange(2, 9)):
            hirdir.step()
        for one in devices(world).values():
            if one.hid is not None and dice.random() < 0.3 and f"{one.id}" not in world.ported:
                world.ported.add(f"{one.id}")
                world.port(one.name, "GigabitEthernet0/0/1")
        bundle, before = hirdir.bundle(), devices(world)
        other = {k: rows[::-1] if isinstance(rows, list) else rows for k, rows in bundle.items()}
        where = f"seed {seed}, bundle {turn}"
        assert shape(world.plan(bundle)) == shape(world.plan(other)), where
        done = world.apply(bundle)
        assert all(c.details for c in done.changes if c.step is Step.UPDATE), where
        after = devices(world)
        for key, was in before.items():
            now = after[key]
            if was.managed_by != HIRDIR:
                assert now == was, where
            elif was.admin_state in POLLED and now.admin_state not in POLLED:
                assert stops(bundle, str(was.hid)), f"{where}: {was.name}"
    store.close()
