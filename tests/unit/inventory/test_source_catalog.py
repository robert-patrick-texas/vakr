"""hirdir's model catalog in a bundle: read and kept (ADR-038 phase 1b, E.47).

Requirement IDs: META-016, META-017, CFG-016, SEC-018; E.47 #1 and #2; E.49 #5.

Dependencies:
    pytest; tests.unit.inventory.source_bundles, source_cli_kit; the contract's examples.

Example:
    $ uv run pytest tests/unit/inventory/test_source_catalog.py
"""

import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.unit.inventory.source_bundles import CATALOG, raw, replacement
from tests.unit.inventory.source_cli_kit import run
from vakr.adapters.memory import memory_uow_factory
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.domain.model_catalog import MAX_CATALOG_ENTRIES, MAX_CATALOG_VENDORS, ModelCatalog
from vakr.domain.paging import PageRequest
from vakr.inventory.source.bundle import MAX_RECORDS, read_bundle
from vakr.inventory.source.catalog import keep_catalog, over_lines
from vakr.inventory.source.rows import BundleError
from vakr.ports.clock import ManualClock


def _bundle() -> dict[str, Any]:
    """Return the contract's example of a bundle with a catalog.

    Args:
        None

    Returns:
        dict[str, Any]: A copy of its own.

    Raises:
        None
    """
    return json.loads(CATALOG.read_text("utf-8"))


def test_e47_the_catalog_is_read() -> None:
    """E.47 #2: the two lists are read, each model with its vendor's key.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = read_bundle(CATALOG.read_bytes()).catalog
    assert found is not None
    assert [v.name for v in found.vendors] == ["Cisco", "Example Networks"]
    c9300 = next(e for e in found.entries if e.pid == "C9300-48P")
    assert c9300.vendor_hid == found.vendors[0].hid
    assert (c9300.pid_aliases, c9300.model_name, c9300.type) == (
        ("C9300-48P-A", "C9300-48P-E"), "Catalyst 9300", "switch")  # fmt: skip
    assert c9300.sys_object_ids == ("1.3.6.1.4.1.9.1.2494",)


def test_e47_a_bundle_without_the_lists_gives_no_catalog() -> None:
    """E.47 #2: a bundle of contract 1.1.0 has no catalog, so vakr's copy stays.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    bundle = _bundle()
    del bundle["vendors"], bundle["catalog_entries"]
    assert read_bundle(raw(bundle)).catalog is None
    bundle["vendors"] = []
    assert read_bundle(raw(bundle)).catalog == ModelCatalog()


def test_e47_retired_records_are_left_out() -> None:
    """E.47 #2: a retired model, and each model of a retired vendor, are left out.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    bundle = _bundle()
    bundle["catalog_entries"][0]["record_status"] = "retired"
    bundle["vendors"][1]["record_status"] = "retired"
    found = read_bundle(raw(bundle)).catalog
    assert found is not None
    assert [v.name for v in found.vendors] == ["Cisco"]
    assert [e.pid for e in found.entries] == ["C9300-48P", "C9300-24P"]


NUMBER = "must be a whole number from 0 to 4,294,967,295"
TEXTS = "must be a list of text, each 1 to {} characters long"
OIDS = "must be a list of sysObjectIDs that begin 1.3.6.1.4.1., each 1 to 200 characters long"


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("vendors.0.enterprise_number", "9", f"vendors[0].enterprise_number: {NUMBER}"),
        ("vendors.0.enterprise_number", True, f"vendors[0].enterprise_number: {NUMBER}"),
        ("vendors.0.enterprise_number", 2**32, f"vendors[0].enterprise_number: {NUMBER}"),
        ("vendors.0.hid", None,
         "vendors[0].hid: is missing; vakr keeps the catalog by hirdir's key"),
        ("catalog_entries.1.pid", "", "catalog_entries[1].pid: is missing or empty"),
        ("catalog_entries.1.sys_object_ids", ["1.3.6.1.2.1.1"],
         "catalog_entries[1].sys_object_ids: " + OIDS),
        ("catalog_entries.1.pid_aliases", [7],
         "catalog_entries[1].pid_aliases: " + TEXTS.format(100)),
    ],
)  # fmt: skip
def test_e47_a_catalog_that_breaks_the_format_is_refused(path: str, value: object,
                                                         message: str) -> None:  # fmt: skip
    """E.47 #2, CFG-016: the refusal names the place and the reason, and no value.

    Args:
        path: The value to change.
        value: Its new value.
        message: The refusal.

    Returns:
        None

    Raises:
        None
    """
    bundle = _bundle()
    *above, name = path.split(".")
    holder: Any = bundle
    for step in above:
        holder = holder[int(step) if step.isdigit() else step]
    holder[name] = value
    with pytest.raises(BundleError) as refused:
        read_bundle(raw(bundle))
    assert str(refused.value) == message


def test_e47_keep_catalog_writes_once_with_audit() -> None:
    """E.47 #1, SEC-018: the copy is written and audited when it changed, and only then.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, clock = memory_uow_factory(), ManualClock(datetime(2026, 12, 1, tzinfo=UTC))
    found = read_bundle(CATALOG.read_bytes()).catalog
    assert found is not None
    assert keep_catalog(factory, found, "cli:netops", clock) is True
    assert keep_catalog(factory, found, "cli:netops", clock) is False
    with factory() as uow:
        assert len(uow.model_catalog.load().entries) == 4
        events = uow.audit.list_page(PageRequest()).items
    assert [(e.action, e.summary) for e in events] == [
        ("inventory.source.catalog", "2 vendors, 4 models")]  # fmt: skip


def _kept(root: Path) -> ModelCatalog:
    """Read the copy of the catalog in the node's database.

    Args:
        root: Install root.

    Returns:
        ModelCatalog: The copy.

    Raises:
        None
    """
    with (
        closing(SqliteMetadataStore(root / "var/lib/vakr" / METADATA_FILE)) as store,
        sqlite_uow_factory(store)() as uow,
    ):
        return uow.model_catalog.load()


def test_e47_the_pull_keeps_the_catalog(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """E.47 #2: a pull keeps the catalog; a bundle without it leaves the copy as it was.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    example, bundle = _bundle(), replacement()
    bundle |= {"vendors": example["vendors"], "catalog_entries": example["catalog_entries"]}
    (root / "bundle.json").write_bytes(raw(bundle))
    assert run(capsys, "pull")[0] == 0
    assert len(_kept(root).entries) == 4
    (root / "bundle.json").write_bytes(raw(replacement()))
    assert run(capsys, "pull")[0] == 0
    assert len(_kept(root).entries) == 4


def test_e49_a_catalog_over_a_limit_keeps_the_last_copy(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:  # fmt: skip
    """E.49 #5: the devices come as usual; the catalog's last copy stays, with a warning.

    Args:
        root: Install root.
        capsys: Captures output.
        monkeypatch: Lowers the limit.
        caplog: Captures the log.

    Returns:
        None

    Raises:
        None
    """
    example, bundle = _bundle(), replacement()
    bundle |= {"vendors": example["vendors"], "catalog_entries": example["catalog_entries"]}
    (root / "bundle.json").write_bytes(raw(bundle))
    assert run(capsys, "pull")[0] == 0
    monkeypatch.setitem(MAX_RECORDS, "catalog_entries", 3)
    bundle["catalog_entries"][0]["pid"] = "C9300-OTHER"
    (root / "bundle.json").write_bytes(raw(bundle))
    found = read_bundle(raw(bundle))
    devices = len(read_bundle(raw(replacement())).devices)
    assert (found.catalog, found.catalog_over, len(found.devices)) == (
        None, (("catalog_entries", 4, 3),), devices)  # fmt: skip
    code, out, _ = run(capsys, "pull")
    assert code == 0
    assert "Catalog over 3 models: kept the last copy." in out.splitlines()  # the limit in force
    assert over_lines([("catalog_entries", 20_001, MAX_CATALOG_ENTRIES),
                       ("vendors", 2_001, MAX_CATALOG_VENDORS)]) == [
        "Catalog over 20,000 models: kept the last copy.",
        "Catalog over 2,000 vendors: kept the last copy."]  # fmt: skip
    assert "C9300-OTHER" not in {e.pid for e in _kept(root).entries}
    assert len(_kept(root).entries) == 4
    said = [r.getMessage() for r in caplog.records if "catalog over" in r.getMessage()]
    assert said == ["catalog over a limit (catalog_entries 4); kept the last copy"]
    monkeypatch.setitem(MAX_RECORDS, "devices", 1)
    with pytest.raises(BundleError, match="devices: holds more than 1 records"):
        read_bundle(raw(bundle))  # every other limit still refuses the bundle
