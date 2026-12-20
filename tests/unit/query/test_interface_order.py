"""LIFE-007, LIFE-T03, E.42 #4, E.49 #9: one order of interfaces, in every list.

Inside a tier, sticky interfaces come first, then WAN circuits, then a person's
number, then the name in natural order, then the UUID. A list of many devices
puts the device's name before the number. Ranks never take ``ifIndex``.

Dependencies:
    vakr.query.interface_order: The one order under test.

Example:
    $ uv run pytest tests/unit/query/test_interface_order.py
"""

from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest

from tests.contract import contract_samples as samples
from vakr.domain.enums import InterestClass
from vakr.domain.ids import DeviceId
from vakr.domain.interest import FromDescription
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.inventory.edits.annotation_fields import parse_annotation
from vakr.inventory.errors import InventoryError
from vakr.policy.facts_parse import parse_facts
from vakr.query.interface_order import order_key

DEVICE = DeviceId(uuid4())


def _port(name: str, index: int, **note: Any) -> Interface:
    """Build an interface of one device with an annotation.

    Args:
        name: ``ifName``.
        index: ``ifIndex``, which must never decide the order.
        **note: Annotation fields.

    Returns:
        Interface: The interface.

    Raises:
        None
    """
    return samples.interface(DEVICE, name, if_index=index, annotation=InterfaceAnnotation(**note))


def test_life007_inside_a_tier_sticky_then_wan_then_the_number() -> None:
    """LIFE-007, E.42 #4, E.49 #9: sticky and WAN lead their tier, ordered among themselves.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    primary = InterestClass.PRIMARY
    ports = [
        _port("Gi1/0/10", 1),
        _port("Gi1/0/2", 2),
        _port("Gi1/0/9", 3, display_rank=7),
        _port("Gi1/0/5", 4, display_rank=1),
        _port("Gi0/0/0", 5, is_wan_circuit=True, display_rank=3),
        _port("Gi0/0/1", 6, is_wan_circuit=True, display_rank=2),
        _port("Tu10", 7, sticky=True, display_rank=9),
        _port("Tu11", 8, sticky=True),
        _port("Te1/1/9", 9, interest=InterestClass.HIGH, display_rank=5),
        _port("Te1/1/8", 10, interest=InterestClass.HIGH, display_rank=4),
        _port("Te1/1/1", 11, interest=primary, display_rank=0),
        _port("Te1/1/3", 12, interest=primary, sticky=True, display_rank=8),
        _port("Te1/1/4", 13, interest=primary, sticky=True, display_rank=6),
        _port("Lo0", 14, interest=InterestClass.IGNORED, display_rank=0),
    ]
    said = FromDescription(InterestClass.PRIMARY, is_wan_circuit=True)
    ports.append(replace(_port("Te1/1/2", 15), from_description=said))
    assert [p.if_name for p in sorted(ports, key=order_key)] == [
        "Te1/1/8", "Te1/1/9",  # 1: High priority, by number
        "Te1/1/4", "Te1/1/3", "Te1/1/2",  # 2: Primary; sticky by number, then WAN by keyword
        "Te1/1/1",  # 3: Primary
        "Tu10", "Tu11",  # 4: Other; sticky first, numbered before unnumbered
        "Gi0/0/1", "Gi0/0/0",  # then WAN circuits by number
        "Gi1/0/5", "Gi1/0/9",  # then the numbers
        "Gi1/0/2", "Gi1/0/10",  # then natural order, never ifIndex
        "Lo0",  # 5: Ignored
    ]  # fmt: skip


def test_e49_9_a_list_of_many_devices_puts_the_number_before_the_device() -> None:
    """E.49 #9, LIFE-007: today's rule stays (answer 5): the number, then the device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    high = InterestClass.HIGH
    rows = [
        ("sw10", _port("Gi1/0/1", 1, interest=high, display_rank=1)),
        ("sw2", _port("Gi1/0/2", 2, interest=high, display_rank=2)),
        ("sw2", _port("Gi1/0/1", 3, interest=high, display_rank=1)),
        ("sw10", _port("Gi1/0/9", 4, interest=high, sticky=True, display_rank=9)),
    ]
    ordered = sorted(rows, key=lambda r: order_key(r[1], r[0]))
    assert [(d, p.if_name) for d, p in ordered] == [
        ("sw10", "Gi1/0/9"),  # sticky leads the tier on every device
        ("sw2", "Gi1/0/1"), ("sw10", "Gi1/0/1"),  # number 1: sw2 before sw10, natural order
        ("sw2", "Gi1/0/2"),
    ]  # fmt: skip


@pytest.mark.parametrize("number", [-1, 1_000_001])
def test_e49_13_one_range_for_the_number_on_every_way_in(number: int) -> None:
    """E.49 #13: 0 to 1,000,000 in the file, the CSV and the record; a fixture keeps its range.

    The API's body and the command line take the same two constants; their
    tests refuse the same values (``test_api_interface_order.py``,
    ``test_interface_order_cli.py``).

    Args:
        number: A number outside the range.

    Returns:
        None

    Raises:
        None
    """
    assert parse_annotation({"display_rank": 1_000_000}).display_rank == 1_000_000
    with pytest.raises(InventoryError, match="display_rank"):
        parse_annotation({"display_rank": number})
    fixture = {"interfaces": [{"device": {"name": "edge1"}, "interface": {"ifname": "Gi0/0/1"},
                               "annotations": {"display_rank": -5}}]}  # fmt: skip
    assert parse_facts(fixture)  # a policy fixture is no way in: a file of today still loads
    with pytest.raises(ValueError, match="display_rank"):
        InterfaceAnnotation(display_rank=number)
