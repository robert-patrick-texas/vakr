"""``vakr inventory pull``, and ``plan`` and ``apply`` with a source (META-017, META-018, E.43 #13).

Runs the real commands against a relocated install with a SQLite database and a
bundle in a file. ``inventory.toml`` and the bundle each have a transaction of
their own, so each test of a problem looks at the other half too.

Dependencies:
    pytest; vakr.cli.main; tests.unit.inventory.source_bundles.

Example:
    $ uv run pytest tests/unit/inventory/test_source_cli.py
"""

import json
from pathlib import Path

import pytest

from tests.unit.inventory.inventory_fixtures import SAMPLE_INVENTORY, write_inventory
from tests.unit.inventory.source_bundles import changed, raw, replacement
from vakr.adapters.sqlite.metadata import METADATA_FILE, metadata_migrations
from vakr.cli import inventory_source
from vakr.cli.main import main
from vakr.config.cross_checks import first_problem
from vakr.config.loader import EffectiveConfig
from vakr.domain.errors import StorageError
from vakr.health.model import Status
from vakr.health.source_check import check_source
from vakr.inventory.source import settings as source
from vakr.inventory.source.kept import read_record
from vakr.inventory.source.settings import source_problems

SETTINGS = """config_version = 4
[inventory.source]
kind = "hirdir"
bundle = "{bundle}"
default_credential = "network-v2c"
"""

FILE = SAMPLE_INVENTORY.replace("192.0.2.10", "192.0.2.50")
"""Two devices of the file's own: hirdir's router has the sample's first address."""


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


def test_meta018_pull_plan_apply(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """META-017, META-018: a pull changes nothing, a plan shows it all, an apply writes it once.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    assert check_source().summary.startswith("nothing pulled from hirdir yet")
    code, out, _ = run(capsys, "plan")
    assert (code, out) == (0, "hirdir: no bundle yet; run `vakr inventory pull`\n")
    assert run(capsys, "apply", "--dev")[0] == 1
    code, out, _ = run(capsys, "pull")
    assert code == 0
    assert "bundle of 2026-12-13 07:00:00 EST: 2 regions, 2 sites, 3 devices, 2 circuits" in out
    assert "exa-wan-01" not in run(capsys, "list")[1]
    code, planned, _ = run(capsys, "plan")
    assert code == 0
    assert "add device exa-wan-01: 192.0.2.10; at site Example Alpha" in planned
    assert "waiting (3 not applied yet):" in planned
    code, out, _ = run(capsys, "apply", "--json")
    data = json.loads(out)["hirdir"]
    assert (code, data["applied"], data["summary"]) == (0, True, "6 add, 3 waiting")
    assert {w["kind"] for w in data["waiting"]} <= {"circuit", "device"}
    assert "source:hirdir" in run(capsys, "list")[1]
    assert "hirdir: nothing to apply" in run(capsys, "apply", "--dev")[1]
    record = read_record(root / "var/lib/vakr")
    assert (record.waiting, (record.applied_by or "").split(":")[0]) == (3, "cli")
    assert check_source().status is Status.OK
    assert "+00:00" not in check_source().summary + planned  # TIME-002


def test_e43_a_problem_in_one_half_does_not_hold_the_other(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #13: first a bad ``inventory.toml`` and a good bundle, then the other way round.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    assert run(capsys, "pull")[0] == 0
    write_inventory(root / "etc/vakr", FILE.replace("192.0.2.20", "169.254.169.254"))
    code, out, err = run(capsys, "apply", "--dev")
    assert code == 1
    assert "hirdir: applied" in out
    assert "devices[1].address: 169.254.169.254 is denied by" in err
    write_inventory(root / "etc/vakr", FILE)
    (root / "var/lib/vakr/inventory/hirdir.json").write_bytes(b"{")
    code, out, err = run(capsys, "apply", "--dev")
    assert code == 1
    assert "inventory.toml: applied" in out
    assert "run `vakr inventory pull`" in err
    listed = run(capsys, "list")[1]
    assert "edge1.example.net" in listed
    assert "exa-wan-01" in listed


def test_e43_a_missing_file_matters_only_where_it_owns_records(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #13: a mistyped path never disables the file's devices; ``--file`` asks for it alone.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    run(capsys, "pull")
    code, out, err = run(capsys, "apply", "--dev")
    assert (code, err) == (0, "")
    assert "inventory.toml" not in out
    write_inventory(root / "etc/vakr", FILE)
    code, out, _ = run(capsys, "apply", "--dev", "--file", str(root / "etc/vakr/inventory.toml"))
    assert (code, "hirdir" in out) == (0, False)
    (root / "etc/vakr/inventory.toml").unlink()
    code, out, err = run(capsys, "apply", "--dev")
    assert code == 1
    assert "not found; nothing applied" in err
    assert "hirdir: nothing to apply" in out


def test_cfg021_a_failed_pull_says_so_everywhere(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFG-021, META-017: the last good bundle stays in use, and the health check warns.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    run(capsys, "pull")
    (root / "bundle.json").write_bytes(changed("audience", "segl"))
    code, out, err = run(capsys, "pull")
    assert (code, out) == (1, "")
    assert "the pull failed: audience: is segl, not vakr" in err
    assert "the inventory stay as they are" in err
    assert json.loads(run(capsys, "pull", "--json")[1])["error"] == "audience: is segl, not vakr"
    assert check_source().status is Status.WARNING
    assert "the last pull from hirdir failed: audience" in check_source().summary
    assert "hirdir: applied" in run(capsys, "apply", "--dev")[1]
    assert check_source().status is Status.WARNING  # an apply doesn't end it, a good pull does
    folder = root / "var/lib/vakr/inventory"
    folder.chmod(0o500)
    try:
        (root / "bundle.json").write_bytes(raw(replacement()))
        code, _, err = run(capsys, "pull")
    finally:
        folder.chmod(0o750)
    assert code == 1
    assert "this node can't keep the bundle" in err
    assert run(capsys, "pull")[0] == 0
    assert check_source().status is Status.OK


def test_mpos_a_peer_refuses(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """E.43 #19: a peer gets its inventory from the primary, and says which that is.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    own = SETTINGS.format(bundle=root / "bundle.json")
    configure(root, own + '[node]\nposition = "west"\nrole = "peer"\n'
                          'primary_url = "https://east.example.net:8443"\n')  # fmt: skip
    for command in ("pull", "plan", "apply"):
        code, _, err = run(capsys, command)
        assert code == 1
        assert "east.example.net" in err
    assert not (root / "var/lib/vakr/inventory").exists()
    assert check_source().summary == "a peer gets its inventory from the primary"


@pytest.mark.parametrize(
    ("settings", "why"),
    [
        ({}, "bundle: say where the bundle is"),
        ({"bundle": "bundle.json"}, "bundle: must be an absolute path"),
        ({"bundle": "http://hirdir.example.net/x"}, "bundle: must be an https:// address"),
        ({"bundle": "https:///x"}, "bundle: must be an https:// address with a host"),
        ({"bundle": "https://[::1/x"}, "bundle: is not an address"),
        ({"bundle": "https://hirdir.example.net/é"}, "bundle: has a character that an address"),
        ({"bundle": "https://me:MARK@hirdir.example.net/"}, "must not hold a user or a password"),
        ({"bundle": "https://hirdir.example.net/x"}, "token: name the token for hirdir"),
        ({"bundle": "/x", "default_credential": "none-such"}, "no SNMP credential named"),
    ],
)
def test_e43_settings_that_do_not_fit_are_refused(
    settings: dict[str, str], why: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43: ``vakr config validate`` names the setting, and never shows a password.

    Args:
        settings: ``[inventory.source]`` without its kind.
        why: Part of the message.
        monkeypatch: Names one credential, as a file that root owns would.

    Returns:
        None

    Raises:
        None
    """
    known = (frozenset({"network-v2c"}), None)
    monkeypatch.setattr(source, "credential_names", lambda _: known)
    config = EffectiveConfig({"inventory": {"source": {"kind": "hirdir", **settings}}})
    (problem,) = source_problems(config)
    assert why in problem
    assert problem.startswith("inventory.source.")
    assert "MARK" not in problem
    assert why in str(first_problem(config))
    assert source_problems(EffectiveConfig({"inventory": {"source": settings}})) == []


def test_e43_an_address_in_capitals_is_fetched() -> None:
    """E.43: ``HTTPS://`` is an address as ``https://`` is, and never the name of a file.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert source.SourceSettings("HTTPS://hirdir.example.net/x").over_https
    assert not source.SourceSettings("/srv/https://x").over_https


def test_e43_wrong_settings_hold_back_hirdirs_half_alone(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #13: ``inventory.toml`` is still applied, and the setting is named.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    configure(root, SETTINGS.format(bundle="bundle.json"))
    write_inventory(root / "etc/vakr", FILE)
    code, out, err = run(capsys, "apply", "--dev")
    assert code == 1
    assert "inventory.toml: applied" in out
    assert "inventory.source.bundle: must be an absolute path" in err
    configure(root, "config_version = 4\n")
    code, _, err = run(capsys, "pull")
    assert (code, "no inventory source" in err) == (1, True)


def test_e43_what_the_files_half_did_is_always_said(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #13: storage fails in hirdir's half, after ``inventory.toml`` was applied.

    Args:
        root: Install root.
        capsys: Captures output.
        monkeypatch: Makes the writer fail.

    Returns:
        None

    Raises:
        None
    """
    run(capsys, "pull")
    write_inventory(root / "etc/vakr", FILE)

    def fail(*_: object) -> None:
        """Fail as a full disk does.

        Args:
            *_: Ignored.

        Returns:
            None

        Raises:
            StorageError: Always.
        """
        raise StorageError("the disk is full", retryable=False)

    monkeypatch.setattr(inventory_source, "apply_bundle", fail)
    code, out, err = run(capsys, "apply", "--dev")
    assert code == 4
    assert "inventory.toml: applied" in out
    assert err == "vakr: hirdir: the disk is full\n"


def test_e43_the_plan_says_that_the_files_changes_come_first(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #13: a device that both bring is in both halves of the plan; apply adds it once.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    run(capsys, "pull")
    write_inventory(root / "etc/vakr", FILE)
    told = "note: apply takes the changes of inventory.toml first"
    assert told in run(capsys, "plan", "--dev")[1]
    assert told not in run(capsys, "apply", "--dev")[1]
    assert told not in run(capsys, "plan", "--dev")[1]


def test_cfg021_a_token_that_is_not_there_is_a_failed_pull(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFG-021: the credentials file can't be used; the record and the health check say so.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    own = SETTINGS.format(bundle="https://hirdir.example.net/x")
    configure(root, own + 'token = "hirdir"\n')
    code, _, err = run(capsys, "pull")
    assert code == 1
    assert "the pull failed: " in err
    assert "credentials" in (read_record(root / "var/lib/vakr").error or "")
    assert check_source().status is Status.WARNING
