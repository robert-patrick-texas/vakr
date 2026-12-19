"""Hardware facts for matching object sets and policy rules (ADR-038 decision 4, POLICY-003).

Dependencies:
    pytest; vakr.policy; vakr.domain.

Example:
    $ uv run pytest tests/unit/policy/test_facts_hardware.py
"""

from datetime import UTC, datetime
from uuid import UUID, uuid7

import pytest

from vakr.domain.enums import DeviceForm
from vakr.domain.hardware import DeclaredHardware
from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import ENTITY_SET, SYSTEM_SET
from vakr.domain.set_values import ReadOutcome, SetRead, SetValue, StoredSet
from vakr.domain.source import FromSource
from vakr.policy.errors import PolicyError
from vakr.policy.facts import DEVICE_FIELDS, InterfaceFacts, MatchField, field_values
from vakr.policy.facts_hardware import hardware_facts
from vakr.policy.facts_parse import parse_facts
from vakr.policy.facts_parts import HardwareFacts

AT = datetime(2026, 12, 1, tzinfo=UTC)
DEV = DeviceId(UUID(int=3))


def _sets() -> dict[str, StoredSet]:
    """Build a switch's system group and one stack row.

    Args:
        None

    Returns:
        dict[str, StoredSet]: By set name.

    Raises:
        None
    """
    system = (SetValue(DEV, SYSTEM_SET, "sys_object_id", "0", "1.3.6.1.4.1.9.1.2494", AT),)
    entity = (SetValue(DEV, ENTITY_SET, "class", "1", "11", AT),
              SetValue(DEV, ENTITY_SET, "class", "1000", "3", AT),
              SetValue(DEV, ENTITY_SET, "class", "2000", "3", AT))  # fmt: skip
    done = ReadOutcome.COMPLETE
    return {SYSTEM_SET: StoredSet(SetRead(DEV, SYSTEM_SET, AT, done), system),
            ENTITY_SET: StoredSet(SetRead(DEV, ENTITY_SET, AT, done), entity)}  # fmt: skip


def test_adr038_facts_come_from_hirdir_and_from_the_device() -> None:
    """ADR-038 decision 4: declared fields, the enterprise number and the observed form.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    entry = uuid7()
    declared = DeclaredHardware("Cisco", "C9300-48P", catalog_entry_hid=entry, kind="hardware",
                                type="switch", function="access")  # fmt: skip
    facts = hardware_facts(FromSource(form=DeviceForm.SINGLE, hardware=declared), _sets())
    assert facts == HardwareFacts("Cisco", 9, "C9300-48P", str(entry), "hardware", "switch",
                                  "access", DeviceForm.SINGLE, DeviceForm.STACK,
                                  "1.3.6.1.4.1.9.1.2494")  # fmt: skip


def test_adr038_without_hirdir_only_what_the_device_says_is_known() -> None:
    """ADR-038, invariant 1: a declared field stays unknown; it is never a guess.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    facts = hardware_facts(FromSource(), {})
    assert facts == HardwareFacts()
    iface = InterfaceFacts("sw1", hardware=facts)
    assert field_values(iface, MatchField.PID) == ()
    assert field_values(iface, MatchField.OBSERVED_FORM) == ()


def test_policy003_each_hardware_field_reads_its_fact_and_is_a_device_field() -> None:
    """POLICY-003, ADR-038: the ten new fields read ``HardwareFacts`` and match a device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    hw = HardwareFacts("Cisco", 9, "C9300-48P", "h", "hardware", "switch", "access",
                       DeviceForm.STACK, DeviceForm.STACK, "1.3.6.1.4.1.9.1.2494")  # fmt: skip
    iface = InterfaceFacts("sw1", hardware=hw)
    assert field_values(iface, MatchField.ENTERPRISE_NUMBER) == ("9",)
    assert field_values(iface, MatchField.FORM) == ("stack",)
    assert field_values(iface, MatchField.TYPE) == ("switch",)
    assert MatchField.IFNAME not in DEVICE_FIELDS
    assert {MatchField.VENDOR, MatchField.SYS_OBJECT_ID, MatchField.SITE} <= DEVICE_FIELDS


def test_policy006_a_facts_file_takes_the_hardware_keys() -> None:
    """POLICY-006: ``vakr policy explain``'s facts file reads the keys in its device table.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    doc = {"interfaces": [{"device": {"name": "sw1", "vendor": "Cisco", "enterprise_number": 9,
                                      "observed_form": "stack", "type": "switch"},
                           "interface": {"ifname": "Gi1/0/1"}}]}  # fmt: skip
    hw = parse_facts(doc)[0].hardware
    assert (hw.vendor, hw.enterprise_number, hw.observed_form, hw.type) == (
        "Cisco", 9, DeviceForm.STACK, "switch")  # fmt: skip
    bad = {"interfaces": [{"device": {"name": "sw1", "form": "stak"}}]}
    with pytest.raises(PolicyError):
        parse_facts(bad)
