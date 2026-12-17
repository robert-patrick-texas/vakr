"""Configuration migration 3 to 4: an annotation's ``primary`` becomes ``high`` (E.42 #11).

A keyword's and a policy rule's ``interest`` use the same word and must
keep it, because there it means the new Primary.

Dependencies:
    pytest; vakr.cli.main; the files' own readers.

Example:
    $ uv run pytest tests/unit/config/test_interface_tiers_upgrade.py
"""

import pytest

from vakr.cli.main import main
from vakr.domain.enums import InterestClass
from vakr.inventory.files import parse_inventory
from vakr.paths import InstallPaths
from vakr.policy.keywords import packaged_keywords

CONFIG = """\
config_version = 3
[[interface_classification.keywords]]
keyword = "TRANSIT"
tag = "transit"
interest = "primary"  # a keyword gives Primary
"""

INVENTORY = """\
config_version = 3
[[devices]]
name = "edge1"
address = "192.0.2.10"

[[interface_annotations]]
device = "edge1"
ifname = "Gi0/0/0"
interest = "primary"  # our main uplink
comment = "interest = primary"

[[interface_annotations]]
device = "edge1"
ifname = "Gi0/0/1"
high_priority = true

[[interface_annotations]]
device = "edge1"
ifname = "Gi0/0/2"
interest = "secondary"
wan_circuit = true

[[interface_annotations]]
device = "edge1"
ifname = "Gi0/0/3"
high_priority = false
wan_circuit = true
"""

POLICIES = """\
config_version = 3
[[interface_policy.rules]]
name = "uplinks"
match.ifname = ["Te*"]
annotations.interest = "primary"  # a rule keeps its word
"""

MARKS = [InterestClass.HIGH, InterestClass.HIGH, InterestClass.SECONDARY, None]


def test_cfgm002_only_an_annotation_changes(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-002, CFGM-007, E.42 #11: one word of one file, and the file reads the same before.

    Args:
        root: Relocated installation.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    files = {"config.toml": CONFIG, "inventory.toml": INVENTORY, "policies.toml": POLICIES}
    for name, text in files.items():
        (root.config_dir / name).write_text(text)
    old = parse_inventory(INVENTORY.encode(), "inventory.toml")
    assert [a.interest for a in old.annotations] == MARKS  # read through the migration
    assert main(["config", "upgrade"]) == 0, capsys.readouterr().err
    now = {name: (root.config_dir / name).read_text() for name in files}
    assert now == {name: text.replace("config_version = 3", "config_version = 5").replace(
        'interest = "primary"  # our', 'interest = "high"  # our')
        for name, text in files.items()}  # fmt: skip
    new = parse_inventory(now["inventory.toml"].encode(), "inventory.toml")
    assert [a.interest for a in new.annotations] == MARKS


def test_cfgm007_a_file_with_no_version_reads_primary_as_high() -> None:
    """E.42 #11: version 4 must be stated to use Primary; without one a file counts as version 1.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    body = INVENTORY.removeprefix("config_version = 3\n")
    bare = parse_inventory(body.encode(), "inventory.toml")
    stated = parse_inventory(f"config_version = 5\n{body}".encode(), "inventory.toml")
    assert bare.annotations[0].interest is InterestClass.HIGH
    assert stated.annotations[0].interest is InterestClass.PRIMARY


def test_meta012_a_keyword_may_not_give_high_priority(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.42 #3: ``vakr config validate`` refuses it and names the two choices.

    Args:
        root: Relocated installation.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    assert {k.interest for k in packaged_keywords().keywords} == {InterestClass.PRIMARY}
    text = CONFIG.replace("= 3", "= 4").replace('"primary"', '"high"')
    (root.config_dir / "config.toml").write_text(text)
    assert main(["config", "validate"]) == 78
    said = capsys.readouterr()
    assert "primary, secondary" in said.out + said.err
