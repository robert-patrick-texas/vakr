"""CFGM-007: ``inventory.toml`` and ``policies.toml`` share ``config_version`` and its migrations.

The packaged migrations may hold none for records, so ``next_version`` adds
one made here: the old inventory's ``notes``, ``ip``, and ``capacity_mbps``
become ``description``, ``address``, and ``capacity_override_bps``, and the
old rules' ``match.port_label`` becomes ``match.ifalias``. The commands
run against a relocated install, as an operator and ``vakr self-update``
run them.

Dependencies:
    pytest; vakr.cli.main; vakr.config.project, whose chain is extended;
    the collector's own loading of the rules.

Example:
    $ uv run pytest tests/unit/config/test_record_files.py
"""

import re
import stat
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from vakr.app.collector.inventory_service import load_policy
from vakr.cli.main import main
from vakr.config import project
from vakr.config.records import MAX_FILE_BYTES
from vakr.inventory import settings as inventory
from vakr.lifecycle.configmerge import Catalog, parse_migrations
from vakr.paths import InstallPaths
from vakr.policy import files as policies
from vakr.policy.errors import PolicyError, PolicyIssue

CHAIN = """
[[migrations]]
from = {now}
to = {next}
description = "Records get clearer names"
operations = [
    {{ op = "rename", from = "sites[].notes", to = "sites[].description" }},
    {{ op = "rename", from = "devices[].ip", to = "devices[].address" }},
    {{ op = "rename", from = "interface_annotations[].capacity_mbps", to = "interface_annotations[].capacity_override_bps" }},
    {{ op = "scale", key = "interface_annotations[].capacity_override_bps", factor = 1_000_000 }},
    {{ op = "rename", from = "interface_policy.rules[].match.port_label", to = "interface_policy.rules[].match.ifalias" }},
]
"""  # noqa: E501 - one operation to a line, as in the packaged file

OLD_INVENTORY = """\
# Kept in version control; see the runbook.
[[sites]]
name = "dal1"
notes = "Primary"  # since 2019

# The WAN edge
[[devices]]
name = "edge1.example.net"
ip = "192.0.2.10"  # loopback 0
site = "dal1"
reachability = "icmp_only"

[[interface_annotations]]
device = "edge1.example.net"
ifname = "Gi0/0/0"
# What the carrier delivers
capacity_mbps = 100  # per contract
"""


OLD_POLICIES = """\
# Rules for the access layer
[[interface_policy.rules]]
name = "user-ports"
# The wording the port team uses
match.port_label = ["user port"]  # any case
match.iftype = ["6"]
action = "exclude"

[[interface_policy.rules]]
name = "spares"
match = { ifname = ["Gi*"], port_label = ["spare"] }  # on one line
action = "exclude"

[[interface_policy.rules]]
name = "loopbacks"
exclude_ifname_patterns = ["Loopback*"]
"""

FACTS = """\
[[interfaces]]
device = { name = "sw1.example.net" }
interface = { ifindex = 1, ifname = "Gi1/0/1", ifalias = "User port", iftype = 6 }
"""


@pytest.fixture
def next_version(monkeypatch: pytest.MonkeyPatch) -> int:
    """Extend the packaged chain by the migration above.

    Args:
        monkeypatch: Replaces the catalog's version and the chain.

    Returns:
        int: The new current ``config_version``.

    Raises:
        None
    """
    catalog, chain = project.catalog(), project.migrations()
    now, after = catalog.config_version, catalog.config_version + 1
    extended = (*chain, *parse_migrations(CHAIN.format(now=now, next=after), after))
    monkeypatch.setattr(project, "catalog", lambda: Catalog(after, catalog.options))
    monkeypatch.setattr(project, "migrations", lambda: extended)
    return after


def _files(root: InstallPaths) -> dict[str, bytes]:
    """Capture every file of the relocated install.

    Args:
        root: The install.

    Returns:
        dict[str, bytes]: Path to content.

    Raises:
        None
    """
    tops = (root.config_dir, root.state_dir)
    return {str(p): p.read_bytes() for top in tops for p in top.rglob("*") if p.is_file()}


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    """Run ``vakr`` and return its exit status and output.

    Args:
        capsys: Captures output.
        *argv: Arguments.

    Returns:
        tuple[int, str]: Exit status, and stdout then stderr.

    Raises:
        None
    """
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _readings(capsys: pytest.CaptureFixture[str], path: Path) -> list[tuple[int, str]]:
    """Run every command that reads the inventory file.

    Args:
        capsys: Captures output.
        path: The inventory file.

    Returns:
        list[tuple[int, str]]: Exit status and output of each.

    Raises:
        None
    """
    return [
        _run(capsys, "inventory", "validate", "--dev"),
        _run(capsys, "inventory", "plan", "--dev", "--json"),
        _run(capsys, "inventory", "import", str(path), "--dev"),
    ]


def test_cfgm_t06_an_old_inventory_reads_the_same_before_and_after_the_upgrade(
    root: InstallPaths, next_version: int, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T06: read in memory, then rewritten once with its comments, a backup, and a diff.

    Args:
        root: Relocated installation.
        next_version: The extended chain's version.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / "inventory.toml"
    path.write_text(OLD_INVENTORY)
    path.chmod(0o640)
    untouched = _files(root)
    before = _readings(capsys, path)
    assert [code for code, _ in before] == [0, 0, 0]
    assert "192.0.2.10" in before[1][1]
    assert _run(capsys, "config", "validate")[0] == 0
    assert _files(root) == untouched  # reading writes nothing
    code, out = _run(capsys, "config", "upgrade")
    assert code == 0
    assert f"upgraded 2 file(s) to config_version {next_version}" in out
    assert '-ip = "192.0.2.10"  # loopback 0\n+address = "192.0.2.10"  # loopback 0\n' in out
    expected = OLD_INVENTORY.replace("notes =", "description =").replace("ip =", "address =")
    expected = expected.replace("capacity_mbps = 100 ", "capacity_override_bps = 100000000 ")
    assert path.read_text() == f"config_version = {next_version}\n\n{expected}"
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    (backup,) = (root.state_dir / "config-backups").iterdir()
    assert (backup / "inventory.toml").read_text() == OLD_INVENTORY
    assert (backup / "config.toml").exists()
    assert _readings(capsys, path) == before
    upgraded = _files(root)
    code, out = _run(capsys, "config", "upgrade")
    assert (code, f"already at config_version {next_version}" in out) == (0, True)
    assert _files(root) == upgraded  # a second run changes nothing


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ('notes = "Primary"', 'notes = "a"\ndescription = "b"',
         "sites[0]: cannot move notes: description is already set; keep one of them"),
        ("capacity_mbps = 100", 'capacity_mbps = "100"',
         "interface_annotations[0]: capacity_override_bps: expected a number to scale"),
        ('site = "dal1"', 'colour = "red"', "devices[0].colour: unknown key"),
        ('device = "edge1.example.net"', 'device = "edge2.example.net"',
         "interface_annotations[0].device: no [[devices]] entry named 'edge2.example.net'"),
        ("[[sites]]", "[[sites]", "inventory.toml:2: invalid TOML"),
    ],
)  # fmt: skip
def test_cfgm_t07_a_failed_inventory_leaves_every_file_byte_identical(
    root: InstallPaths, next_version: int, capsys: pytest.CaptureFixture[str],
    old: str, new: str, expected: str,
) -> None:  # fmt: skip
    """CFGM-T07: a failed migration or inventory check stops ``config.toml``'s upgrade too.

    Args:
        root: Relocated installation, whose ``config.toml`` is out of date.
        next_version: The extended chain's version.
        capsys: Captures output.
        old: Text of the old file to replace.
        new: What makes it fail.
        expected: What the operator must read.

    Returns:
        None

    Raises:
        None
    """
    (root.config_dir / "inventory.toml").write_text(OLD_INVENTORY.replace(old, new))
    before = _files(root)
    code, out = _run(capsys, "config", "upgrade")
    assert code == 1
    assert expected in out
    assert "config upgrade refused, operator files unchanged" in out
    assert _files(root) == before
    assert next_version == project.catalog().config_version


def test_cfgm_t07_the_migrated_inventory_must_stay_within_the_size_bound(
    root: InstallPaths, next_version: int, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T07, E.26: longer key names may not make a file that no command reads any more.

    Args:
        root: Relocated installation.
        next_version: The extended chain's version.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / "inventory.toml"
    path.write_text(OLD_INVENTORY + "#" * (MAX_FILE_BYTES - len(OLD_INVENTORY)))
    before = _files(root)
    code, out = _run(capsys, "config", "upgrade")
    assert (code, f"{path}: larger than {MAX_FILE_BYTES} bytes" in out) == (1, True)
    path.write_bytes(b"#" * (MAX_FILE_BYTES + 1))
    assert _run(capsys, "config", "upgrade")[0] == 1
    path.write_bytes(before[str(path)])
    assert _files(root) == before
    assert next_version


def test_cfgm_t06_old_policies_read_the_same_before_and_after_the_upgrade(
    root: InstallPaths, next_version: int, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T06: the collector and ``vakr policy`` take old rules, so an update never stops them.

    Args:
        root: Relocated installation.
        next_version: The extended chain's version.
        tmp_path: Holds the facts file.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    path, facts = root.config_dir / "policies.toml", tmp_path / "facts.toml"
    path.write_text(OLD_POLICIES)
    facts.write_text(FACTS)
    before = load_policy(root.config_dir)
    assert [rule.name for rule in before.rules] == ["user-ports", "spares", "loopbacks"]
    reads = (
        ("policy", "validate", str(path)),
        ("policy", "explain", "--facts", str(facts)),
    )
    said = [_run(capsys, *argv) for argv in reads]
    assert [code for code, _ in said] == [0, 0]
    assert "user-ports" in said[1][1]
    assert path.read_text() == OLD_POLICIES  # reading writes nothing
    code, out = _run(capsys, "config", "upgrade")
    assert code == 0
    assert f"upgraded 2 file(s) to config_version {next_version}" in out
    expected = OLD_POLICIES.replace("port_label", "ifalias")
    assert path.read_text() == f"config_version = {next_version}\n\n{expected}"
    assert load_policy(root.config_dir) == before
    assert [_run(capsys, *argv) for argv in reads] == said


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ('match.iftype = ["6"]', 'match.ifalias = ["x"]',
         "interface_policy.rules[0]: cannot move match.port_label: match.ifalias is already set"),
        ('name = "spares"', 'name = "user-ports"',
         "policies.toml: interface_policy.rules[1].name: duplicate rule name"),
    ],
)  # fmt: skip
def test_cfgm_t07_failed_policies_leave_every_file_byte_identical(
    root: InstallPaths, next_version: int, capsys: pytest.CaptureFixture[str],
    old: str, new: str, expected: str,
) -> None:  # fmt: skip
    """CFGM-T07: rules that do not migrate stop the inventory's and ``config.toml``'s upgrade.

    Args:
        root: Relocated installation, whose ``config.toml`` is out of date.
        next_version: The extended chain's version.
        capsys: Captures output.
        old: Text of the old file to replace.
        new: What makes it fail.
        expected: What the operator must read.

    Returns:
        None

    Raises:
        None
    """
    (root.config_dir / "inventory.toml").write_text(OLD_INVENTORY)
    (root.config_dir / "policies.toml").write_text(OLD_POLICIES.replace(old, new))
    before = _files(root)
    code, out = _run(capsys, "config", "upgrade")
    assert (code, next_version) == (1, project.catalog().config_version)
    assert expected in out
    assert _files(root) == before


def test_cfgm_t09_newer_policies_are_refused(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T09: the collector, ``vakr policy``, and the upgrade name both versions.

    Args:
        root: Relocated installation.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    current = project.catalog().config_version
    path = root.config_dir / "policies.toml"
    path.write_text(f"config_version = {current + 1}\n")
    why = f"config_version {current + 1} is newer than this release supports ({current})"
    with pytest.raises(PolicyError, match=re.escape(f"{path}: config_version: {why}")):
        load_policy(root.config_dir)
    for argv in (("policy", "validate", str(path)), ("config", "upgrade")):
        code, out = _run(capsys, *argv)
        assert (code, why in out) == (1, True)


def test_cfgm_t08_a_dry_run_writes_nothing(
    root: InstallPaths, next_version: int, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T08: the diff names the inventory file; a missing one is no error.

    Args:
        root: Relocated installation.
        next_version: The extended chain's version.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    assert "1 file(s) would change" in _run(capsys, "config", "upgrade", "--dry-run")[1]
    path = root.config_dir / "inventory.toml"
    path.write_text(OLD_INVENTORY)
    before = _files(root)
    code, out = _run(capsys, "config", "upgrade", "--dry-run")
    assert code == 0
    assert f"+++ {path} (after)\n@@ " in out
    assert f"+config_version = {next_version}\n" in out
    assert "2 file(s) would change; nothing written" in out
    assert _files(root) == before


def test_cfgm_t09_a_newer_inventory_is_refused(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T09: every reader and the upgrade name the version and the one this release reads.

    Args:
        root: Relocated installation.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    current = project.catalog().config_version
    path = root.config_dir / "inventory.toml"
    path.write_text(f"# newer\nconfig_version = {current + 1}\n")
    before = _files(root)
    why = f"config_version {current + 1} is newer than this release supports ({current})"
    for code, out in [
        *_readings(capsys, path),
        _run(capsys, "config", "validate"),
        _run(capsys, "config", "upgrade"),
    ]:
        assert code == 1
        assert why in out
    path.write_text('config_version = "2"\n')
    assert "config_version: must be a positive integer" in _readings(capsys, path)[0][1]
    path.write_text(before[str(path)].decode())
    assert _files(root) == before


def test_cfgm_t06_an_inventory_elsewhere_is_upgraded_in_place(
    root: InstallPaths, next_version: int, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T06: ``inventory.file`` is followed; its backup cannot replace ``config.toml``'s.

    Args:
        root: Relocated installation.
        next_version: The extended chain's version.
        tmp_path: Holds the other directory.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    path = tmp_path / "srv/config.toml"  # the worst name it could have
    path.parent.mkdir()
    path.write_text(OLD_INVENTORY)
    (root.config_dir / "conf.d/10-inventory.toml").write_text(f'[inventory]\nfile = "{path}"\n')
    default = root.config_dir / "inventory.toml"
    default.write_text("not read\n")
    assert _run(capsys, "config", "upgrade")[0] == 0
    assert tomllib.loads(path.read_text())["config_version"] == next_version
    assert default.read_text() == "not read\n"
    (backup,) = (root.state_dir / "config-backups").iterdir()
    assert (backup / path.relative_to("/")).read_text() == OLD_INVENTORY
    assert (backup / "config.toml").read_text().startswith("# vakr operator configuration")


@pytest.mark.parametrize(
    ("page", "problems"),
    [("inventory.md", inventory.content_problems), ("policies.md", policies.content_problems)],
)
def test_cfgm007_the_guides_show_a_file_of_this_release(
    page: str, problems: Callable[[bytes], Sequence[PolicyIssue]]
) -> None:
    """CFGM-007: each guide's example is valid and states the current version, for new files.

    Args:
        page: The guide.
        problems: The file's own checks.

    Returns:
        None

    Raises:
        None
    """
    guide = (Path(__file__).parents[3] / "docs/operations" / page).read_text("utf-8")
    found = re.findall(r"```toml\n(.*?)```", guide, re.DOTALL)
    example = next(text for text in found if text.startswith("config_version"))
    assert tomllib.loads(example)["config_version"] == project.catalog().config_version
    assert not problems(example.encode())
