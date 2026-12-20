"""CLI: ``vakr keyword list|add|set|remove|try`` (META-012, SEC-018, E.48).

Runs the real commands against a relocated install (``VAKR_ROOT``) with a
SQLite metadata database: a keyword is added, counts at once from the stored
descriptions, is changed and removed, and a bad pattern exits 1 with the
reason. Output quotes a keyword, so no control character reaches a terminal.

Dependencies:
    pytest; vakr.cli.main; the SQLite metadata adapter.

Example:
    $ uv run pytest tests/unit/inventory/test_keyword_cli.py
"""

import json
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
from vakr.domain.enums import InterestClass
from vakr.domain.paging import PageRequest


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Relocate the install with a migrated metadata database and two described interfaces.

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
    db = tmp_path / "var/lib/vakr" / METADATA_FILE
    metadata_migrations(db).migrate()
    store = SqliteMetadataStore(db)
    try:
        with sqlite_uow_factory(store)() as uow:
            device = uow.devices.add(samples.device("edge1", poll_address="edge1.example.net"))
            for n, text in enumerate(("Shutdown - spare", "user port")):
                uow.interfaces.add(samples.interface(device.id, f"Gi0/0/{n}", if_index=n + 1,
                                                     if_alias=text))  # fmt: skip
            uow.commit()
    finally:
        store.close()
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


def tier(root: Path) -> str:
    """Return the tier that counts of Gi0/0/0.

    Args:
        root: The install root.

    Returns:
        str: The tier.

    Raises:
        None
    """
    store = SqliteMetadataStore(root / "var/lib/vakr" / METADATA_FILE)
    try:
        with sqlite_uow_factory(store)() as uow:
            found = uow.interfaces.list_page(PageRequest(10)).items
    finally:
        store.close()
    return next(i.interest.value for i in found if i.if_name == "Gi0/0/0")


def test_meta012_add_set_remove_and_try_from_the_command_line(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """META-012, E.48: each change counts at once; list shows the count; try stores nothing.

    Args:
        root: The install.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, text = run(capsys, "keyword", "add", "shutdown", "--match", "contains", "--tier",
                     "ignored")  # fmt: skip
    assert (code, text.strip()) == (0, "added contains 'shutdown'; interfaces changed: 1")
    assert tier(root) == InterestClass.IGNORED.value
    code, text = run(capsys, "keyword", "list", "--json")
    rows = json.loads(text)
    assert [(r["source"], r["text"], r["matches"]) for r in rows][-1] == ("database", "shutdown", 1)
    code, text = run(capsys, "keyword", "set", "shutdown", "--match-case")
    assert (code, text.strip()) == (0, "changed 'shutdown'; interfaces changed: 1")
    assert tier(root) == InterestClass.SECONDARY.value
    code, text = run(capsys, "keyword", "try", "spare", "Shutdown - spare", "--match", "word")
    assert (code, text.strip()) == (0, "matches 'spare'")
    code, text = run(capsys, "keyword", "remove", "shutdown")
    assert (code, text.strip()) == (0, "removed 'shutdown'; interfaces changed: 0")
    assert run(capsys, "keyword", "remove", "shutdown")[0] == 1


def test_meta012_try_reads_no_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.48 #27: ``vakr keyword try`` reads no database, so it works before ``vakr db migrate``.

    Args:
        tmp_path: An install root with no database.
        monkeypatch: Sets ``VAKR_ROOT``.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    code, text = run(capsys, "keyword", "try", "shutdown", "Gi0/1 SHUTDOWN", "--match", "contains")
    assert (code, text.strip()) == (0, "matches 'shutdown'")
    assert not (tmp_path / "var/lib/vakr" / METADATA_FILE).exists()


@pytest.mark.usefixtures("root")
def test_policy005_a_bad_pattern_exits_1_with_the_reason(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """POLICY-005, E.48: an unsafe pattern is refused before anything is stored.

    Args:
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, text = run(capsys, "keyword", "add", "(a+)+$", "--match", "pattern", "--tag", "x")
    assert code == 1
    assert "text" in text
    code, text = run(capsys, "keyword", "list", "--json")
    assert all(r["source"] != "database" for r in json.loads(text))
