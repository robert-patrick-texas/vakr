"""Which collector's figures of a device count, and the choice beside each position (E.83).

Dependencies:
    pytest, the query test kit.

Example:
    $ uv run pytest tests/unit/query/test_reads_from.py
"""

from dataclasses import replace
from datetime import timedelta

import pytest

from tests.contract import contract_samples as s
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.query import DeviceListRequest
from vakr.query.reads_from import own_collector, reads_from

EAST, WEST = s.collector("east"), s.collector("west")
ON, PING, OFF = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF


@pytest.mark.parametrize(
    ("east", "west", "own", "snmp", "ping"),
    [
        (ON, ON, EAST, EAST, EAST),
        (ON, ON, WEST, WEST, WEST),
        (ON, ON, None, EAST, EAST),
        (OFF, ON, EAST, WEST, WEST),
        (PING, ON, EAST, WEST, EAST),
        (ON, OFF, WEST, EAST, EAST),
        (PING, OFF, WEST, None, EAST),
        (PING, PING, WEST, None, WEST),
    ],
)
def test_mpos009_the_own_collector_then_the_first_that_reads(east, west, own, snmp, ping) -> None:
    """E.83 #4: this node's own where it reads the device, else the first one, else nobody.

    Args:
        east: The mode of the collector East.
        west: The mode of the collector West.
        own: The collector of this node.
        snmp: Whose SNMP figures count.
        ping: Whose ping counts.

    Returns:
        None

    Raises:
        None
    """
    picked = chosen(chosen((), EAST.id, east, NOW), WEST.id, west, NOW)
    device = s.device(collector_choices=picked)
    mine = own and own.id
    assert reads_from(device, (EAST, WEST), mine) == (snmp and snmp.id)
    assert reads_from(device, (EAST, WEST), mine, ping=True) == (ping and ping.id)
    for asked in (EAST.id, WEST.id):  # a person may look at what was read before the choice
        assert reads_from(device, (EAST, WEST), mine, asked) == asked


def test_mpos009_a_collector_that_is_not_to_poll_gives_no_figures() -> None:
    """E.83 #4: the record of a node that is gone is On for every device, and is passed over.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    gone = replace(EAST, enabled=False)
    assert reads_from(s.device(), (gone, WEST), None) == WEST.id
    assert reads_from(s.device(), (gone,), None, ping=True) is None


def test_mpos009_the_own_collector_is_found_by_its_name_or_not_at_all() -> None:
    """E.83 #4: an unknown name gives nobody, never the first collector.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert own_collector((EAST, WEST), "west") == WEST.id
    assert own_collector((EAST, WEST), "") is None


def test_mpos009_each_position_says_its_mode_and_since_when() -> None:
    """MPOS-009, MPOS-007: the list row has the choice beside each collector's verdict.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    west, since = fleet.collectors["west"], NOW - timedelta(hours=2)
    fleet.device("both")
    fleet.device("one", collector_choices=chosen((), west.id, OFF, since))
    rows = {r.name: r for r in fleet.queries().device_list(DeviceListRequest()).rows}
    assert [(p.position, p.mode, p.since) for p in rows["both"].positions] == [
        ("east", ON, None), ("west", ON, None)]  # fmt: skip
    assert [(p.position, p.mode, p.since) for p in rows["one"].positions] == [
        ("east", ON, None), ("west", OFF, since)]  # fmt: skip
