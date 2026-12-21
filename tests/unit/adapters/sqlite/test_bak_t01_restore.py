"""BAK-T01: a metadata backup, restored as the guide says, keeps every record and its UUID.

The database guide's restore moves the database and its WAL aside and puts
the backup in its place. The restored file then holds the same users,
devices, interfaces and their identity history, keywords, dashboards,
collection policies and audit log, each under its old UUID, so telemetry and
history still match their devices (SVC-008).

Dependencies:
    pytest; the SQLite metadata adapter and the samples of the contract tests.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_bak_t01_restore.py
"""

import shutil
from contextlib import closing
from datetime import UTC
from pathlib import Path

from tests.contract import contract_auth_samples as a
from tests.contract import contract_samples as s
from tests.contract.contract_dashboards import dashboard
from tests.contract.contract_keywords import keyword
from tests.unit.adapters.sqlite.sqlite_testkit import manager, migrated_store
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.app.collector.policy_audit import version_id
from vakr.auth.audit import record
from vakr.domain.paging import PageRequest


def test_bak_t01_a_restored_backup_keeps_users_keywords_policies_and_identity_history(
    tmp_path: Path,
) -> None:
    """BAK-T01, SVC-008, SEC-018: each kind of record reads back equal, under its UUID.

    Args:
        tmp_path: Directory for the database and the backup.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    user, device, wan, noc, rules = a.user(), s.device(), keyword(1, "wan"), dashboard(), s.policy()
    iface = s.interface(device.id)
    decision = s.history(iface, s.T0)
    with sqlite_uow_factory(store)() as uow:
        uow.users.add(user)
        uow.devices.add(device)
        uow.interfaces.add(iface)
        uow.interfaces.append_identity_history(decision)
        uow.keywords.add(wan)
        uow.dashboards.add(noc)
        uow.policies.add(rules)
        record(uow, "policy.change", version_id("ab" * 32), "policies.toml: 1 rule now",
               at=s.T0, actor="file:/etc/vakr/policies.toml")  # fmt: skip
        uow.commit()
    with sqlite_uow_factory(store)() as uow:
        stored = (uow.interfaces.get(iface.id), uow.audit.list_page(PageRequest(limit=10)).items)
    copy = manager(db).backup(tmp_path / "backups", UTC)
    store.close()
    aside = tmp_path / "broken"  # the guide's restore: the old files aside, the copy in place
    aside.mkdir()
    for name in (METADATA_FILE, f"{METADATA_FILE}-wal", f"{METADATA_FILE}-shm"):
        if (tmp_path / name).exists():
            shutil.move(tmp_path / name, aside / name)
    shutil.copyfile(copy, db)
    restored = SqliteMetadataStore(db)
    with closing(restored), sqlite_uow_factory(restored)() as uow:
        assert uow.users.get(user.id) == user
        assert uow.devices.get(device.id) == device
        assert (uow.interfaces.get(iface.id), uow.audit.list_page(PageRequest(limit=10)).items) == (
            stored
        )
        assert uow.interfaces.identity_history(iface.id, PageRequest()).items == (decision,)
        assert uow.keywords.get(wan.id) == wan
        assert uow.dashboards.get(noc.id) == noc
        assert uow.policies.get(rules.id) == rules
