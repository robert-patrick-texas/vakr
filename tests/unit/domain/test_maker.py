"""The maker of a device, by one rule, and its software version (E.76, META-001, DISC-008).

The enterprise number of ``sysObjectID`` names the maker, and the chassis'
``entPhysicalVendorType`` confirms it. Two numbers that disagree give no name.
The version comes from ``sysDescr``, else from the chassis.

Dependencies:
    pytest; tests.unit.domain.test_observed_hardware for the simulator's stored sets.

Example:
    $ uv run pytest tests/unit/domain/test_maker.py
"""

from dataclasses import replace
from uuid import UUID

import pytest

from tests.simulators.snmp.hardware_dataset import SOFTWARE
from tests.unit.domain.test_observed_hardware import AT, DEV, sets
from vakr.domain.maker import BUILT_IN, Maker, MakerSource, maker
from vakr.domain.model_catalog import CatalogEntry, CatalogVendor, ModelCatalog, ModelIndex
from vakr.domain.object_sets import ENTITY_SET, SYSTEM_SET
from vakr.domain.observed_identity import DeviceHardware, device_hardware, software_version
from vakr.domain.set_values import MissingReason, ReadOutcome, SetRead, SetValue, StoredSet

CISCO_ID, CISCO_CODE = "1.3.6.1.4.1.9.1.2494", "1.3.6.1.4.1.9.12.3.1.9.127.11"
OTHER_ID, OTHER_CODE = "1.3.6.1.4.1.32473.1.7", "1.3.6.1.4.1.32473.9.1"
"""32473 is the enterprise number that IANA keeps for documentation (RFC 5612)."""
LISTED = CatalogVendor(UUID(int=1), "Cisco by hirdir", ("Cisco Systems Inc",), 9)
NAMED = CatalogVendor(UUID(int=2), "Example Networks", (), None)
CATALOG = ModelCatalog((LISTED, NAMED), (CatalogEntry(UUID(int=11), NAMED.hid, "EX-1"),))
INDEX = ModelIndex(CATALOG)


def device(object_id: str | None = None, code: str | None = None, **chassis: str) -> DeviceHardware:
    """Derive a device with one chassis.

    Args:
        object_id: Its ``sysObjectID``.
        code: Its chassis' ``entPhysicalVendorType``.
        **chassis: Other objects of the chassis; ``sys_descr`` goes to the system group.

    Returns:
        DeviceHardware: What its stored sets show.

    Raises:
        None
    """
    system = {"sys_object_id": object_id, "sys_descr": chassis.pop("sys_descr", None)}
    entity = {"class": "3", "vendor_type": code, **chassis}
    found = {}
    for name, row, values in ((SYSTEM_SET, "0", system), (ENTITY_SET, "1", entity)):
        kept = tuple(SetValue(DEV, name, key, row, value, AT)
                     for key, value in values.items() if value is not None)  # fmt: skip
        found[name] = StoredSet(SetRead(DEV, name, AT, ReadOutcome.COMPLETE), kept)
    return device_hardware(found)


@pytest.mark.parametrize(("object_id", "code", "words", "index", "expected"), [
    (CISCO_ID, CISCO_CODE, "", None, Maker("Cisco", MakerSource.BUILT_IN, True, None)),
    (CISCO_ID, CISCO_CODE, "Cisco Systems Inc", ModelIndex(ModelCatalog()),
     Maker("Cisco", MakerSource.BUILT_IN, True, None)),
    (CISCO_ID, CISCO_CODE, "Cisco Systems, Inc.", INDEX,
     Maker("Cisco by hirdir", MakerSource.CATALOG, True, None)),
    (CISCO_ID, None, "", INDEX, Maker("Cisco by hirdir", MakerSource.CATALOG, False, None)),
    (CISCO_ID, "0.0", "", None, Maker("Cisco", MakerSource.BUILT_IN, False, None)),
    (None, CISCO_CODE, "", None, Maker("Cisco", MakerSource.BUILT_IN, False, None)),
    (OTHER_ID, OTHER_CODE, "Example Inc", INDEX,
     Maker("Example Inc", MakerSource.DEVICE, True, None)),
    (None, None, "Example Inc", INDEX, Maker("Example Inc", MakerSource.DEVICE, False, None)),
    (OTHER_ID, None, "", INDEX, Maker(None, None, False, MissingReason.BLANK)),
])  # fmt: skip
def test_e76_the_enterprise_number_names_the_maker_and_the_chassis_confirms_it(
    object_id: str | None, code: str | None, words: str, index: ModelIndex | None, expected: Maker
) -> None:
    """E.76, META-001: the catalog, then the built-in name, then the device's own words.

    Args:
        object_id: ``sysObjectID``.
        code: The chassis' ``entPhysicalVendorType``; ``0.0`` is "not known".
        words: ``entPhysicalMfgName``.
        index: The catalog.
        expected: The maker.

    Returns:
        None

    Raises:
        None
    """
    assert maker(device(object_id, code, mfg_name=words), index) == expected


def test_e76_two_numbers_that_disagree_give_no_name() -> None:
    """E.76: vakr never guesses: neither a listed name nor the device's own words stand in.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    seen = device(CISCO_ID, OTHER_CODE, mfg_name="Cisco Systems Inc", model_name="EX-1")
    assert maker(seen, INDEX) == Maker(None, None, False, MissingReason.CONFLICT)
    assert (seen.identity.enterprise_number, seen.identity.chassis_number) == (9, 32473)


def test_e76_the_models_vendor_stands_in_last_and_never_against_the_number() -> None:
    """E.76, E.47 #4: a model known by its PID brings its vendor, unless that has another number.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    by_model = Maker("Example Networks", MakerSource.MODEL, False, None)
    assert maker(device(model_name="EX-1"), INDEX) == by_model
    assert maker(device(OTHER_ID, model_name="EX-1"), INDEX) == by_model
    numbered = replace(NAMED, enterprise_number=4)
    other = ModelIndex(ModelCatalog((LISTED, numbered), CATALOG.entries))
    assert maker(device(model_name="EX-1", mfg_name=""), other).name == "Example Networks"
    assert maker(device(OTHER_ID, model_name="EX-1", mfg_name=""), other).name is None


def test_e76_a_stacks_active_member_confirms_its_maker() -> None:
    """E.76, E.46 #12: the chassis of the active member counts, and no other member's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = sets("stack3")
    entity = found[ENTITY_SET]

    def coded(row: str) -> DeviceHardware:
        """Give one chassis of the stack another maker's code.

        Args:
            row: The chassis' index.

        Returns:
            DeviceHardware: What the stack then shows.

        Raises:
            None
        """
        values = tuple(replace(v, value=OTHER_CODE)
                       if (v.object_name, v.row_index) == ("vendor_type", row) else v
                       for v in entity.values)  # fmt: skip
        return device_hardware(found | {ENTITY_SET: StoredSet(entity.read, values)})

    assert maker(coded("2000"), None) == Maker("Cisco", MakerSource.BUILT_IN, True, None)
    assert maker(coded("1000"), None).reason is MissingReason.CONFLICT  # switch 1 is the master


def test_e76_the_built_in_list_names_cisco_alone() -> None:
    """E.76: vakr is for Cisco IOS XE now; hirdir's catalog names the other makers.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert dict(BUILT_IN) == {9: "Cisco"}


@pytest.mark.parametrize(("descr", "version"), [
    ("Cisco IOS Software [IOSXE], Catalyst L3 Switch Software (CAT9K_IOSXE), Version 26.02.2, "
     "RELEASE SOFTWARE (fc3)\r\nTechnical Support: http://www.cisco.com/techsupport", "26.02.2"),
    ("Cisco IOS Software [Dublin], ISR Software (X86_64_LINUX_IOSD-UNIVERSALK9-M), "
     "Version 17.12.8, RELEASE SOFTWARE (fc1)", "17.12.8"),
    ("Cisco NX-OS(tm) n7700, Software (n7700-s2-dk9), Version 8.4(12), RELEASE SOFTWARE "
     "Copyright (c) 2002-2025 by Cisco Systems, Inc.", "8.4(12)"),
    ("Example OS Version 4.1 build 7", "4.1"),
    ("Example switch, Version not known, revision 7", None),
    ("ConVersion 9", None),
    ("", None),
    (None, None),
])  # fmt: skip
def test_e76_the_version_is_the_word_after_version(descr: str | None, version: str | None) -> None:
    """E.76, DISC-008: up to a comma or a blank, and never a word without a digit.

    Args:
        descr: ``sysDescr``.
        version: The version expected.

    Returns:
        None

    Raises:
        None
    """
    assert software_version(descr) == version


def test_e76_the_chassis_gives_the_version_where_sysdescr_has_none() -> None:
    """E.76, DISC-008: ``sysDescr`` first, then the chassis, then the reason: never a guess.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    said = "Cisco IOS Software [IOSXE], Version 26.02.2, RELEASE SOFTWARE (fc3)"
    both = device(sys_descr=said, software_rev="IOSXE 26.02.02").identity
    assert (both.software, "software" in both.reasons) == ("26.02.2", False)
    assert device(sys_descr="A switch", software_rev="IOSXE 1").identity.software == "IOSXE 1"
    none = device(sys_descr="A switch", software_rev="").identity
    assert (none.software, none.reasons["software"]) == (None, MissingReason.BLANK)
    assert device_hardware({}).identity.reasons["software"] is MissingReason.NOT_READ
    stack = sets("stack3")
    values = tuple(replace(v, value=f"{SOFTWARE}-{v.row_index}") if v.object_name == "software_rev"
                   else v for v in stack[ENTITY_SET].values)  # fmt: skip
    stack[ENTITY_SET] = StoredSet(stack[ENTITY_SET].read, values)
    assert device_hardware(stack).identity.software == f"{SOFTWARE}-1000"  # the active member's
