"""Tests for object-set files, their choice and ``object_sets_exclude`` (ADR-038, POLICY-004/005).

Dependencies:
    vakr.policy: The loader, the choice and the rules parser.

Example:
    >>> sorted(r.object_set.name for r in packaged_sets())
    ['cisco-stackwise', 'entity-physical']
"""

from pathlib import Path

import pytest

from vakr.cli.main import main
from vakr.domain.enums import DeviceForm
from vakr.domain.object_sets import MAX_OBJECTS_PER_SET, MAX_SETS_PER_DEVICE
from vakr.policy.errors import PolicyError
from vakr.policy.facts import HardwareFacts, InterfaceFacts
from vakr.policy.object_sets_file import load_sets, packaged_sets
from vakr.policy.object_sets_match import ChoiceReason, choose_sets
from vakr.policy.object_sets_render import sets_dict, sets_text
from vakr.policy.rules import Policy
from vakr.policy.rules_parse import parse_policy

OBJ = '{ name = "serial_num", oid = "1.3.6.1.2.1.47.1.1.1.1.11", table = true }'
STACK = InterfaceFacts(
    "core-1", hardware=HardwareFacts(enterprise_number=9, observed_form=DeviceForm.STACK)
)


def _file(name: str, match: str = "", objects: int = 1) -> str:
    """Write one set file's text.

    Args:
        name: The set.
        match: A ``match = ...`` line, or none.
        objects: How many objects it holds.

    Returns:
        str: The TOML.

    Raises:
        None
    """
    items = ", ".join(OBJ.replace("serial_num", f"o{i}") for i in range(objects))
    return f'[[object_sets]]\nname = "{name}"\nclass = "inventory"\n{match}\nobjects = [{items}]\n'


def test_e46_packaged_sets_load_entity_first() -> None:
    """E.46 #15: both packaged sets load, entity-physical first.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert [r.object_set.name for r in packaged_sets()] == ["entity-physical", "cisco-stackwise"]


def test_e46_a_set_over_the_object_limit_is_refused_by_name() -> None:
    """E.46: a plain message names the set and the limit.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(PolicyError) as caught:
        load_sets({"big.toml": _file("big", objects=MAX_OBJECTS_PER_SET + 1)})
    assert "big.toml: object_sets[big].objects" in str(caught.value)
    assert f"1 to {MAX_OBJECTS_PER_SET} objects" in str(caught.value)


@pytest.mark.parametrize(("match", "problem"), [
    ('match = { ifname = ["Gi*"] }', "unknown key"),
    ('match = { pid = ["re:(a+)+"] }', "match.pid"),
    ('match = { observed_form = ["tower"] }', "expected a list of"),
])  # fmt: skip
def test_policy005_match_takes_device_facts_and_checked_patterns(match: str, problem: str) -> None:
    """POLICY-005: match keys are device facts; patterns are checked as the policies' are.

    Args:
        match: A match line.
        problem: Text of the expected problem.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(PolicyError, match=problem):
        load_sets({"x.toml": _file("x", match)})


def test_e46_two_sets_of_one_name_are_refused() -> None:
    """E.46 #15: set names are unique across files.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(PolicyError, match="defined twice"):
        load_sets({"a.toml": _file("x"), "b.toml": _file("x")})


def test_adr038_sets_add_up_and_explain_why() -> None:
    """ADR-038, POLICY-004: a stack takes both sets; a single takes one, and says why not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    taken = choose_sets(STACK, packaged_sets(), Policy())
    assert [c.reason for c in taken] == [ChoiceReason.EVERY_DEVICE, ChoiceReason.MATCHED]
    single = InterfaceFacts("rtr-1", hardware=HardwareFacts(observed_form=DeviceForm.SINGLE))
    text = sets_text("rtr-1", choose_sets(single, packaged_sets(), Policy()))
    assert "cisco-stackwise: not read: match 1: enterprise_number is unknown" in text
    assert sets_dict("core-1", taken)["sets"][1]["match"] == 2


def test_e46_a_device_takes_at_most_the_limit() -> None:
    """E.46: sets past MAX_SETS_PER_DEVICE are not read, and explain says so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    files = {f"s{i:02}.toml": _file(f"s{i:02}") for i in range(MAX_SETS_PER_DEVICE + 1)}
    choices = choose_sets(STACK, load_sets(files), Policy())
    assert [c.reason for c in choices][-1] is ChoiceReason.OVER_LIMIT


def test_policy004_object_sets_exclude_leaves_a_set_out() -> None:
    """POLICY-004, ADR-038: a rule that only leaves a set out is valid, and applies.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    rule = {"name": "lab", "devices": ["core-*"], "object_sets_exclude": ["cisco-stackwise"]}
    policy = parse_policy({"interface_policy": {"rules": [rule]}})
    choice = choose_sets(STACK, packaged_sets(), policy)[1]
    assert (choice.taken, choice.reason, choice.rule) == (False, ChoiceReason.LEFT_OUT, "lab")


def test_policy005_object_sets_exclude_matches_device_facts_only() -> None:
    """POLICY-005: a rule that leaves sets out may not match on interface facts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(PolicyError, match="device facts only, not ifname"):
        parse_policy({"interface_policy": {"rules": [
            {"name": "x", "match": {"ifname": ["Gi*"]}, "object_sets_exclude": ["entity-physical"]}
        ]}})  # fmt: skip


def test_policy006_explain_and_validate_name_the_sets(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """POLICY-006, E.46 #20: explain lists each device's sets; validate warns of an unknown one.

    Args:
        capsys: Pytest output capture.
        tmp_path: Configuration directory and scratch files.

    Returns:
        None

    Raises:
        None
    """
    facts, rules = tmp_path / "facts.toml", tmp_path / "rules.toml"
    facts.write_text('[[interfaces]]\ndevice = { name = "core-1.example.net", '
                     'enterprise_number = 9, observed_form = "stack" }\n'
                     'interface = { ifname = "Te1/1/1" }\n')  # fmt: skip
    rules.write_text('[[interface_policy.rules]]\nname = "lab"\ndevices = ["core-*"]\n'
                     'object_sets_exclude = ["cisco-stackwise", "lldp-neighbours"]\n')  # fmt: skip
    common = ["--config-dir", str(tmp_path)]
    assert (
        main(["policy", "explain", "--facts", str(facts), "--policies", str(rules), *common]) == 0
    )
    out = capsys.readouterr().out
    assert "object sets of core-1.example.net\n" in out
    assert "cisco-stackwise: not read: left out by rule lab" in out
    assert main(["policy", "validate", str(rules), *common]) == 0
    out = capsys.readouterr().out
    assert "warning: rule lab leaves out object set lldp-neighbours, which no set file has" in out
    assert "cisco-stackwise," not in out
