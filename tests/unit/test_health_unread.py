"""What the checks say to an account that can't read vakr's files (OPS-001, E.73 #4).

Each check runs as ``vakr check health`` runs it, on a node whose folder or configuration this
account can't open. A check must say so, with what to do: never that the check failed
internally, and never that there is nothing yet.

Dependencies:
    pytest; vakr.health.registry.

Example:
    $ uv run pytest tests/unit/test_health_unread.py
"""

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from vakr.health.access import refused
from vakr.health.model import Status
from vakr.health.registry import run_checks
from vakr.inventory.source.files import FOLDER
from vakr.inventory.source.kept import RECORD_FILE
from vakr.paths import InstallPaths
from vakr.replication import observation_status as obs_status
from vakr.replication import status

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="root opens every folder")
PEER = '[node]\nrole = "peer"\nprimary_url = "https://vakr-east.example.net"\n'
PARTNER = '[node]\npeer_url = "https://vakr-west.example.net"\n'
SOURCE = '[inventory.source]\nkind = "hirdir"\n'
LIB = "var/lib/vakr"
CONFIG = ("config", "tls_policy", "spool", "collector", "replication")
STATE = ("metadata_db", "telemetry_db", "rollups", "rankings", "spool", "collector")


@pytest.mark.parametrize(
    ("closed", "text", "names"),
    [
        pytest.param("etc/vakr/config.toml", "", (*CONFIG, "source"), id="configuration"),
        pytest.param(LIB, PEER, (*STATE, "replication"), id="state-of-a-peer"),
        pytest.param(LIB, PARTNER, (*STATE, "replication"), id="state-of-a-primary-with-a-partner"),
        pytest.param(LIB, SOURCE, (*STATE, "inventory_source"), id="state-with-a-source"),
        pytest.param(f"{LIB}/{status.FILE}", PEER, ("replication",), id="metadata-pull"),
        pytest.param(f"{LIB}/{obs_status.FILE}", PEER, ("replication",), id="observation-pull"),
        pytest.param(f"{LIB}/{FOLDER}/{RECORD_FILE}", SOURCE, ("inventory_source",), id="source"),
    ],
)
def test_e73_4_a_check_that_may_not_read_says_so_and_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, closed: str, text: str, names: tuple[str, ...]
) -> None:
    """E.73 #4, OPS-001: UNKNOWN, the file, and "run as root"; an empty spool is not claimed.

    Args:
        tmp_path: Installation root.
        monkeypatch: Sets ``VAKR_ROOT``.
        closed: The file or folder that this account can't open.
        text: The configuration.
        names: The checks that need it.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    paths = InstallPaths.under(tmp_path)
    paths.config_dir.mkdir(parents=True)
    paths.state_dir.mkdir(parents=True)
    (paths.config_dir / "config.toml").write_text(f"config_version = 5\n{text}")
    target = tmp_path / closed
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{}")
    mode = target.stat().st_mode
    target.chmod(0)
    try:
        found = {r.name: r for r in run_checks()}
    finally:
        target.chmod(mode)
    for name in names:
        assert found[name].status is Status.UNKNOWN, found[name]
        assert found[name].summary.startswith(f"this account can't read {target}"), found[name]
        assert found[name].summary.endswith("; run as root")
    assert not [r for r in found.values() if "failed internally" in r.summary]


@pytest.mark.parametrize(
    "make",
    [
        pytest.param(lambda _path: PermissionError("writes are refused here"), id="no-file"),
        pytest.param(lambda path: PermissionError(13, "Permission denied", str(path)), id="open"),
        pytest.param(lambda path: FileNotFoundError(2, "No such file", str(path)), id="missing"),
    ],
)
def test_e73_4_another_trouble_keeps_its_own_words(
    tmp_path: Path, make: Callable[[Path], OSError]
) -> None:
    """E.73 #4: "run as root" is said only of a file that this account can't read.

    Args:
        tmp_path: A folder that this account can read.
        make: Makes the error.

    Returns:
        None

    Raises:
        None
    """
    assert refused("spool", make(tmp_path)) is None
