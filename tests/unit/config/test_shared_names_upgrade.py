"""Configuration migration 2 to 3: ADR-037's shared names, in files of the release before them.

``config.toml``, ``inventory.toml``, and ``policies.toml`` hold what that
release's template and guides showed, with the old names. One ``vakr config
upgrade`` takes them to the names of this release, and the collector starts
on the old rules even before it (CFGM-007, E.41 decisions 1 and 2).

Dependencies:
    pytest; vakr.cli.main; the collector's own loading of the rules.

Example:
    $ uv run pytest tests/unit/config/test_shared_names_upgrade.py
"""

import pytest

from tests.contract.contracted_rates import ABOVE_THE_BOUND, ROUNDED
from vakr.app.collector.inventory_service import read_policy
from vakr.cli.main import main
from vakr.config import project
from vakr.credentials import CredentialSummary
from vakr.domain.enums import SnmpVersion
from vakr.domain.renamed_keys import RENAMED
from vakr.inventory import settings
from vakr.inventory.files import read_inventory
from vakr.inventory.parse_annotations import ANNOTATION_KEYS
from vakr.inventory.parse_devices import DEVICE_KEYS
from vakr.inventory.parse_sites import SITE_KEYS
from vakr.paths import InstallPaths
from vakr.policy.facts import MatchField
from vakr.policy.rules_parse import RULE_KEYS, SHORTHANDS

CONFIG = """\
# vakr operator configuration.
config_version = 2  # maintained by `vakr config upgrade`; do not edit (CFGM-002)

[time]
timezone = "Europe/Berlin"  # the master time zone keeps its name
"""

INVENTORY = """\
# Sites are optional. A device may also name a site created in the UI.
[[sites]]
name = "dal1"                 # required, unique
code = "DAL1"                 # default: the name in upper case
region = "US-South"
timezone = "America/Chicago"  # IANA name
description = "Dallas primary data center"

[[devices]]
name = "edge1.example.net"    # required, unique; the display name
address = "192.0.2.10"
site = "dal1"
credential = "network-v2c"    # a NAME, never the community
tags = ["edge", "wan"]

# Annotations describe what an interface is for (META-007, META-011).
[[interface_annotations]]
device = "edge1.example.net"  # required: a [[devices]] entry in this file
ifname = "Gi0/0/0"
wan_circuit = true
# As on the carrier's invoice
provider = "Example Carrier"
circuit_id = "CKT-0001"       # ask the NOC
contracted_bps = 100000000

[[interface_annotations]]
device = "edge1.example.net"
ifname = "Gi0/0/1"
comment = "provider = none"
"""

POLICIES = """\
# WAN circuits of one carrier are polled faster.
[[interface_policy.rules]]
name = "carrier-fast-poll"
# Any of its names
match.provider = ["Example Carrier", "Example*"]  # trial until June
match.circuit_id = ["CKT-*"]
settings.polling_interval = "30s"

[[interface_policy.rules]]
name = "lab-circuits"
match = { provider = ["Lab ISP"], ifname = ["Gi*"] }
action = "exclude"

# The short form
[[interface_policy.rules]]
name = "spare-circuits"
exclude_circuit_id_patterns = ["SPARE-*"]  # ordered, not lit

[[interface_policy.rules]]
name = "backup-carrier"
include_provider_patterns = ["Backup ISP"]
"""

NEW_NAMES = (
    ("\ntimezone =", "\ntime_zone ="),
    ("\nprovider =", "\ncarrier ="),
    ("\ncircuit_id =", "\ncarrier_circuit_id ="),
    ("\ncontracted_bps = 100000000\n", "\ndown_mbps = 100.0\nup_mbps = 100.0\n"),
    ("match.provider", "match.carrier"),
    ("match.circuit_id", "match.carrier_circuit_id"),
    ("{ provider", "{ carrier"),
    ("\nexclude_circuit_id_patterns", "\nexclude_carrier_circuit_id_patterns"),
    ("\ninclude_provider_patterns", "\ninclude_carrier_patterns"),
)


def _renamed(text: str) -> str:
    """Write an old file as this release would.

    Args:
        text: The old text, which states no version.

    Returns:
        str: The new text.

    Raises:
        None
    """
    for old, new in NEW_NAMES:
        text = text.replace(old, new)
    return f"config_version = 5\n\n{text}"


def test_files_of_the_previous_release_upgrade_in_one_run(
    root: InstallPaths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T06, E.41: every file gets the new names, and every reader says the same as before.

    Args:
        root: Relocated installation.
        monkeypatch: Names the credential that the inventory uses.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    found = (CredentialSummary("network-v2c", "snmp", SnmpVersion.V2C),), None
    monkeypatch.setattr(settings, "credential_summaries", lambda *_a, **_k: found)
    files = {"config.toml": CONFIG, "inventory.toml": INVENTORY, "policies.toml": POLICIES}
    paths = {name: root.config_dir / name for name in files}
    for name, text in files.items():
        paths[name].write_text(text)

    def read() -> list[object]:
        """Read the files as the collector and the commands do.

        Args:
            None

        Returns:
            list[object]: The rules, the entries, and what each command printed.

        Raises:
            None
        """
        said = []
        for argv in (("config", "validate"), ("inventory", "validate"), ("inventory", "plan"),
                     ("policy", "validate", str(paths["policies.toml"]))):  # fmt: skip
            assert main(list(argv)) == 0, capsys.readouterr().err
            lines = capsys.readouterr().out.splitlines()
            said.append([line for line in lines if "run `vakr config upgrade`" not in line])
        return [read_policy(root.config_dir)[0], read_inventory(paths["inventory.toml"]), *said]

    before = read()
    assert {name: path.read_text() for name, path in paths.items()} == files
    assert main(["config", "upgrade"]) == 0
    assert "upgraded 3 file(s) to config_version 5" in capsys.readouterr().out
    assert paths["config.toml"].read_text() == CONFIG.replace("= 2 ", "= 5 ")
    regions = '[[regions]]\nname = "US-South"\n\n'
    assert paths["inventory.toml"].read_text() == _renamed(regions + INVENTORY)
    assert paths["policies.toml"].read_text() == _renamed(POLICIES)
    assert read() == before
    assert main(["config", "upgrade"]) == 0
    assert "already at config_version 5" in capsys.readouterr().out


def test_e41_an_old_region_with_the_separator_is_advice_not_a_problem(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.41 #6: validate and the upgrade warn about ``>`` in a name, and both succeed.

    Args:
        root: Relocated installation.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / "inventory.toml"
    path.write_text('[[sites]]\nname = "dal1"\nregion = "US > South"\n')
    warning = "warning: inventory.toml: regions[0].name: must not contain '>'"
    checked = "note: regions and sites are checked by `vakr inventory validate`, which reads the"
    for command in (["validate"], ["upgrade", "--dry-run"], ["upgrade"], ["validate"]):
        assert main(["config", *command]) == 0
        lines = capsys.readouterr().out.splitlines()
        (line,) = [x for x in lines if x.startswith("warning:")]
        assert any(x.startswith(checked) for x in lines) == (command == ["validate"])
        assert line.startswith(warning)
        assert "unless it is stored" in line
    assert '[[regions]]\nname = "US > South"\n' in path.read_text()


@pytest.mark.parametrize(
    ("rule", "refusal"),
    [
        ('match.provider = ["x"]', "match.provider: unknown key; it is now carrier"),
        ('match.circuit_id = ["x"]', "match.circuit_id: unknown key; it is now carrier_circuit_id"),
        *(
            (f'{word}_{old}_patterns = ["x"]',
             f"{word}_{old}_patterns: unknown key; it is now {word}_{new}_patterns")
            for word in ("include", "exclude")
            for old, new in (("provider", "carrier"), ("circuit_id", "carrier_circuit_id"))
        ),
    ],
)  # fmt: skip
def test_a_file_at_version_three_may_not_use_an_old_name(
    root: InstallPaths, capsys: pytest.CaptureFixture[str], rule: str, refusal: str
) -> None:
    """E.41 decision 1: only an older file is converted; a current one is refused by name.

    Args:
        root: Relocated installation.
        capsys: Captures output.
        rule: A line with an old name.
        refusal: What ``vakr policy validate`` says about it.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / "policies.toml"
    text = f'[[interface_policy.rules]]\nname = "old"\n{rule}\naction = "exclude"\n'
    path.write_text(f"config_version = 3\n{text}")
    assert main(["policy", "validate", str(path)]) == 1
    assert f"{path}:4: interface_policy.rules[0].{refusal}\n" in capsys.readouterr().err  # E.50


def _old_keys() -> dict[str, tuple[str, ...]]:
    """List every key that the renames reach, from the parsers' own key tables.

    A shorthand key holds a match field's name, so it is renamed with the field.

    Args:
        None

    Returns:
        dict[str, tuple[str, ...]]: The old path of each key to the new ones.

    Raises:
        None
    """
    fields = {
        "sites[].": {key: key for key in SITE_KEYS},
        "devices[].": {key: key for key in DEVICE_KEYS},
        "interface_annotations[].": {key: key for key in ANNOTATION_KEYS},
        "interface_policy.rules[].match.": {field.value: field.value for field in MatchField},
        "interface_policy.rules[].": {key: key for key in RULE_KEYS}
        | {key: field.value for key, (_, field) in SHORTHANDS.items()},
    }
    before = {
        "time_zone": "timezone",
        "carrier": "provider",
        "carrier_circuit_id": "circuit_id",
        "down_mbps": "contracted_bps",  # one rate became two
        "up_mbps": "contracted_bps",
    }
    found: dict[str, tuple[str, ...]] = {}
    for table, keys in fields.items():
        for key, field in sorted(keys.items()):
            if field in before:
                old = f"{table}{key.replace(field, before[field])}"
                found[old] = (*found.get(old, ()), f"{table}{key}")
    return found


def test_the_migrations_and_the_messages_hold_every_rename() -> None:
    """E.41 decision 1: the migration and the refusals rename the same keys, and miss none.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    migrated = {
        operation.params["from"]: tuple(operation.params.get("into", [operation.params.get("to")]))
        for migration in project.migrations()
        for operation in migration.operations
        if operation.op in {"rename", "split"} and "[]" in operation.params["from"]
    }
    assert migrated == _old_keys()
    leaves = {
        old.rpartition(".")[2]: tuple(path.rpartition(".")[2] for path in new)
        for old, new in _old_keys().items()
    }
    assert leaves == RENAMED


def _circuits(*rates: int) -> str:
    """Write an old ``inventory.toml`` with one circuit for each contracted rate.

    Args:
        *rates: Contracted rates in bit/s.

    Returns:
        str: The file.

    Raises:
        None
    """
    device = '[[devices]]\nname = "r1"\naddress = "192.0.2.1"\n'
    return device + "".join(
        f'[[interface_annotations]]\ndevice = "r1"\nifname = "Gi0/{n}"\ncontracted_bps = {rate}\n'
        for n, rate in enumerate(rates)
    )


def test_a_contracted_rate_rounds_in_a_file_as_it_does_in_storage(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.41 #17, CFGM-T06: both migrations round alike, so ``apply`` finds no change nobody made.

    Args:
        root: Relocated installation.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / "inventory.toml"
    path.write_text(_circuits(*ROUNDED))
    in_memory = read_inventory(path)
    assert in_memory is not None
    assert [(a.down_bps, a.up_bps) for a in in_memory.annotations] == [
        (rate, rate) for rate in ROUNDED.values()
    ]
    assert main(["config", "upgrade"]) == 0, capsys.readouterr().err
    assert "contracted_bps" not in path.read_text()
    assert read_inventory(path) == in_memory


@pytest.mark.parametrize("version", ["", "config_version = 3\n"], ids=["no version", "version 3"])
def test_a_rate_already_in_mbps_is_never_scaled(root: InstallPaths, version: str) -> None:
    """E.41 #17: a file with no version counts as version 1, yet its ``down_mbps`` is Mb/s.

    Args:
        root: Relocated installation.
        version: The file's version line, if any.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / "inventory.toml"
    path.write_text(version + _circuits(0).replace("contracted_bps = 0", "down_mbps = 100"))
    found = read_inventory(path)
    assert found is not None
    (entry,) = found.annotations
    assert (entry.down_bps, entry.up_bps) == (100_000_000, 100_000_000)  # E.41 #18: 4 to 5
    assert main(["config", "upgrade"]) == 0
    assert "\ndown_mbps = 100\n" in path.read_text()


@pytest.mark.parametrize("rate", ABOVE_THE_BOUND)
def test_a_contracted_rate_above_the_bound_stops_the_file_upgrade(
    root: InstallPaths, capsys: pytest.CaptureFixture[str], rate: int
) -> None:
    """E.41 #17, CFGM-003: it can only be a typing error, so it is named and nothing is written.

    Args:
        root: Relocated installation.
        capsys: Captures output.
        rate: A contracted rate above 10 Tb/s.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / "inventory.toml"
    path.write_text(_circuits(10**8, rate))
    assert main(["config", "upgrade"]) != 0
    bounds = "must be from 0.01 to 10,000,000 Mb/s; its old name is contracted_bps"
    assert capsys.readouterr().err.splitlines()[:2] == [
        f"{path}:11: interface_annotations[1].{key}: {bounds}" for key in ("down_mbps", "up_mbps")
    ]
    assert path.read_text() == _circuits(10**8, rate)


@pytest.mark.parametrize(
    ("rule", "problem"),
    [
        ("match.provider = []",
         "match.carrier: expected 1 to 256 patterns; its old name is provider"),
        ('match = { ifname = ["Gi*"], carrier = [3] }',
         "match.carrier[0]: expected a pattern string"),
        ("match.carrier = []", "match.carrier: expected 1 to 256 patterns"),
        ("match.ifname = []", "match.ifname: expected 1 to 256 patterns"),
    ],
    ids=["old", "new-inline", "new", "same"],
)  # fmt: skip
def test_a_refused_upgrade_names_the_line_and_the_key_that_the_file_has(
    root: InstallPaths, capsys: pytest.CaptureFixture[str], rule: str, problem: str
) -> None:
    """CFGM-003, CFGM-006: the check runs on the migrated file, so its names may be new ones.

    Args:
        root: Relocated installation.
        capsys: Captures output.
        rule: The line at fault, in a file that states no version.
        problem: What the upgrade says about it.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / "policies.toml"
    path.write_text(f'[[interface_policy.rules]]\nname = "a"\naction = "exclude"\n{rule}\n')
    assert main(["config", "upgrade"]) == 78
    (line, _) = capsys.readouterr().err.splitlines()
    assert line == f"{path}:4: interface_policy.rules[0].{problem}"


@pytest.mark.parametrize(("device", "noted"), [('site = "dal1"\n', True), ("", False)])
def test_conf009_a_file_whose_devices_name_a_site_gets_the_note(
    root: InstallPaths, capsys: pytest.CaptureFixture[str], device: str, noted: bool
) -> None:
    """CONF-009: ``config validate`` says what it leaves out, with no site or region declared too.

    Args:
        root: Relocated installation.
        capsys: Captures output.
        device: More of the device's table.
        noted: Whether the note belongs there.

    Returns:
        None

    Raises:
        None
    """
    (root.config_dir / "inventory.toml").write_text(
        'config_version = 3\n[[devices]]\nname = "r1"\naddress = "192.0.2.1"\n'
        f'reachability = "icmp_only"\n{device}'
    )
    assert main(["config", "validate"]) == 0
    assert ("note: regions and sites are checked by" in capsys.readouterr().out) == noted
