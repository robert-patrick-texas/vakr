"""The files and the JSON form of a walk (MPOS-010, Appendix E.84).

Dependencies:
    tests.unit.replication.walk_testkit: Two nodes and one device.

Example:
    $ uv run pytest tests/unit/replication/test_walks.py
"""

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.unit.replication.walk_testkit import DOWN, NOW, UP, TwoNodes
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, new_id
from vakr.domain.set_values import SetValue
from vakr.ports.snmp import SnmpError, SnmpErrorKind
from vakr.replication.client import MAX_ANSWER_BYTES
from vakr.replication.walk_store import FOLDER, WalkStore
from vakr.replication.walks import (
    Walk,
    listed_walks,
    walk_from_json,
    walk_to_json,
)


def _kept(nodes: TwoNodes) -> Walk:
    """Walk the device and return the walk that West keeps.

    Args:
        nodes: The two nodes.

    Returns:
        Walk: The walk, read back from its file.

    Raises:
        None
    """
    nodes.walk(Gi1=UP, Gi2=DOWN)
    return walk_from_json(nodes.store.read(nodes.device.id))


def test_mpos010_a_walk_comes_back_as_it_was(tmp_path: Path) -> None:
    """MPOS-010: every field of the discovery, its errors, flags and hardware survive the JSON.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    found = nodes.walk(Gi1=UP, Gi2=DOWN)
    walk = walk_from_json(nodes.store.read(nodes.device.id))
    assert (walk.found, walk.device_id, walk.collector_id) == (
        found, nodes.device.id, nodes.west.id)  # fmt: skip
    assert walk.system.polled_as == nodes.device.polled_as
    table = replace(walk.found.subtables[0], failed_columns=("ifAlias",),
                    error=SnmpError(SnmpErrorKind.TIMEOUT, "no answer"))  # fmt: skip
    odd = replace(walk, found=replace(walk.found, subtables=(table,)), drop=("cisco-stackwise",))
    assert walk_from_json(json.loads(json.dumps(walk_to_json(odd)))) == odd


def test_mpos010_the_store_keeps_the_newest_walk_of_each_device(tmp_path: Path) -> None:
    """MPOS-010: one file for each device, listed without a read; others go with their choice.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes, store = TwoNodes(tmp_path), WalkStore(tmp_path)
    assert (store.newest(), store.retain([]), store.read(nodes.device.id)) == (
        {},
        frozenset(),
        None,
    )
    nodes.walk(Gi1=UP)
    nodes.clock.advance(timedelta(hours=1, microseconds=7))
    nodes.walk(Gi1=UP)
    (tmp_path / FOLDER / "left.json.part").write_text("{")  # a write that was cut off
    later = NOW + timedelta(hours=1, microseconds=7)
    assert store.newest() == {nodes.device.id: later}
    assert len(list((tmp_path / FOLDER).glob("*.json"))) == 1
    assert listed_walks({"walks": [[str(nodes.device.id), later.isoformat()]]}) == store.newest()
    assert store.retain([nodes.device.id]) == {nodes.device.id}
    assert store.retain([]) == frozenset()
    assert store.newest() == {}


@pytest.mark.parametrize("state", [{"walks": "x"}, {"walks": [["a", "b"]]}, {"walks": [[1]]},
                                   {"walks": [[str(new_id(DeviceId)), "noon"]]}])  # fmt: skip
def test_mpos010_a_malformed_list_is_refused(state: dict[str, Any]) -> None:
    """MPOS-006: a list of another shape is an error of the partner; an older one has no list.

    Args:
        state: The partner's state.

    Returns:
        None

    Raises:
        None
    """
    assert listed_walks({"collectors": []}) == {}
    with pytest.raises(ValidationError, match="malformed"):
        listed_walks(state)


def test_mpos010_a_malformed_walk_is_refused(tmp_path: Path) -> None:
    """MPOS-004, MPOS-010: shape, checksum, and the values of one device alone.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    walk = _kept(nodes)
    for doc in (None, [], {}, {"walk": 1}, {"walk": {}, "checksum": "sha256:0"}):
        with pytest.raises(ValidationError):
            walk_from_json(doc)
    strange = replace(walk.reads[0].values[0], device_id=new_id(DeviceId))
    with pytest.raises(ValidationError, match="one device"):
        replace(walk, reads=(replace(walk.reads[0], values=(strange,)),))
    with pytest.raises(ValidationError, match="system"):
        replace(walk, reads=())


def test_mpos010_the_walk_of_a_stack_of_nine_fits_one_answer(tmp_path: Path) -> None:
    """E.13, E.84: 9 members of 60 ports with long texts stay far below the partner's 8 MiB.

    Each member has 120 parts with 9 values, far more than the sets read of a real one.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    walk = _kept(nodes)
    ports = tuple(replace(walk.found.interfaces[0], if_index=n, if_alias="x" * 255,
                          if_descr=f"TenGigabitEthernet{n}", addresses=("198.51.100.1/24",) * 4)
                  for n in range(1, 9 * 60 + 1))  # fmt: skip
    entity = next(r for r in walk.reads if r.read.set_name == "entity-physical")
    values = tuple(
        SetValue(walk.device_id, "entity-physical", f"object_{column}", str(row), "y" * 60, NOW)
        for row in range(9 * 120)
        for column in range(9)
    )
    others = tuple(r for r in walk.reads if r is not entity)
    large = replace(walk, found=replace(walk.found, interfaces=ports),
                    reads=(*others, replace(entity, values=values)))  # fmt: skip
    size = len(json.dumps(walk_to_json(large), separators=(",", ":")))
    assert 1_000_000 < size < MAX_ANSWER_BYTES // 2
    assert walk_from_json(json.loads(json.dumps(walk_to_json(large)))) == large
