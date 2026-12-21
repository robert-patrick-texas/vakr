"""CLI: ``vakr site`` (META-006, META-008, META-009, MPOS-003, SEC-018; E.37 #19, E.50).

Runs the real commands against a relocated install (``VAKR_ROOT``) with a SQLite
metadata database: a site is added, listed, shown, changed, renamed, retired and restored,
each change audited as ``cli:<login>``. A site that devices hold refuses to retire and says
how many; a file-managed site refuses naming the file; a peer refuses naming the primary; a
TOML import that names a retired site by its UUID refuses and says how to restore it, and so
does one that names a retired region (E.50 #29).

Dependencies:
    pytest; vakr.cli.main; the SQLite metadata adapter.

Example:
    $ uv run pytest tests/unit/inventory/test_site_cli.py
"""

import json
import unicodedata
from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.cli.main import main
from vakr.domain.paging import PageRequest
from vakr.domain.source import HIRDIR
from vakr.inventory.model import FILE_OWNER


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Relocate the install with a migrated metadata database.

    Args:
        tmp_path: Install root.
        monkeypatch: Sets ``VAKR_ROOT``.

    Returns:
        Path: The install root.

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    (tmp_path / "etc/vakr").mkdir(parents=True)
    (tmp_path / "var/lib/vakr").mkdir(parents=True)
    metadata_migrations(tmp_path / "var/lib/vakr" / METADATA_FILE).migrate()
    return tmp_path


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    """Run ``vakr`` and return its exit code and combined output.

    Args:
        capsys: Captures output.
        *argv: Arguments.

    Returns:
        tuple[int, str]: Exit code and stdout plus stderr.

    Raises:
        None
    """
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out + out.err


def opened(root: Path) -> SqliteMetadataStore:
    """Open the install's metadata database.

    Args:
        root: Install root.

    Returns:
        SqliteMetadataStore: The store; the caller closes it.

    Raises:
        None
    """
    return SqliteMetadataStore(root / "var/lib/vakr" / METADATA_FILE)


def test_meta006_site_add_list_show_set_rename_retire_restore(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """META-006, META-009, SEC-018, E.50: one code path with the API's, audited as cli:<login>.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, text = run(capsys, "site", "add", "dal1", "--code", "DAL1", "--time-zone",
                     "America/Chicago")  # fmt: skip
    assert code == 0, text
    assert "API-managed, version 1" in text
    assert "changed: created" in text
    assert run(capsys, "site", "add", "dal1")[0] == 1  # the name is taken
    code, text = run(capsys, "site", "set", "DAL1", "--description", "lab", "--code", "")
    assert code == 0, text
    assert "changed: code: DAL1 -> none" in text
    assert "version 2" in text
    code, text = run(capsys, "site", "rename", "dal1", "dal2", "--json")
    record = json.loads(text)
    assert (record["name"], record["description"], record["devices"]) == ("dal2", "lab", 0)
    code, text = run(capsys, "site", "retire", record["id"])
    assert (code, "dal2 (" in text, "retired, API-managed" in text) == (0, True, True)
    assert run(capsys, "site", "list")[1] == ""  # the retired site only with --retired
    code, text = run(capsys, "site", "list", "--retired", "--json")
    assert [(s["name"], s["retired"]) for s in json.loads(text)["sites"]] == [("dal2", True)]
    code, text = run(capsys, "site", "restore", "dal2")
    assert (code, "changed: retired: True -> False" in text) == (0, True)
    assert run(capsys, "site", "show", "nowhere")[0] == 1
    assert run(capsys, "site")[0] == 2
    store = opened(root)
    try:
        with sqlite_uow_factory(store)() as uow:
            events = uow.audit.list_page(PageRequest(20)).items
    finally:
        store.close()
    actions = sorted(e.action for e in events)
    assert actions == ["site.create", "site.retire", "site.update", "site.update", "site.update"]
    assert all(e.actor.startswith("cli:") for e in events)


def test_meta009_retire_refuses_a_held_site_and_a_file_site(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """META-008, META-009, E.37 #14: how many devices hold it; the file that manages it.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    held = samples.site("hou1", code="HOU1")
    filed = samples.site("Frankfurt", code="FRA", managed_by=FILE_OWNER)
    store = opened(root)
    try:
        with sqlite_uow_factory(store)() as uow:
            uow.sites.add(held)
            uow.sites.add(filed)
            uow.devices.add(samples.device("edge1", site_id=held.id))
            uow.commit()
    finally:
        store.close()
    code, text = run(capsys, "site", "retire", "hou1")
    assert (code, "still holds 1 device(s)" in text) == (1, True), text
    code, text = run(capsys, "site", "rename", "Frankfurt", "Frankfurt-2")
    assert (code, "inventory.toml" in text) == (1, True), text
    code, text = run(capsys, "site", "show", "FRA")
    assert (code, "file:inventory.toml" in text or "inventory.toml" in text) == (0, True), text


def test_e50_10_site_output_escapes_what_a_terminal_would_run(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.50 #10: a terminal escape or a hidden character in any text is shown through repr.

    A description that an admin saved, or a code and a region from hirdir, never reach the
    terminal as they are: an escape could set its title, and a hidden character hides a
    look-alike.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    zone = samples.region("Americas\u200b")
    odd = samples.site("dal3", code="DAL\u200b3", region_id=zone.id,
                       description="\x1b]0;owned\x07 note")  # fmt: skip
    store = opened(root)
    try:
        with sqlite_uow_factory(store)() as uow:
            uow.regions.add(zone)
            uow.sites.add(odd)
            uow.commit()
    finally:
        store.close()
    for argv in (("site", "show", "dal3"), ("site", "list")):
        code, text = run(capsys, *argv)
        assert code == 0, text
        assert "\x1b" not in text, argv
        assert "\u200b" not in text, argv
        assert "'DAL\\u200b3'" in text, text
        assert "'Americas\\u200b'" in text, text
    assert "'\\x1b]0;owned\\x07 note'" in run(capsys, "site", "show", "dal3")[1]


def test_e50_10_a_refusal_escapes_a_stored_name_too(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.50 #10, E.49 #34: a refusal that names a site from hirdir shows a hidden character.

    A stored name holds no control character, but one from hirdir may hold U+202E, which
    shows the text after it right to left, so a terminal would show another name.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    odd = samples.site("dal\u202e9", code="ODD", managed_by=HIRDIR)
    store = opened(root)
    try:
        with sqlite_uow_factory(store)() as uow:
            uow.sites.add(odd)
            uow.commit()
    finally:
        store.close()
    code, text = run(capsys, "site", "set", str(odd.id), "--code", "X")
    assert code == 1, text
    assert "\u202e" not in text, text
    assert "dal\\u202e9" in text, text


@pytest.mark.usefixtures("root")
def test_e50_site_names_go_through_the_one_check_of_typed_names(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """E.49 #29 to #32, E.50 #10: ``vakr site`` refuses a look-alike space and keeps NFC.

    Args:
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, text = run(capsys, "site", "add", "dal\u00a04")
    assert code == 1, text
    assert "U+00A0" in text, text
    assert run(capsys, "site", "list", "--json")[1].count('"name"') == 0
    code, text = run(capsys, "site", "add", unicodedata.normalize("NFD", "Zürich"), "--json")
    assert code == 0, text
    assert json.loads(text)["name"] == unicodedata.normalize("NFC", "Zürich")
    code, text = run(capsys, "site", "rename", "Zürich", "Zürich\u00a02")
    assert (code, "U+00A0" in text) == (1, True), text


def test_e50_a_shared_name_is_refused_and_a_path_or_code_finds_the_site(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.41, E.50 #11: two sites of one name in two regions; the message names both.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    us, eu = samples.region("US"), samples.region("EU")
    store = opened(root)
    try:
        with sqlite_uow_factory(store)() as uow:
            uow.regions.add(us)
            uow.regions.add(eu)
            uow.sites.add(samples.site("lab", code="LAB-US", region_id=us.id))
            uow.sites.add(samples.site("lab", code="LAB-EU", region_id=eu.id))
            uow.commit()
    finally:
        store.close()
    code, text = run(capsys, "site", "show", "lab")
    assert code == 1, text
    assert "US > lab" in text
    assert "EU > lab" in text
    code, text = run(capsys, "site", "show", "EU > lab", "--json")
    assert (code, json.loads(text)["code"]) == (0, "LAB-EU")
    assert json.loads(run(capsys, "site", "show", "LAB-US", "--json")[1])["region"]["path"] == "US"


def test_e50_the_export_command_refuses_a_name_vakr_refuses(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """META-010, E.50 #13: ``vakr inventory export`` exits 1, names the site and how to rename it.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    hidden = samples.site("lab" + chr(0x200B) + "1", code="LAB1")
    store = opened(root)
    try:
        with sqlite_uow_factory(store)() as uow:
            uow.sites.add(hidden)
            uow.commit()
    finally:
        store.close()
    code, text = run(capsys, "inventory", "export")
    assert code == 1, text
    assert f"site {hidden.name!r} ({hidden.id}): name must not contain U+200B" in text
    assert "\\u200b" in text  # the name shown escaped, never as it is
    assert "vakr site rename" in text
    assert run(capsys, "site", "rename", "LAB1", "lab1")[0] == 0
    code, text = run(capsys, "inventory", "export")
    assert (code, 'name = "lab1"' in text) == (0, True)


def test_mpos003_site_changes_refuse_on_a_peer(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-003: every change refuses on a peer, naming the primary; reads still work.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    (root / "etc/vakr/config.toml").write_text(
        '[node]\nrole = "peer"\nposition = "west"\nprimary_url = "https://vakr-east.example.net"\n'
    )
    for argv in (("site", "add", "dal1"), ("site", "retire", "dal1"), ("site", "restore", "x")):
        code, text = run(capsys, *argv)
        assert (code, "vakr-east.example.net" in text) == (1, True), argv
    assert run(capsys, "site", "list")[0] == 0


def test_e50_an_import_does_not_restore_a_retired_site(
    root: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """E.37 #19, E.50 #12: by its UUID too, the import refuses and says how to restore it.

    A site that hirdir retired is restored in hirdir: ``vakr site restore`` refuses it.

    Args:
        root: Install root.
        capsys: Captures output.
        tmp_path: Where the import file goes.

    Returns:
        None

    Raises:
        None
    """
    code, text = run(capsys, "site", "add", "dal1", "--json")
    site = json.loads(text)
    assert run(capsys, "site", "retire", "dal1")[0] == 0
    bulk = tmp_path / "bulk.toml"
    bulk.write_text(f'config_version = 3\n[[sites]]\nname = "dal1"\nuuid = "{site["id"]}"\n'
                    'description = "back"\n')  # fmt: skip
    code, text = run(capsys, "inventory", "import", str(bulk), "--apply")
    assert code == 1, text
    assert f"is retired: rename or restore it first (`vakr site restore {site['id']}`" in text
    assert run(capsys, "site", "restore", site["id"])[0] == 0
    code, text = run(capsys, "inventory", "import", str(bulk), "--apply")
    assert code == 0, text
    assert json.loads(run(capsys, "site", "show", "dal1", "--json")[1])["description"] == "back"
    gone = samples.site("hou9", code="HOU9", managed_by=HIRDIR, retired=True)
    store = opened(root)
    try:
        with sqlite_uow_factory(store)() as uow:
            uow.sites.add(gone)
            uow.commit()
    finally:
        store.close()
    bulk.write_text(f'config_version = 3\n[[sites]]\nname = "hou9"\nuuid = "{gone.id}"\n')
    code, text = run(capsys, "inventory", "import", str(bulk), "--apply")
    assert (code, "is retired in hirdir: restore it there" in text) == (1, True), text
    assert "vakr site restore" not in text


def test_e50_29_an_import_does_not_restore_a_retired_region(
    root: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """E.50 #29 (META-014, META-015): an import refuses a retired region, by name or by UUID.

    The message names the region and the way to restore it, as for a site
    (E.50 #12). A region that hirdir retired is restored in hirdir.

    Args:
        root: Install root.
        capsys: Captures output.
        tmp_path: Where the import file goes.

    Returns:
        None

    Raises:
        None
    """
    gone = samples.region("Texas", retired=True)
    theirs = samples.region("Ohio", managed_by=HIRDIR, retired=True)
    store = opened(root)
    try:
        with sqlite_uow_factory(store)() as uow:
            uow.regions.add(gone)
            uow.regions.add(theirs)
            uow.commit()
    finally:
        store.close()
    bulk = tmp_path / "bulk.toml"
    for key in (f'uuid = "{gone.id}"\ndescription = "back"', 'description = "back"'):
        bulk.write_text(f'config_version = 3\n[[regions]]\nname = "Texas"\n{key}\n')
        code, text = run(capsys, "inventory", "import", str(bulk), "--apply")
        assert code == 1, text
        assert f"region 'Texas' ({gone.id}) is retired: rename or restore it first" in text
        assert "its page in the web UI" in text
    bulk.write_text(f'config_version = 3\n[[regions]]\nname = "Ohio"\nuuid = "{theirs.id}"\n')
    code, text = run(capsys, "inventory", "import", str(bulk), "--apply")
    assert (code, "is retired in hirdir: restore it there" in text) == (1, True), text
