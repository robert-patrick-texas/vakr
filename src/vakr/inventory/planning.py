"""Poll plans from stored inventory: which ifIndexes to poll and for which identity (SNMP-004/005).

A device's plan lists every interface with a current ``ifIndex``:

- a resolved identity carries its ``interface_id``; ``collect`` is the
  policy decision (POLICY-*, DISC-007: suppressed interfaces stay in
  inventory and in the plan for status, without counters). ``STALE``
  interfaces drop status checks to the discovery cadence (LIFE-004), and
  ``RETIRED`` and Ignored ones leave the plan: no counters and no status
  records (E.45 #17);
- a row waiting for identity review is planned with ``interface_id=None``,
  and its candidates are left out entirely, so neither old nor new identity
  receives observations until an administrator decides (IFID-004). The
  collector flags such samples ``BASELINE_IDENTITY_UNRESOLVED``.

The same decision gives each interface's tier from the rules
(``rule_interest``), which the caller stores where it moved (META-012,
E.52). Policy reads stored facts only: admin and oper status are not
stored, so rules on them never match here; Stage 2 gates counters on live
up/up status anyway (SNMP-006). Counter capabilities come from the latest
discovery seen by this process, and default to trying 64-bit counters (an
unknown capability is tried, never assumed missing).

Dependencies:
    vakr.collectors.snmp.plan: ``PollPlan`` and ``InterfacePlan``.
    vakr.discovery.facts: Device context and the physical-port rule.
    vakr.policy: The decision engine and its facts.

Safety:
    Read-only.

Example:
    >>> Capabilities().family.value
    'hc64'
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from vakr.collectors.snmp.plan import InterfacePlan, PollPlan
from vakr.discovery.facts import DeviceContext, is_physical
from vakr.domain.enums import CounterFamily, InterestClass, InterfaceLifecycle
from vakr.domain.ids import InterfaceId, TagId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.model_catalog import ModelIndex
from vakr.domain.observed_identity import HARDWARE_SETS
from vakr.domain.reviews import IdentityReview
from vakr.domain.set_values import StoredSet
from vakr.inventory.catalog import group_names, tag_names
from vakr.inventory.places import site_texts
from vakr.inventory.reads import device_interfaces, open_reviews
from vakr.policy.engine import decide
from vakr.policy.facts import Annotations, Circuit, InterfaceFacts
from vakr.policy.facts_hardware import hardware_facts
from vakr.policy.keywords import KeywordSet
from vakr.policy.rules import Policy
from vakr.ports.metadata import MetadataUnitOfWork


@dataclass(frozen=True, slots=True)
class Capabilities:
    """Counter capabilities discovery probed for one interface (SNMP-010).

    Attributes:
        hc_octets: 64-bit octet counters exist; ``None`` when unknown.
        hc_packets: 64-bit packet counters exist; ``None`` when unknown.
        discontinuity: ``ifCounterDiscontinuityTime`` exists; ``None`` when unknown.
    """

    hc_octets: bool | None = None
    hc_packets: bool | None = None
    discontinuity: bool | None = None

    @property
    def family(self) -> CounterFamily:
        """Counter family to request: HC unless discovery proved it missing.

        Args:
            None

        Returns:
            CounterFamily: ``HC64`` or ``LEGACY32``.

        Raises:
            None
        """
        return CounterFamily.LEGACY32 if self.hc_octets is False else CounterFamily.HC64


@dataclass(frozen=True, slots=True)
class PlanInputs:
    """The policy a plan is evaluated with.

    Attributes:
        policy: Validated collection rules.
        keywords: Effective description keywords.
        models: The model catalog, indexed once for every plan (E.49 #4); ``None``
            before the first read, when no device has a recognized model.
    """

    policy: Policy
    keywords: KeywordSet
    models: ModelIndex | None = None


def device_context(uow: MetadataUnitOfWork, device: Device,
                   sets: Mapping[str, StoredSet] | None = None,
                   models: ModelIndex | None = None) -> DeviceContext:  # fmt: skip
    """Return the device facts policy rules match on.

    Args:
        uow: The open unit of work.
        device: The device.
        sets: Its stored sets, where the caller read them already; else they are read here.
        models: The catalog, indexed, for the model that vakr recognizes (E.49 #3).

    Returns:
        DeviceContext: Name, address, the texts that name its site, tag and group
        names, and its hardware facts (ADR-038).

    Raises:
        None
    """
    site = uow.sites.get(device.site_id) if device.site_id is not None else None
    if sets is None:
        sets = uow.inventory_values.sets([device.id], HARDWARE_SETS).get(device.id, {})
    return DeviceContext(
        device.name, device.poll_address, site_texts(uow, site) if site else (),
        tag_names(uow, device.tags), group_names(uow, device.groups),
        hardware_facts(device.from_source, sets, models),
    )  # fmt: skip


def _annotations(interface: Interface, tags: tuple[str, ...]) -> tuple[Annotations, Circuit]:
    """Map a stored annotation to policy annotations; a flag that is off counts as unset.

    Args:
        interface: The interface.
        tags: Names of its operator tags.

    Returns:
        tuple[Annotations, Circuit]: Annotations and circuit metadata.

    Raises:
        None
    """
    a = interface.annotation
    annotations = Annotations(
        interest=a.interest, sticky=True if a.sticky else None,
        wan_circuit=True if a.is_wan_circuit else None, tags=tags,
    )  # fmt: skip
    hid = None if a.circuit_hid is None else str(a.circuit_hid)
    return annotations, Circuit(a.carrier, a.carrier_circuit_id, a.enterprise_circuit_id,
                                a.circuit_type, a.port_bps, a.down_bps, a.up_bps, hid)  # fmt: skip


def stored_facts(
    ctx: DeviceContext, interface: Interface | IdentityReview, tags: tuple[str, ...] = ()
) -> InterfaceFacts:
    """Build policy facts from a stored interface or a review's observed row.

    Args:
        ctx: The device context.
        interface: The interface, or the review holding an unresolved row.
        tags: Names of the interface's operator tags.

    Returns:
        InterfaceFacts: Facts without admin/oper status, which are not stored.

    Raises:
        None
    """
    annotations, circuit = (
        _annotations(interface, tags) if isinstance(interface, Interface) else (None, None)
    )
    return InterfaceFacts(
        device_name=ctx.name, device_address=ctx.address, site=ctx.site,
        device_tags=ctx.tags, device_groups=ctx.groups, if_index=interface.if_index,
        if_name=interface.if_name or None, if_descr=interface.if_descr or None,
        if_alias=interface.if_alias, if_type=interface.if_type, addresses=interface.addresses,
        physical=is_physical(interface.if_type, interface.if_name or None),
        annotations=annotations or Annotations(), circuit=circuit or Circuit(),
        hardware=ctx.hardware,
    )  # fmt: skip


def _entry(
    if_index: int, interface_id: InterfaceId | None, check: bool, collect: bool,
    caps: Capabilities,
) -> InterfacePlan:  # fmt: skip
    """Build one plan entry.

    Args:
        if_index: Current ifIndex.
        interface_id: The identity, or ``None`` while unresolved.
        check: Read status this cycle.
        collect: Policy wants counters.
        caps: Probed capabilities.

    Returns:
        InterfacePlan: The entry.

    Raises:
        None
    """
    return InterfacePlan(
        if_index, interface_id, check_status=check, collect=collect and check, family=caps.family,
        hc_packets=caps.hc_packets is not False, discontinuity=caps.discontinuity is not False,
    )  # fmt: skip


def build_plan(
    uow: MetadataUnitOfWork, device: Device, inputs: PlanInputs, caps: Mapping[int, Capabilities],
    moved: list[Interface] | None = None,
) -> PollPlan | None:  # fmt: skip
    """Plan one device's polls from stored identities and open reviews.

    Args:
        uow: The open unit of work.
        device: The device.
        inputs: Policy and keywords.
        caps: Probed capabilities by ifIndex.
        moved: Gets each interface, not retired, whose tier from the rules moved, with
            the new tier (META-012, E.52); ``None`` leaves the tiers alone.

    Returns:
        PollPlan | None: The plan, or ``None`` when nothing was ever discovered.

    Raises:
        StorageError: If a list exceeds its bound.
    """
    interfaces, reviews = device_interfaces(uow, device.id), open_reviews(uow, device.id)
    if not interfaces and not reviews:
        return None
    ctx, names = device_context(uow, device, models=inputs.models), _TagNames(uow)
    keywords = inputs.keywords.in_force(uow)
    held = {c for r in reviews for c in r.candidates}
    entries: dict[int, InterfacePlan] = {}
    for i in interfaces:
        if i.lifecycle is InterfaceLifecycle.RETIRED:
            continue
        skip = i.if_index is None or i.id in held or i.interest is InterestClass.IGNORED
        if skip and moved is None:
            continue  # nothing to poll and no tier to store, as on a peer (E.52)
        decision = decide(stored_facts(ctx, i, names.of(i.tags)), inputs.policy, keywords)
        if moved is not None and decision.rule_interest is not i.rule_interest:
            moved.append(replace(i, rule_interest=decision.rule_interest))
        if skip:
            continue  # Ignored: a person or a keyword said vakr need not poll it (E.45 #17, E.48)
        check = i.lifecycle is not InterfaceLifecycle.STALE
        entries[i.if_index] = _entry(
            i.if_index, i.id, check, decision.monitored, caps.get(i.if_index, _UNKNOWN)
        )
    for r in reviews:
        # A review wins an ifIndex collision: no observation may reach a doubtful identity.
        monitored = decide(stored_facts(ctx, r), inputs.policy, keywords).monitored
        entries[r.if_index] = _entry(
            r.if_index, None, True, monitored, caps.get(r.if_index, _UNKNOWN)
        )
    return PollPlan(tuple(entries[k] for k in sorted(entries)))


_UNKNOWN = Capabilities()


class _TagNames:
    """Tag names by ID, read once per plan."""

    def __init__(self, uow: MetadataUnitOfWork) -> None:
        """Start with an empty cache.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        self._uow = uow
        self._names: dict[TagId, str | None] = {}

    def of(self, ids: frozenset[TagId]) -> tuple[str, ...]:
        """Return the names of tags, sorted.

        Args:
            ids: Tag IDs.

        Returns:
            tuple[str, ...]: Names of the tags that exist.

        Raises:
            None
        """
        for tag_id in ids - self._names.keys():
            tag = self._uow.tags.get(tag_id)
            self._names[tag_id] = None if tag is None else tag.name
        return tuple(sorted(n for i in ids if (n := self._names[i]) is not None))
