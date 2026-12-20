"""Names typed in ``inventory.toml``, an import or an edit are kept in NFC (META-006, E.49).

A name that a person types is read in NFC form, before its length is checked, and a space
other than U+0020 is refused by its path (E.49 #29 to #32). A reference is read in NFC too,
so a file in one form stays whole. A name that an edit keeps stays exactly as stored, so a
record saved before the rule can still be changed.

Dependencies:
    pytest; vakr.inventory.parse, edits.fields.

Example:
    $ uv run pytest tests/unit/inventory/test_inventory_typed_names.py
"""

import unicodedata
from datetime import UTC, datetime

import pytest

from vakr.domain.ids import DeviceId, SiteId, new_id
from vakr.domain.inventory import API_MANAGED, Device, Site
from vakr.inventory.edits.fields import over, parse_one
from vakr.inventory.errors import InventoryError
from vakr.inventory.guardrails import DEFAULT_DENIED, TargetPolicy
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.parse import parse_document
from vakr.inventory.parse_fields import MAX_NAME
from vakr.inventory.plan import make_plan
from vakr.inventory.render import plan_lines
from vakr.inventory.snapshot import Snapshot, StoredDevice
from vakr.inventory.validate import Checks, validate

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def _nfd(text: str) -> str:
    """Return a text in NFD form, as some editors and file names give it.

    Args:
        text: The text in NFC form.

    Returns:
        str: The same text, decomposed.

    Raises:
        None
    """
    return unicodedata.normalize("NFD", text)


def test_e49_31_a_file_in_nfd_is_read_in_nfc() -> None:
    """E.49 #30, #31, META-006: names and references come out in NFC, so they still match.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    doc = {
        "regions": [{"name": _nfd("Österreich")}],
        "sites": [{"name": _nfd("Zürich"), "region": _nfd("Österreich")}],
        "devices": [{"name": _nfd("edge-zürich"), "address": "192.0.2.1", "site": _nfd("Zürich")}],
    }
    found = parse_document(doc, "inventory.toml")
    assert (found.regions[0].name, found.sites[0].name, found.sites[0].region) == (
        "Österreich", "Zürich", "Österreich")  # fmt: skip
    assert (found.devices[0].name, found.devices[0].site) == ("edge-zürich", "Zürich")


def test_e49_30_nfc_comes_before_the_length_check() -> None:
    """E.49 #30, E.26: the bound counts the name as stored, not as typed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    name = "ü" * MAX_NAME
    assert len(_nfd(name)) == 2 * MAX_NAME
    assert parse_one("sites", {"name": _nfd(name)}, "edit").sites[0].name == name


def test_e49_29_a_look_alike_space_is_refused_by_its_path() -> None:
    """E.49 #29, CONF-009: a no-break space in a name is refused, naming the field and the code.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    spaced = f"dal{chr(0xA0)}1"
    doc = {"sites": [{"name": spaced}],
           "devices": [{"name": "edge1", "address": "192.0.2.1", "site": spaced}]}  # fmt: skip
    with pytest.raises(InventoryError) as caught:
        parse_document(doc, "inventory.toml")
    why = "must not contain U+00A0 (no-break space): use a plain space"
    assert [(i.path, i.reason) for i in caught.value.issues] == [("sites[0].name", why)]


def test_e49_32_an_edit_keeps_a_stored_name_as_it_is() -> None:
    """E.49 #32, E.41 #19: a stored name in NFD or with a look-alike space blocks no edit.

    The edit changes the comment alone; the name and the site stay exactly as stored. A new
    name with the same space is still refused.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    stored = {"name": f"edge{chr(0x202F)}{_nfd('ü')}", "address": "192.0.2.1",
              "site": _nfd("Zürich")}  # fmt: skip
    kept = parse_one("devices", over(stored, {"comment": "moved"}), "edit").devices[0]
    assert (kept.name, kept.site, kept.comment) == (stored["name"], stored["site"], "moved")
    with pytest.raises(InventoryError) as caught:
        parse_one("devices", over(stored, {"name": f"edge{chr(0x202F)}2"}), "edit")
    assert [i.path for i in caught.value.issues] == ["name"]


def test_e49_31_a_record_stored_in_nfd_matches_the_file_that_names_it() -> None:
    """E.49 #31, #32, META-006: names compare in NFC on both sides; the record is renamed once.

    A device or a site stored in NFD before E.49 (or from hirdir) is the one the file
    means: the plan updates it, and never makes a second record that looks the same.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device, site = _nfd("edge-zürich"), _nfd("Zürich")
    stored = Device(new_id(DeviceId), device, "192.0.2.1", FILE_OWNER, T0, T0)
    snapshot = Snapshot(devices=(StoredDevice(stored, None, (), ()),),
                        sites=(Site(new_id(SiteId), site, None, FILE_OWNER),))  # fmt: skip
    inv = parse_document({"devices": [{"name": device, "address": "192.0.2.1"}],
                          "sites": [{"name": site}]}, "inventory.toml")  # fmt: skip
    lines = plan_lines(make_plan(inv, snapshot))
    assert "create" not in lines[0]
    assert "disable" not in lines[0]
    assert any(line.startswith("  update device edge-zürich: name:") for line in lines)
    assert any(line.startswith("  update site Zürich: name:") for line in lines)
    assert snapshot.device_named("edge-zürich") is snapshot.device_named(device)


def test_e49_31_a_reference_finds_a_site_stored_in_nfd() -> None:
    """E.49 #31, META-006: a device's site in NFD or NFC finds a site that the API stored in NFD.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    snapshot = Snapshot(sites=(Site(new_id(SiteId), _nfd("Zürich"), None, API_MANAGED),))
    checks = Checks(frozenset({"network-v2c"}), None, TargetPolicy.parse([], list(DEFAULT_DENIED)))
    for name in (_nfd("Zürich"), "Zürich"):
        inv = parse_document({"devices": [{"name": "edge1", "address": "192.0.2.1",
                                           "site": name}]}, "inventory.toml")  # fmt: skip
        assert not validate(inv, snapshot, checks).problems
