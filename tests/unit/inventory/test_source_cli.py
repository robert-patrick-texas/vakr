"""``vakr inventory pull``, ``match``, ``adopt``, and ``plan`` and ``apply`` with a source (E.43).

Runs the real commands against a relocated install with a SQLite database and a
bundle in a file. ``inventory.toml`` and the bundle each have a transaction of
their own, so each test of a problem looks at the other half too.

Dependencies:
    pytest; vakr.cli.main; tests.unit.inventory.source_bundles.

Example:
    $ uv run pytest tests/unit/inventory/test_source_cli.py
"""

import json
from contextlib import closing
from pathlib import Path
from uuid import uuid7

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.inventory_fixtures import SAMPLE_INVENTORY, write_inventory
from tests.unit.inventory.source_bundles import changed, raw, replacement
from tests.unit.inventory.source_cli_kit import (
    EDITED,
    FILE,
    SETTINGS,
    before_hirdir,
    configure,
    run,
)
from tests.unit.inventory.source_small import H, circuit, device, doc
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.cli import inventory_apply, inventory_match
from vakr.cli.main import main
from vakr.config.cross_checks import first_problem
from vakr.config.loader import EffectiveConfig
from vakr.domain.errors import StorageError
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.health.model import Status
from vakr.health.source_check import check_source
from vakr.inventory.source import kept
from vakr.inventory.source import settings as source
from vakr.inventory.source.kept import read_record
from vakr.inventory.source.settings import source_problems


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
    assert run(capsys, "list")[1].rstrip().endswith(" hirdir")  # a person's word for the owner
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
    before_hirdir(root, capsys, FILE)
    assert run(capsys, "pull")[0] == 0
    write_inventory(root / "etc/vakr", FILE.replace("192.0.2.20", "169.254.169.254"))
    code, out, err = run(capsys, "apply", "--dev")
    assert code == 1
    assert "hirdir: applied" in out
    assert "devices[1].address: 169.254.169.254 is denied by" in err
    write_inventory(root / "etc/vakr", EDITED)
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
    before_hirdir(root, capsys, FILE)
    write_inventory(root / "etc/vakr", EDITED)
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
    for command in ("pull", "plan", "apply", "match", "adopt"):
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
        ({"bundle": "/x", "address": "http://hirdir.example.net"}, "address: must be an https://"),
        ({"bundle": "/x", "address": "/items"}, "address: must be an https:// address with a host"),
        ({"bundle": "/x", "report_token": "t"}, "address: say where the report goes"),
        ({"bundle": "/x", "address": "https://h.example.net/?x"}, "address: must end before a ?"),
        ({"bundle": "/x", "address": "https://me:MARK@h.example.net"}, "must not hold a user or"),
        ({"bundle": "/x", "address": "https://h.example.net/#x"}, "address: must end before a ?"),
        (
            {"bundle": "/x", "apply": "auto"},
            "so list the networks that vakr may poll in security.allowed_target_cidrs",
        ),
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


def test_cfg022_auto_is_allowed_with_a_list_of_networks() -> None:
    """CFG-022, SEC-015, E.43 #15: a device that vakr has already may have a credential too.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    listed = {"inventory": {"source": {"kind": "hirdir", "bundle": "/x", "apply": "auto"}},
              "security": {"allowed_target_cidrs": ["192.0.2.0/24"]}}  # fmt: skip
    assert source_problems(EffectiveConfig(listed)) == []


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
    before_hirdir(root, capsys, FILE)
    configure(root, SETTINGS.format(bundle="bundle.json"))
    write_inventory(root / "etc/vakr", EDITED)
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
    before_hirdir(root, capsys, FILE)
    run(capsys, "pull")
    write_inventory(root / "etc/vakr", EDITED)

    def fail(*_: object, **__: object) -> None:
        """Fail as a full disk does.

        Args:
            *_: Ignored.
            **__: Ignored.

        Returns:
            None

        Raises:
            StorageError: Always.
        """
        raise StorageError("the disk is full", retryable=False)

    monkeypatch.setattr(inventory_apply, "apply_kept", fail)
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
    before_hirdir(root, capsys, FILE)
    run(capsys, "pull")
    write_inventory(root / "etc/vakr", EDITED)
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


ROUTER, SWITCH = (f"0193a8e2-6c1f-7a10-8b2c-3d4e5f00{n}" for n in ("1003", "1010"))
"""Two devices of the bundle; the file's first device has the router's address."""


def test_cfg019_match_lists_confirms_and_names_what_is_left_in_the_file(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFG-019, E.43 #10: the list, ``--all``, one key, and a record that the file declares still.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, _, err = run(capsys, "match")
    assert (code, err) == (1, "vakr: no bundle yet; run `vakr inventory pull`\n")
    before_hirdir(root, capsys, SAMPLE_INVENTORY)
    run(capsys, "pull")
    code, out, _ = run(capsys, "match")
    assert (code, out.splitlines()) == (0, [
        "to confirm (1):",
        "  device exa-wan-01 is vakr's 'edge1.example.net'? The same address",
        "      name: edge1.example.net -> exa-wan-01",
        "      site: dal1 (DAL1) -> Example Alpha (exa)",
        f"      vakr inventory match {ROUTER}",
        "  if the two are not the same: vakr inventory match --new HID",
    ])  # fmt: skip
    data = json.loads(run(capsys, "match", "--json")[1])
    assert [(p["hid"], p["sure"]) for p in data["proposals"]] == [(ROUTER, False)]
    assert data["choices"] == []
    code, out, _ = run(capsys, "match", "--all")
    assert (code, out.startswith("no match is sure enough for --all")) == (0, True)
    code, out, _ = run(capsys, "match", ROUTER)
    assert code == 0
    assert out.splitlines() == [
        "matched device 'edge1.example.net': exa-wan-01 in hirdir",
        "take these entries out of inventory.toml, and the [[interface_annotations]] of a device "
        "too: device 'edge1.example.net'",
        "see what hirdir would change: vakr inventory plan",
    ]  # fmt: skip
    assert run(capsys, "match")[1] == "no match to confirm\n"
    code, out, err = run(capsys, "apply", "--dev")  # the file waits, and hirdir's half does not
    assert code == 1
    assert "remove the entry from the file" in err
    assert "update device exa-wan-01: name: edge1.example.net -> exa-wan-01" in out
    devices = json.loads(run(capsys, "list", "--json")[1])["devices"]
    assert {d["name"]: d["managed_by"] for d in devices}["exa-wan-01"] == "file:source:hirdir"


def test_e43_match_pairs_by_hand_and_takes_one_for_new(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #10: ``HID NAME`` and ``--new``; the answer is kept until an apply has added it.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    before_hirdir(root, capsys, SAMPLE_INVENTORY)
    (root / "etc/vakr/inventory.toml").unlink()
    run(capsys, "pull")
    assert run(capsys, "match", ROUTER, "--all")[0] == 2
    code, _, err = run(capsys, "match", SWITCH, "sw9")
    assert (code, "vakr has no device 'sw9'" in err) == (1, True)
    code, out, _ = run(capsys, "match", SWITCH, "sw1.example.net")
    assert (code, "matched device 'sw1.example.net': exa-sw-01 in hirdir" in out) == (0, True)
    code, _, err = run(capsys, "match", "--new", SWITCH)
    assert (code, "is vakr's device 'sw1.example.net' already" in err) == (1, True)
    code, out, _ = run(capsys, "match", "--new", ROUTER)
    assert code == 0
    assert f"device {ROUTER} is new: `vakr inventory apply` adds it, but it waits: " in out
    assert "vakr's own device 'edge1.example.net' has the address '192.0.2.10'" in out
    assert "hirdir knows it by the ID" not in out
    assert read_record(root / "var/lib/vakr").fresh == (ROUTER,)
    assert run(capsys, "match")[1] == "no match to confirm\n"
    assert run(capsys, "match", ROUTER, "edge1.example.net")[0] == 0
    run(capsys, "apply", "--dev")
    bravo = "0193a8e2-6c1f-7a10-8b2c-3d4e5f000011"
    assert read_record(root / "var/lib/vakr").fresh == (ROUTER,)  # used up, and harmless
    code, out, _ = run(capsys, "match", "--undo", SWITCH)
    assert (code, out.splitlines()) == (0, [
        "device 'exa-sw-01' is vakr's own again, as it is now, without a key in hirdir",
        "see what is open now: vakr inventory match"])  # fmt: skip
    code, _, err = run(capsys, "match", "--undo", SWITCH)
    assert (code, err) == (1, f"vakr: no record of vakr's has the key {SWITCH}\n")
    assert run(capsys, "match", "--new", SWITCH)[0] == 0
    assert read_record(root / "var/lib/vakr").fresh == (SWITCH,)  # the first one has its record
    assert run(capsys, "match", "--undo", "x")[0] == 1
    assert run(capsys, "match", SWITCH, "exa-sw-01")[0] == 0
    assert run(capsys, "match", "--undo", SWITCH)[0] == 0
    assert read_record(root / "var/lib/vakr").fresh == ()  # it is asked about again
    code, _, err = run(capsys, "match", "--new", bravo)  # it is there since the apply
    assert (code, "is vakr's site 'Example Bravo' already" in err) == (1, True)


def test_cfg024_adopt_waits_until_hirdir_is_not_the_source(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFG-024, E.43 #33: refused while the settings name hirdir; then every record is vakr's.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    run(capsys, "pull")
    run(capsys, "apply", "--dev")
    code, _, err = run(capsys, "adopt")
    assert (code, "take [inventory.source] out of config.toml first" in err) == (1, True)
    configure(root, "config_version = 4\n")
    code, out, _ = run(capsys, "adopt")
    assert (code, out) == (0, "vakr manages 2 regions, 2 sites, 2 devices again; "
                              "each device keeps its state\n")  # fmt: skip
    assert "source:hirdir" not in run(capsys, "list")[1]
    assert json.loads(run(capsys, "adopt", "--json")[1]) == {"adopted": {}}
    assert run(capsys, "adopt")[1] == "nothing in vakr belongs to hirdir\n"
    configure(root, SETTINGS.format(bundle=root / "bundle.json"))
    code, out, _ = run(capsys, "plan")
    line = "update device exa-wan-01: hirdir's state: none -> enabled; managed by: vakr -> hirdir"
    assert (code, line in out) == (0, True)
    assert run(capsys, "match")[1] == "no match to confirm\n"


def test_e43_a_match_says_why_it_cannot_be_kept_or_worked_out(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #10: too many answers, a full disk, and a kept bundle that is damaged.

    Args:
        root: Install root.
        capsys: Captures output.
        monkeypatch: Lowers the bound, and breaks the writing.

    Returns:
        None

    Raises:
        None
    """
    run(capsys, "pull")
    monkeypatch.setattr(kept, "MAX_FRESH", 1)
    assert run(capsys, "match", "--new", ROUTER)[0] == 0
    code, _, err = run(capsys, "match", "--new", SWITCH)
    assert (code, err) == (1, "vakr: 1 new records wait already; run `vakr inventory apply` "
                              "first\n")  # fmt: skip
    monkeypatch.setattr(kept, "MAX_FRESH", 9)

    def full(*_args: object, **_changes: object) -> None:
        """Fail as a full disk does.

        Args:
            *_args: Ignored.
            **_changes: Ignored.

        Returns:
            None

        Raises:
            OSError: Always.
        """
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(inventory_match, "keep_fresh", full)
    code, _, err = run(capsys, "match", "--new", SWITCH)
    assert (code, err) == (1, "vakr: this node can't keep the answer: No space left on device\n")
    (root / "var/lib/vakr/inventory/hirdir.json").write_bytes(b"{")
    code, _, err = run(capsys, "match")
    assert (code, "run `vakr inventory pull`" in err) == (1, True)


def test_e43_only_keys_and_not_too_many_are_read_from_the_record(tmp_path: Path) -> None:
    """E.43 #10: somebody may have changed the file that keeps what a person called new.

    Args:
        tmp_path: The state directory.

    Returns:
        None

    Raises:
        None
    """
    folder = tmp_path / kept.FOLDER
    folder.mkdir()
    record = folder / kept.RECORD_FILE
    record.write_text(json.dumps({"fresh": [ROUTER, 7, None, *["x"] * 2_000]}))
    assert read_record(tmp_path).fresh == (ROUTER, *["x"] * (kept.MAX_FRESH - 1))
    record.write_text(json.dumps({"fresh": "x"}))
    assert read_record(tmp_path).fresh == ()


def test_sec015_a_name_from_hirdir_cannot_steer_a_terminal_in_a_match(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """SEC-015, E.43 #7, #10: in the list, after a match, and for a new one that has an ID.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    before_hirdir(root, capsys, SAMPLE_INVENTORY)
    devices = json.loads(run(capsys, "list", "--json")[1])["devices"]
    known = next(d["id"] for d in devices if d["name"] == "edge1.example.net")
    bundle = replacement()
    router = next(d for d in bundle["devices"] if d["id"] == ROUTER)
    router["name"] = "exa\x1b[2J"
    router["registrations"] = [{"system": "vakr", "status": "registered", "id": known}]
    (root / "bundle.json").write_bytes(raw(bundle))
    run(capsys, "pull")
    listed, new = run(capsys, "match")[1], run(capsys, "match", "--new", ROUTER)[1]
    assert "device exa?[2J is vakr's 'edge1.example.net'? The same ID" in listed
    assert "hirdir knows it by the ID of vakr's 'edge1.example.net': correct that there" in new
    made = run(capsys, "match", ROUTER, "edge1.example.net")[1]
    assert "matched device 'edge1.example.net': exa?[2J in hirdir" in made
    assert "\x1b" not in listed + new + made


def test_e43_the_commands_add_nothing_beside_hirdir_and_link_to_it(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #16, #23, META-020: each real command reads the source from the configuration.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    configure(root, SETTINGS.format(bundle=root / "bundle.json")
              + 'address = "https://hirdir.example.net"\n')  # fmt: skip
    (root / "bulk.csv").write_text("name,address\nr9,192.0.2.99\n")
    write_inventory(root / "etc/vakr", FILE)
    for command in (("apply",), ("plan",), ("validate",), ("import", str(root / "bulk.csv"))):
        code, _, err = run(capsys, *command, "--dev")
        assert (code, "hirdir adds the devices: tick vakr's box" in err) == (1, True), command
    assert main(["device", "add", "r9", "192.0.2.99", "--dev"]) == 1
    assert "hirdir adds the devices: tick vakr's box" in capsys.readouterr().err
    (root / "etc/vakr/inventory.toml").unlink()
    run(capsys, "pull")
    assert run(capsys, "apply")[0] == 0
    with (
        closing(SqliteMetadataStore(root / "var/lib/vakr" / METADATA_FILE)) as store,
        sqlite_uow_factory(store)() as uow,
    ):
        router = uow.devices.get_by_name("exa-wan-01")
        assert router is not None
        theirs = InterfaceAnnotation(is_wan_circuit=True, circuit_hid=uuid7())
        uow.interfaces.add(samples.interface(router.id, "Gi0/0/9", annotation=theirs))
        uow.commit()
    for command, page in (
        (("device", "set", "exa-wan-01", "--name", "x", "--dev"), f"items/{router.hid}"),
        (("device", "remove", "exa-wan-01"), f"items/{router.hid}"),
        (("interface", "annotate", "exa-wan-01", "Gi0/0/9", "--carrier", "x"),
         f"circuits/{theirs.circuit_hid}"),
    ):  # fmt: skip
        assert main([*command]) == 1
        assert f"there, at https://hirdir.example.net/{page} " in capsys.readouterr().err


def test_e43_undo_says_that_a_circuit_comes_back(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #10, #28: after an apply the values agree, so the next apply takes the circuit again.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    bundle = doc(devices=[device(1, "r1", "192.0.2.1")], circuits=[circuit(5, (1, "Gi0/0/1"))])
    (root / "bundle.json").write_bytes(raw(doc(devices=[device(1, "r1", "192.0.2.1")])))
    run(capsys, "pull")
    run(capsys, "apply")
    with (
        closing(SqliteMetadataStore(root / "var/lib/vakr" / METADATA_FILE)) as store,
        sqlite_uow_factory(store)() as uow,
    ):
        router = uow.devices.get_by_name("r1")
        assert router is not None
        typed = InterfaceAnnotation(is_wan_circuit=True, carrier="Typed by hand")
        uow.interfaces.add(samples.interface(router.id, "Gi0/0/1", annotation=typed))
        uow.commit()
    (root / "bundle.json").write_bytes(raw(bundle))
    run(capsys, "pull")
    back = "so the next apply takes it back; to keep it, change a value in vakr"
    assert run(capsys, "match", H(5))[0] == 0
    assert back not in run(capsys, "match", "--undo", H(5))[1]  # the values still differ
    assert run(capsys, "match", H(5))[0] == 0
    assert run(capsys, "apply")[0] == 0
    code, out, _ = run(capsys, "match", "--undo", H(5))
    assert (code, back in out) == (0, True)
    assert main(["interface", "annotate", "r1", "Gi0/0/1", "--carrier", "Typed again"]) == 0
    capsys.readouterr()
    assert f"vakr inventory match {H(5)}" in run(capsys, "match")[1]  # and now it waits
