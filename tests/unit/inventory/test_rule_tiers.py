"""A policy rule's tier on the pages, after a mark and a keyword (META-012, POLICY-004, E.52).

The collector stores the tier that the rules give each interface when it plans
the device, and every page reads the tier that counts from the one rule
(``effective_interest``). ``vakr policy explain`` gives the same answer.

Dependencies:
    pytest; the memory adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/inventory/test_rule_tiers.py
"""

import logging
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from tests.contract import contract_samples as s
from vakr.adapters.memory import memory_uow_factory
from vakr.app.collector.identity import COLLECTOR_OWNER
from vakr.app.collector.inventory import InventoryContext
from vakr.app.collector.inventory_service import open_service
from vakr.config.loader import EffectiveConfig
from vakr.domain.enums import InterestClass
from vakr.domain.ids import CollectorId, DeviceId, new_id
from vakr.domain.interest import FromDescription
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Collector
from vakr.domain.keywords import MatchKind
from vakr.inventory.planning import device_context, stored_facts
from vakr.inventory.rule_tiers import record_rule_tiers
from vakr.inventory.service import InventoryService
from vakr.policy.engine import explain
from vakr.policy.facts import Annotations, Circuit, InterfaceFacts
from vakr.policy.keyword_match import Keyword
from vakr.policy.keywords import KeywordSet, packaged_keywords
from vakr.policy.rules import Policy
from vakr.policy.rules_parse import parse_policy
from vakr.ports.clock import SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.catalog import CatalogQueries

HIGH, PRIMARY, OTHER, IGNORED = InterestClass
SHUTDOWN = Keyword("shutdown", None, None, interest=IGNORED, match=MatchKind.CONTAINS)
"""A page's keyword that ignores an interface (E.48 #20)."""
KEYWORDS = KeywordSet((*packaged_keywords().keywords, SHUTDOWN))
RULES = """config_version = 5

[[interface_policy.rules]]
name = "every-port"
match.ifname = ["*"]
annotations.high_priority = true
"""


def _rule(**annotations: object) -> Policy:
    """Return a policy of one global rule that gives every interface the annotations.

    Args:
        **annotations: Such as ``high_priority=True`` or ``interest="primary"``.

    Returns:
        Policy: The validated rules.

    Raises:
        None
    """
    rule = {"name": "every-port", "match": {"ifname": ["*"]}, "annotations": annotations}
    return parse_policy({"interface_policy": {"rules": [rule]}}, "test")


def _fleet() -> tuple[MetadataUnitOfWorkFactory, DeviceId, dict[str, Interface]]:
    """Store a device with four interfaces: plain, a keyword's Primary, a mark, a keyword's Ignored.

    Args:
        None

    Returns:
        tuple: The factory, the device and its interfaces by name.

    Raises:
        None
    """
    factory = memory_uow_factory()
    device = s.device("sw-1.example.net")
    found = {
        "Te1/0/1": s.interface(device.id, "Te1/0/1", if_index=1),
        "Gi1/0/1": s.interface(device.id, "Gi1/0/1", if_index=2,
                               from_description=FromDescription(PRIMARY)),
        "Gi1/0/2": s.interface(device.id, "Gi1/0/2", if_index=3,
                               annotation=InterfaceAnnotation(interest=OTHER)),
        "Gi1/0/3": s.interface(device.id, "Gi1/0/3", if_index=4,
                               from_description=FromDescription(IGNORED)),
    }  # fmt: skip
    with factory() as uow:
        uow.devices.add(device)
        for interface in found.values():
            uow.interfaces.add(interface)
        uow.commit()
    return factory, device.id, found


def _tiers(factory: MetadataUnitOfWorkFactory) -> dict[str, InterestClass]:
    """Read the tier that counts of each stored interface.

    Args:
        factory: Opens units of work.

    Returns:
        dict[str, InterestClass]: The tier by interface name.

    Raises:
        None
    """
    index = CatalogQueries(factory, None).inventory()
    return {i.if_name: i.interest for i in index.interfaces}


def test_meta012_a_rule_counts_after_a_mark_and_a_keyword_on_every_page() -> None:
    """META-012, E.52: the plan stores the rule's tier; the High-priority page shows it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, device_id, _ = _fleet()
    service = InventoryService(factory, new_id(CollectorId), _rule(high_priority=True),
                               SystemClock(), rule_tiers=True)  # fmt: skip
    plan = service.poll_plan(device_id)
    assert plan is not None
    assert [p.if_index for p in plan.interfaces] == [1, 2, 3]  # Ignored stays out of the plan
    assert _tiers(factory) == {"Te1/0/1": HIGH, "Gi1/0/1": PRIMARY, "Gi1/0/2": OTHER,
                               "Gi1/0/3": IGNORED}  # fmt: skip
    page = CatalogQueries(factory, None).high_priority()
    assert [r.ref.name for r in page.rows] == ["Te1/0/1"]
    with factory() as uow:
        before = uow.change_counter()
    assert service.poll_plan(device_id) == plan  # nothing more to store
    with factory() as uow:
        assert uow.change_counter() == before


def test_meta012_a_changed_rule_reaches_the_page_at_the_next_plan() -> None:
    """META-012, E.52: a reload of the rules moves the tier; no rule leaves the default.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, device_id, _ = _fleet()
    service = InventoryService(factory, new_id(CollectorId), _rule(interest="primary"),
                               SystemClock(), rule_tiers=True)  # fmt: skip
    service.poll_plan(device_id)
    assert _tiers(factory)["Te1/0/1"] is PRIMARY
    service.replace_policy(_rule(high_priority=True))
    service.poll_plan(device_id)
    assert _tiers(factory)["Te1/0/1"] is HIGH
    service.replace_policy(Policy())
    service.poll_plan(device_id)
    assert _tiers(factory) == {"Te1/0/1": OTHER, "Gi1/0/1": PRIMARY, "Gi1/0/2": OTHER,
                               "Gi1/0/3": IGNORED}  # fmt: skip


def test_e52_a_peer_stores_no_rule_tier() -> None:
    """E.52, ADR-024: a peer plans with the rules but writes nothing; it copies the primary's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, device_id, found = _fleet()
    service = InventoryService(factory, new_id(CollectorId), _rule(high_priority=True),
                               SystemClock())  # fmt: skip
    assert service.poll_plan(device_id) is not None
    with factory() as uow:
        stored = uow.interfaces.get(found["Te1/0/1"].id)
    assert stored == found["Te1/0/1"]


@pytest.mark.parametrize(
    ("role", "writes", "stored"),
    [("primary", True, HIGH), ("peer", True, None), ("primary", False, None)],
)
def test_e52_only_the_running_primary_stores_a_rule_s_tier(
    tmp_path: Path, role: str, writes: bool, stored: InterestClass | None
) -> None:
    """E.52, ADR-024, 18.3: the collector's start wires the writes; a peer and ``once`` store none.

    Args:
        tmp_path: The configuration directory, with a rule that gives High priority.
        role: ``node.role``.
        writes: Whether the context is the running collector's.
        stored: The tier stored on the plain interface afterwards.

    Returns:
        None

    Raises:
        None
    """
    factory, device_id, found = _fleet()
    (tmp_path / "policies.toml").write_text(RULES, encoding="utf-8")
    config = EffectiveConfig({"node": {"role": role, "primary_url": "https://east.example.net"}})
    collector = Collector(new_id(CollectorId), "east", "east", COLLECTOR_OWNER)
    context = InventoryContext(config, factory, collector, SystemClock(), tmp_path, writes)
    assert open_service(context).poll_plan(device_id) is not None
    with factory() as uow:
        plain = uow.interfaces.get(found["Te1/0/1"].id)
    assert plain is not None
    assert plain.rule_interest is stored


def test_e52_a_write_that_meets_another_writer_keeps_the_plan(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """E.52: a stale interface is not stored; the warning names the error, never a value.

    Args:
        caplog: Catches the warning.

    Returns:
        None

    Raises:
        None
    """
    factory, _, found = _fleet()
    stale = replace(found["Te1/0/1"], rule_interest=HIGH, version=7)
    with caplog.at_level(logging.WARNING, logger="vakr.inventory.rule_tiers"):
        assert record_rule_tiers(factory, [stale], s.T0) == 0
    assert [getattr(r, "event_id", None) for r in caplog.records] == [
        "inventory.rule_tiers_unsaved"]  # fmt: skip
    with factory() as uow:
        assert uow.interfaces.get(stale.id) == found["Te1/0/1"]


def test_e52_a_tier_write_that_fails_plans_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.52: a write the store refuses moves the service's counter, so the next plan tries again.

    Args:
        monkeypatch: Makes the first write fail, as a locked database would.

    Returns:
        None

    Raises:
        None
    """
    factory, device_id, _ = _fleet()
    service = InventoryService(factory, new_id(CollectorId), _rule(high_priority=True),
                               SystemClock(), rule_tiers=True)  # fmt: skip
    monkeypatch.setattr("vakr.inventory.service.record_rule_tiers", lambda *_: 0)
    before = service.change_counter()
    service.poll_plan(device_id)
    assert service.change_counter() == before + 1
    assert _tiers(factory)["Te1/0/1"] is OTHER
    monkeypatch.undo()
    service.poll_plan(device_id)
    assert _tiers(factory)["Te1/0/1"] is HIGH


def test_policy004_explain_and_the_page_give_the_same_tier() -> None:
    """POLICY-004, META-012, E.52: explain's tier is the page's, from the same facts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, device_id, found = _fleet()
    policy = _rule(high_priority=True)
    InventoryService(factory, new_id(CollectorId), policy, SystemClock(),
                     rule_tiers=True).poll_plan(device_id)  # fmt: skip
    with factory() as uow:
        device = uow.devices.get(device_id)
        assert device is not None
        ctx = device_context(uow, device)
        stored = [uow.interfaces.get(i.id) for i in found.values()]
    for interface in stored:
        assert interface is not None
        # The stored keyword tier stands in for a description the packaged keywords read.
        facts = replace(stored_facts(ctx, interface), if_alias=_alias(interface))
        decision = explain(facts, policy, KEYWORDS).decision
        assert decision.interest is interface.interest, interface.if_name
        assert decision.rule_interest is HIGH


def test_policy004_a_circuit_key_alone_keeps_a_keyword_from_ignoring_in_explain() -> None:
    """POLICY-004, E.48 #21, E.52: hirdir's circuit key marks a circuit for explain as for pages.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, device_id, found = _fleet()
    keyed = replace(found["Gi1/0/3"], annotation=InterfaceAnnotation(circuit_hid=uuid4()))
    with factory() as uow:
        device = uow.devices.get(device_id)
        assert device is not None
        ctx = device_context(uow, device)
    assert keyed.interest is OTHER  # a keyword never ignores a circuit (E.48 #21)
    facts = replace(stored_facts(ctx, keyed), if_alias="port shutdown")
    assert explain(facts, Policy(), KEYWORDS).decision.interest is keyed.interest


def _alias(interface: Interface) -> str:
    """Return a description that the packaged keywords read as the stored keyword tier.

    Args:
        interface: The interface.

    Returns:
        str: ``UPLINK ...`` for Primary, ``shutdown`` for Ignored, else empty.

    Raises:
        None
    """
    said = interface.from_description.interest
    return {PRIMARY: "UPLINK to core", IGNORED: "port shutdown"}.get(said, "") if said else ""


@pytest.mark.parametrize("circuit", [False, True])
@pytest.mark.parametrize("rule", [None, "primary", "high", "other"])
@pytest.mark.parametrize("alias", ["", "UPLINK to core", "port shutdown"])
@pytest.mark.parametrize("mark", [None, HIGH, PRIMARY, OTHER, IGNORED])
def test_policy004_explain_s_trace_and_decision_give_one_tier(
    mark: InterestClass | None, alias: str, rule: str | None, circuit: bool
) -> None:
    """POLICY-004, E.52 #20: the trace's winner is the decision's tier, for every combination.

    Args:
        mark: The interface's mark.
        alias: Its description: no keyword, a keyword's Primary, or a keyword's Ignored.
        rule: What the one rule gives.
        circuit: Whether the interface carries a circuit (E.48 #21).

    Returns:
        None

    Raises:
        None
    """
    policies = {None: Policy(), "primary": _rule(interest="primary"),
                "high": _rule(high_priority=True), "other": _rule(high_priority=False)}  # fmt: skip
    carried = Circuit(carrier="Example Carrier") if circuit else Circuit()
    facts = InterfaceFacts("edge-1.example.net", if_name="Gi0/0/1", if_alias=alias,
                           annotations=Annotations(interest=mark), circuit=carried)  # fmt: skip
    found = explain(facts, policies[rule], KEYWORDS)
    interest = next(v for v in found.values if v.name == "interest")
    assert InterestClass(interest.winner.value) is found.decision.interest


def test_policy004_a_keyword_s_ignored_never_wins_on_a_circuit_in_explain() -> None:
    """E.48 #21, POLICY-004, E.52: explain names no keyword where a circuit overrules it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    facts = InterfaceFacts("edge-1.example.net", if_name="Gi0/0/1", if_alias="WAN shutdown",
                           annotations=Annotations(wan_circuit=True),
                           circuit=Circuit(carrier="Example Carrier"))  # fmt: skip
    found = explain(facts, _rule(interest="primary"), KEYWORDS)
    interest = next(v for v in found.values if v.name == "interest")
    assert found.decision.interest is PRIMARY
    assert (interest.winner.source.value, interest.winner.value) == ("rule", PRIMARY)
    plain = explain(replace(facts, annotations=Annotations(), circuit=Circuit()),
                    _rule(interest="primary"), KEYWORDS)  # fmt: skip
    assert plain.decision.interest is IGNORED
