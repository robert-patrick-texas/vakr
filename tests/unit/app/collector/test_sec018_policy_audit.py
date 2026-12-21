"""SEC-018: the collector audits each version of ``policies.toml`` that it takes up (E.52).

At its start and at each reload, the collector compares the file's SHA-256
with the newest ``policy.change`` event of that file and appends one only
when they differ. A failed write is logged and stops nothing.

Dependencies:
    pytest; the collector lab's relocated install and the real service.

Example:
    $ uv run pytest tests/unit/app/collector/test_sec018_policy_audit.py
"""

import asyncio
import hashlib
import logging
from contextlib import closing
from pathlib import Path

import pytest

from tests.integration.collector.collector_lab import make_root
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.app.collector.build import build_parts
from vakr.app.collector.policy_audit import audit_policy, version_id
from vakr.app.collector.service import CollectorService
from vakr.app.collector.timings import ServiceTimings
from vakr.cli.main import main
from vakr.domain.control import AuditEvent
from vakr.domain.errors import StorageError
from vakr.domain.paging import PageRequest
from vakr.paths import InstallPaths
from vakr.policy.rules import Policy
from vakr.ports.clock import SystemClock
from vakr.ports.metadata import AuditFilter

FAST = ServiceTimings(checkpoint_interval_s=0.2, health_interval_s=0.2, change_poll_s=0.1)
RULE = """
[[interface_policy.rules]]
name = "no-user-ports"
action = "exclude"
match.ifalias = ["exact:", "user port"]
"""


def _events(paths: InstallPaths) -> list[AuditEvent]:
    """Read the policy events, oldest first, from a fresh start of the collector's parts.

    Args:
        paths: The relocated install.

    Returns:
        list[AuditEvent]: The ``policy.change`` events of its ``policies.toml``.

    Raises:
        None
    """

    async def read() -> list[AuditEvent]:
        """Start the parts, which audits the file, and read the log.

        Args:
            None

        Returns:
            list[AuditEvent]: The events.

        Raises:
            None
        """
        parts = await build_parts(paths)
        try:
            actor = AuditFilter(actor=f"file:{paths.config_dir / 'policies.toml'}")
            with parts.uow_factory() as uow:
                return list(reversed(uow.audit.list_page(PageRequest(limit=50), actor).items))
        finally:
            await parts.spool.close()
            await parts.close()

    return asyncio.run(read())


def test_sec018_each_new_version_of_policies_toml_is_audited_once(tmp_path: Path) -> None:
    """SEC-018, E.52: a start, an unchanged restart, a reload, and a removal.

    Args:
        tmp_path: Test directory.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161)
    policies = paths.config_dir / "policies.toml"
    assert _events(paths) == []  # no file, nothing to record
    policies.write_text(RULE, encoding="utf-8")
    first = _events(paths)
    assert _events(paths) == first  # a restart without a change adds nothing
    (event,) = first
    digest = hashlib.sha256(RULE.encode()).hexdigest()
    assert (event.action, event.object_type, event.object_id) == (
        "policy.change", "policies_file", version_id(digest))  # fmt: skip
    assert event.summary == f"policies.toml: 1 rule now, SHA-256 {digest[:12]}"
    assert "user port" not in event.summary  # a rule never reaches the record

    async def reload_twice() -> None:
        """Change the file and reload, then remove it and reload.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        parts = await build_parts(paths)
        service = CollectorService(parts, FAST)
        try:
            policies.write_text(RULE.replace("user port", "spare"), encoding="utf-8")
            assert await service.reload()
            policies.unlink()
            assert await service.reload()
        finally:
            await parts.spool.close()
            await parts.close()

    asyncio.run(reload_twice())
    summaries = [e.summary for e in _events(paths)]
    assert summaries[1].startswith("policies.toml: 1 rule now, SHA-256 ")
    assert summaries[1:] == [summaries[1], "policies.toml removed: no rules now"]
    assert summaries[1] != summaries[0]


def test_sec018_collector_once_writes_no_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SEC-018, E.52, 18.3: ``vakr collector once`` loads the rules but audits nothing.

    Args:
        tmp_path: Test directory.
        monkeypatch: Relocates the install.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161)
    monkeypatch.setenv("VAKR_ROOT", str(paths.root))
    (paths.config_dir / "policies.toml").write_text(RULE, encoding="utf-8")
    assert main(["collector", "once", "nosuch"]) == 78  # the rules load, then no device
    store = SqliteMetadataStore(paths.state_dir / METADATA_FILE)
    with closing(store), sqlite_uow_factory(store)() as uow:
        assert uow.audit.list_page(PageRequest(limit=50)).items == ()
    assert len(_events(paths)) == 1  # the running collector's start records it


def test_sec018_an_audit_that_cannot_be_written_stops_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """SEC-018, SVC-006: the write fails; the load goes on and the log names the event.

    Args:
        tmp_path: The configuration directory.
        caplog: Log capture.

    Returns:
        None

    Raises:
        None
    """

    def broken() -> object:
        """Stand in for a metadata database that refuses work.

        Args:
            None

        Returns:
            object: Never returns.

        Raises:
            StorageError: Always.
        """
        raise StorageError("database is locked", retryable=True)

    with caplog.at_level(logging.WARNING, "vakr"):
        audit_policy(broken, SystemClock(), tmp_path, Policy(), "ab" * 32)  # ty: ignore[invalid-argument-type]
    (line,) = [
        r for r in caplog.records if getattr(r, "event_id", "") == "collector.policy_audit_unsaved"
    ]
    assert "policies.toml is not audited (StorageError)" in line.getMessage()
