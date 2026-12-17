"""A relocated install that takes its inventory from hirdir, for the tests of the commands (E.43).

The fixture ``root`` (shared through ``conftest``) has a credential, a SQLite
database, a bundle in a file, and the settings. ``run`` runs the real command.

Dependencies:
    pytest; vakr.cli.main; tests.unit.inventory.source_bundles.

Example:
    $ uv run pytest tests/unit/inventory/test_source_cli.py
"""

from pathlib import Path

import pytest

from tests.unit.inventory.inventory_fixtures import SAMPLE_INVENTORY, write_inventory
from tests.unit.inventory.source_bundles import raw, replacement
from vakr.adapters.sqlite.metadata import METADATA_FILE, metadata_migrations
from vakr.cli.main import main

SETTINGS = """config_version = 5
[inventory.source]
kind = "hirdir"
bundle = "{bundle}"
default_credential = "network-v2c"
"""

FILE = SAMPLE_INVENTORY.replace("192.0.2.10", "192.0.2.50")
"""Two devices of the file's own: hirdir's router has the sample's first address."""
EDITED = FILE.replace("192.0.2.20", "192.0.2.21")
"""The same file after a person changed a device that vakr has already."""


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Relocate the install, with a credential, a database, a bundle and the settings.

    Args:
        tmp_path: Install root.
        monkeypatch: Sets ``VAKR_ROOT``.

    Returns:
        Path: The install root.

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    secrets_dir = tmp_path / "etc/vakr/secrets"
    secrets_dir.mkdir(parents=True, mode=0o750)
    creds = secrets_dir / "credentials.toml"
    creds.write_text('[credentials.network-v2c]\nversion = "2c"\ncommunity = "fake-for-tests"\n')
    creds.chmod(0o640)
    (tmp_path / "var/lib/vakr").mkdir(parents=True)
    metadata_migrations(tmp_path / "var/lib/vakr" / METADATA_FILE).migrate()
    (tmp_path / "bundle.json").write_bytes(raw(replacement()))
    configure(tmp_path, SETTINGS.format(bundle=tmp_path / "bundle.json"))
    return tmp_path


def configure(root: Path, text: str) -> None:
    """Write ``config.toml``.

    Args:
        root: Install root.
        text: Its content.

    Returns:
        None

    Raises:
        None
    """
    (root / "etc/vakr/config.toml").write_text(text)


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    """Run ``vakr inventory``.

    Args:
        capsys: Captures output.
        *argv: Arguments after ``inventory``.

    Returns:
        tuple[int, str, str]: Exit status, standard output and standard error.

    Raises:
        None
    """
    code = main(["inventory", *argv])
    said = capsys.readouterr()
    return code, said.out, said.err


def before_hirdir(root: Path, capsys: pytest.CaptureFixture[str], text: str) -> None:
    """Apply an ``inventory.toml`` while vakr works alone; with hirdir it may add nothing (#16).

    Args:
        root: Install root.
        capsys: Captures output.
        text: The file.

    Returns:
        None

    Raises:
        None
    """
    settings = (root / "etc/vakr/config.toml").read_text()
    configure(root, "config_version = 5\n")
    write_inventory(root / "etc/vakr", text)
    code, out, _ = run(capsys, "apply", "--dev")
    assert (code, "inventory.toml: applied" in out) == (0, True)
    configure(root, settings)
