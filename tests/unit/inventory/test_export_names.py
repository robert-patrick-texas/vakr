"""META-010, E.41 #19, E.49, E.50: an export is a file that vakr takes, whatever names it stores.

A stored name with a character that can't be seen or a look-alike space refuses the export,
naming each record, its UUID, the field and the character; a name in NFD form is written as
stored, and the file, read back, names the same records.

Dependencies:
    pytest; tests.unit.inventory.bulk_fixtures.

Example:
    $ uv run pytest tests/unit/inventory/test_export_names.py
"""

import unicodedata
from dataclasses import replace

import pytest

from tests.unit.inventory.bulk_fixtures import Seeded, plan_text, seeded
from vakr.inventory.export_check import MAX_NAMED, require_importable
from vakr.inventory.export_csv import export_csv
from vakr.inventory.export_data import ExportError, ExportSet, load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.files import parse_inventory
from vakr.inventory.parse import MAX_SITES

NFD = unicodedata.normalize("NFD", "Zürich-9")


def renamed(store: Seeded, name: str) -> ExportSet:
    """Store a name for core9, as a name from hirdir or from before E.41 is stored, and export.

    Args:
        store: The seeded store.
        name: core9's new name, stored as given.

    Returns:
        ExportSet: The export of every owner.

    Raises:
        None
    """
    with store.factory() as uow:
        core9 = uow.devices.get(store.core9.id)
        assert core9 is not None
        uow.devices.update(replace(core9, name=name), writer=core9.managed_by)
        uow.commit()
    with store.factory() as uow:
        return load_export(uow, "all", unannotated=True)


@pytest.mark.parametrize(
    ("char", "why"),
    [("\u200b", "U+200B, a character that can't be seen"), ("\u00a0", "U+00A0 (no-break space)")],
    ids=["hidden", "look-alike-space"],
)
def test_meta010_a_name_vakr_refuses_refuses_the_export(char: str, why: str) -> None:
    """META-010, E.41 #19, E.49 #29, E.50: both formats; the message names record and character.

    Args:
        char: The character in the stored name.
        why: What the message says of it.

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    found = renamed(store, f"core{char}9")
    for fmt, kind in (("toml", None), ("toml", "devices"), ("csv", "devices")):
        with pytest.raises(ExportError) as refused:
            require_importable(found, fmt, kind)
        text = str(refused.value)
        assert f"device {f'core{char}9'!r} ({store.core9.id}): name must not contain {why}" in text
        assert char not in text  # shown through repr, escaped
        assert "vakr device set --name" in text
    require_importable(found, "csv", "annotations")  # the annotations name the device: no problem


def test_meta010_a_name_in_nfd_is_exported_and_read_back_as_the_same_record() -> None:
    """META-010, E.49 #31, #32, E.50: the file passes; its devices are the stored ones, one renamed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    found = renamed(store, NFD)
    require_importable(found, "toml", None)
    text = export_toml(found, None)
    assert NFD in text
    read = parse_inventory(text.encode(), "export.toml")
    stored = {
        (str(d.device.id), unicodedata.normalize("NFC", d.device.name)) for d in found.devices
    }
    assert {(str(d.uuid), d.name) for d in read.devices} == stored
    assert export_csv(found, "devices").count(NFD) == 1
    nfc = unicodedata.normalize("NFC", NFD)  # one rename to NFC, as E.49 #32 says of apply
    assert plan_text(store.factory, text.encode(), "export.toml") == [
        "export.toml: 1 update, 7 unchanged",
        f"  update device {nfc}: name: {NFD} -> {nfc}",
    ]


def test_meta010_a_refusal_names_five_records_and_counts_the_rest() -> None:
    """E.50: the message is bounded, whatever the export holds.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    found = renamed(store, "core\u200b9")
    many = replace(found, devices=found.devices * (MAX_NAMED + 3))
    with pytest.raises(ExportError) as refused:
        require_importable(many, "csv", "devices")
    assert str(refused.value).count("U+200B") == MAX_NAMED
    assert str(refused.value).endswith("and 3 more")


def test_meta010_more_sites_than_one_file_holds_refuse_the_export() -> None:
    """E.26, E.50 #13: a table over its bound stops the export of the tables that hold it.

    The database may hold 10,000 sites, and one file 1,000, so the reader refuses the
    whole table, with no record to name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = renamed(seeded(), "core9")
    many = replace(found, sites=(found.sites * (MAX_SITES + 1))[: MAX_SITES + 1])
    for kind in (None, "devices"):
        with pytest.raises(ExportError) as refused:
            require_importable(many, "toml", kind)
        assert f"sites: at most {MAX_SITES} entries are allowed" in str(refused.value)
        assert "narrow with --owner" in str(refused.value)
    require_importable(many, "csv", "devices")  # a device CSV holds no site
