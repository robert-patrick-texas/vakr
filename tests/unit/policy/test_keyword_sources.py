"""META-012, E.48, E.50: every process matches the database's keywords, and the files' as they are.

``vakr policy explain`` reads the Keywords page's keywords from the metadata database, through
the collector's own reader (``KeywordSet.in_force``). ``vakr-api`` reads the configuration
files' keywords again when a file changes, at most once every ``RECHECK_S`` seconds.

Dependencies:
    pytest; vakr.cli.main; vakr.keywords; the SQLite metadata adapter.

Example:
    $ uv run pytest tests/unit/policy/test_keyword_sources.py
"""

import json
from pathlib import Path

import pytest

from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.cli.main import main
from vakr.domain.enums import InterestClass
from vakr.domain.keywords import MatchKind
from vakr.keywords import KeywordDraft, KeywordService
from vakr.keywords.files import RECHECK_S, FileKeywords
from vakr.policy.keywords import packaged_keywords
from vakr.ports.clock import SystemClock

FACTS = """[[interfaces]]
device = { name = "edge-rtr9", address = "192.0.2.9" }
interface = { ifindex = 7, ifname = "Gi0/0/7", ifalias = "LAB9 test bench", iftype = 6 }
"""


def test_meta012_policy_explain_matches_the_database_keywords(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """META-012, E.48 #22, E.50 #14: a keyword of the Keywords page decides, as in the collector.

    A database that this account can't look for exits 4: an explanation without the
    keywords in force would be wrong.

    Args:
        tmp_path: Relocated installation root.
        monkeypatch: Sets ``VAKR_ROOT``.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    facts = tmp_path / "facts.toml"
    facts.write_text(FACTS)
    argv = ["policy", "explain", "--facts", str(facts), "--json"]
    assert main(argv) == 0  # no database yet: the files' keywords alone
    before = capsys.readouterr().out
    (tmp_path / "var/lib/vakr").mkdir(parents=True)
    path = tmp_path / "var/lib/vakr" / METADATA_FILE
    metadata_migrations(path).migrate()
    store = SqliteMetadataStore(path)
    try:
        service = KeywordService(sqlite_uow_factory(store), SystemClock(), packaged_keywords)
        draft = KeywordDraft("LAB9", MatchKind.WORD, interest=InterestClass.IGNORED, tag="bench")
        service.create(draft, actor="cli:test")
    finally:
        store.close()
    assert main(argv) == 0
    after = capsys.readouterr()
    assert after.err == ""
    was, now = (json.loads(text)["explanations"][0]["decision"] for text in (before, after.out))
    assert (was["interest"], was["description_tags"]) == ("secondary", [])
    assert (now["interest"], now["description_tags"]) == ("ignored", ["bench"])
    path.parent.chmod(0)  # as /var/lib/vakr (0750 vakr:vakr) is to another account
    try:
        assert main(argv) == 4
    finally:
        path.parent.chmod(0o750)
    assert "run it with sudo" in capsys.readouterr().err


def test_meta012_vakr_api_reads_the_files_keywords_again_when_one_changes(tmp_path: Path) -> None:
    """META-012, E.50: a file's change counts at the next look; nothing is read in between.

    Args:
        tmp_path: The configuration directory.

    Returns:
        None

    Raises:
        None
    """
    now = [0.0]
    words = FileKeywords(tmp_path, lambda: now[0])
    texts = lambda: [k.text for k in words().keywords]  # noqa: E731
    assert texts() == ["ISP", "WAN", "UPLINK"]  # no file: the packaged keywords
    config = tmp_path / "config.toml"
    config.write_text(
        '[[interface_classification.keywords]]\nkeyword = "TRANSIT"\ntag = "transit"\n'
    )
    assert texts() == ["ISP", "WAN", "UPLINK"]  # not looked at again yet
    now[0] += RECHECK_S
    assert texts() == ["ISP", "WAN", "UPLINK", "TRANSIT"]
    config.write_text("[interface_classification\n")  # not TOML: the last good ones stay
    now[0] += RECHECK_S
    assert texts() == ["ISP", "WAN", "UPLINK", "TRANSIT"]
    config.unlink()
    now[0] += RECHECK_S
    assert texts() == ["ISP", "WAN", "UPLINK"]
