"""Say in one word whether each port of a page is up, and since when it is not (E.56, invariant 1).

Two readings tell the state of a port, and the newer one counts: its newest
traffic sample, which only an up/up port gets (E.27 #7), and its newest status
record from Stage 1, which is written when the state changes (E.35). A status
record holds for as long as the device answers SNMP; when the device stops
answering, nobody knows the state of its ports, so they read "Unknown" with the
reason and never "Down".

"Since" is the start of the port's unbroken time not up, which its lifecycle
keeps (E.6). "Last traffic" is the newest stored sample that shows any.

Dependencies:
    vakr.logic.link_state: The words and the levels.
    vakr.ports.telemetry.acceptance: The status record.
    vakr.domain: Interfaces, samples, and the freshness rule.

Safety:
    Pure. What the store does not hold is ``None`` with a reason, never a guess.

Example:
    >>> NOT_READ.word.value, NOT_READ.level.value
    ('Unknown', 'neutral')
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from vakr.domain.enums import (
    Freshness,
    IfAdminStatus,
    IfOperStatus,
    InterestClass,
    InterfaceLifecycle,
)
from vakr.domain.interfaces import Interface
from vakr.domain.state import DEFAULT_EFFECTIVE_INTERVAL_S, DEFAULT_FRESHNESS, FreshnessRule
from vakr.domain.state import CurrentInterfaceState as Sample
from vakr.domain.timestamps import from_epoch_us
from vakr.logic.lifecycle_model import STALE_AFTER
from vakr.logic.link_state import LinkLevel, LinkWord, level_of, word_of
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.query.detail_views import LinkView
from vakr.query.interface_status import int_status
from vakr.query.text import age_text

NOT_READ = LinkView(LinkWord.UNKNOWN, LinkLevel.NEUTRAL, None, None, "not read")
"""The state of a port that no view read."""

NO_TRAFFIC_KNOWN = "last traffic not known: no sample of the last {} shows any"
NO_SINCE_KNOWN = "since when is not known"
NO_ANSWER = "the device gives no SNMP answer"
NEVER_ANSWERED = "the device has given no SNMP answer"
_INACTIVE = (InterfaceLifecycle.INACTIVE, InterfaceLifecycle.STALE)


@dataclass(frozen=True, slots=True)
class LinkSeen:
    """What the store holds of one port, from one collector.

    Attributes:
        sample: Its newest traffic sample, if any.
        status: Its newest status record, if any.
        answered_at: When its device last answered SNMP (UTC), if it ever did.
        traffic_at: When its newest sample with traffic was taken (UTC), by any collector,
            if one was found.
        trouble: What keeps the collector from giving readings, if anything does.
    """

    sample: Sample | None = None
    status: StatusMark | None = None
    answered_at: datetime | None = None
    traffic_at: datetime | None = None
    trouble: str | None = None


@dataclass(frozen=True, slots=True)
class LinkRule:
    """What a view judges its ports with.

    Attributes:
        now: Reference time (UTC).
        freshness: The freshness rule (E.3).
        interval_s: The poll interval of the port's device, for that rule.
        stale_after: ``lifecycle.stale_after`` (E.6).
    """

    now: datetime
    freshness: FreshnessRule = DEFAULT_FRESHNESS
    interval_s: float = DEFAULT_EFFECTIVE_INTERVAL_S
    stale_after: timedelta = STALE_AFTER

    def fresh(self, at: datetime | None) -> bool:
        """Tell whether a reading still counts.

        Args:
            at: When it was made, if ever.

        Returns:
            bool: ``False`` for a stale one, and for none.

        Raises:
            None
        """
        if at is None:
            return False
        return self.freshness.judge(self.now - at, self.interval_s) is Freshness.FRESH


def watched(interface: Interface) -> bool:
    """Tell whether a person watches a port, so that a lost link is a concern (E.56).

    Args:
        interface: The port.

    Returns:
        bool: True for a High priority, Primary or sticky port, and for a WAN circuit.

    Raises:
        None
    """
    return (interface.interest in (InterestClass.HIGH, InterestClass.PRIMARY)
            or interface.annotation.sticky or interface.from_description.sticky
            or interface.on_wan_page)  # fmt: skip


def silent(link: LinkView) -> bool:
    """Tell whether nobody knows a port because its device gives no answer (E.59 #8).

    A port that is unknown for another reason, such as a collector in trouble or a device
    that nobody polls, says nothing of an outage.

    Args:
        link: The state of the port.

    Returns:
        bool: True when its device was asked and gave no SNMP answer.

    Raises:
        None
    """
    return link.word is LinkWord.UNKNOWN and (link.reason or "").startswith(
        (NO_ANSWER, NEVER_ANSWERED)
    )


def unknown(reason: str, traffic_at: datetime | None = None) -> LinkView:
    """Return the state of a port that nobody knows.

    Args:
        reason: Why, in operator words.
        traffic_at: When it last carried traffic, if that is known.

    Returns:
        LinkView: ``Unknown``, neutral.

    Raises:
        None
    """
    return LinkView(LinkWord.UNKNOWN, LinkLevel.NEUTRAL, None, traffic_at, reason)


def _pair(
    interface: Interface, seen: LinkSeen, rule: LinkRule
) -> tuple[IfAdminStatus | None, IfOperStatus | None] | str:
    """Choose the reading that tells the state of a port now.

    Args:
        interface: The port.
        seen: What the store holds.
        rule: How to judge it.

    Returns:
        tuple | str: Its admin and oper status, or why nobody knows them.

    Raises:
        None
    """
    sample, status = seen.sample, seen.status
    at = None if status is None else from_epoch_us(status.ts_us)
    sampled = None if sample is None else sample.observed_at
    if sample is not None and (at is None or sample.observed_at >= at):
        if rule.fresh(sampled):
            return sample.observation.admin_status, sample.observation.oper_status
        status = None  # nothing newer than a stale sample
    if status is not None and interface.if_index is None:
        return "not found at the last discovery"
    if not rule.fresh(seen.answered_at):
        return _silence(seen, rule)
    if status is None or (status.up_up and not rule.fresh(at)):
        return "no fresh reading of this interface"  # it left the plan, or was never in it
    return (int_status(IfAdminStatus, status.admin_status),
            int_status(IfOperStatus, status.oper_status))  # fmt: skip


def _silence(seen: LinkSeen, rule: LinkRule) -> str:
    """Say why nobody has heard of a port's device for some time.

    Args:
        seen: What the store holds.
        rule: How to judge it.

    Returns:
        str: The collector's trouble, if it has any: then nobody asked the device, so the
        device is not to blame (OBS-003). Else how long the device has been silent.

    Raises:
        None
    """
    if seen.trouble is not None:
        return seen.trouble
    if seen.answered_at is None:
        return NEVER_ANSWERED
    ago = age_text((rule.now - seen.answered_at).total_seconds())
    return f"{NO_ANSWER}; the last one was {ago} ago"


def _since(interface: Interface, status: StatusMark | None) -> datetime | None:
    """Return when a port that is not up stopped being up.

    Args:
        interface: The port.
        status: Its newest status record, if any.

    Returns:
        datetime | None: The start that its lifecycle keeps, else the time of a record
        that a change made. A collector's first record after its start proves no change, so
        a lifecycle that starts with that very record gives no time either.

    Raises:
        None
    """
    at = None if status is None else from_epoch_us(status.ts_us)
    first = status is not None and status.baseline
    if interface.lifecycle in _INACTIVE and interface.inactive_since is not None:
        return None if first and interface.inactive_since == at else interface.inactive_since
    return None if status is None or first or status.up_up else at


def link_view(
    interface: Interface, seen: LinkSeen, rule: LinkRule, blocked: str | None = None
) -> LinkView:
    """Word the state of one port (E.56).

    Args:
        interface: The port.
        seen: What the store holds of it, from the collector that the view shows.
        rule: How to judge it.
        blocked: Why vakr can't know: its device is not polled, or telemetry is unreadable.

    Returns:
        LinkView: The word, the level, since when, the last traffic, and what is not known.

    Raises:
        None
    """
    if blocked is not None:
        return unknown(blocked, seen.traffic_at)
    pair = _pair(interface, seen, rule)
    if isinstance(pair, str):
        return unknown(pair, seen.traffic_at)
    word = word_of(*pair)
    if word is LinkWord.UNKNOWN:
        return unknown("the device did not give the status", seen.traffic_at)
    if word is LinkWord.UP:
        return LinkView(word, LinkLevel.GOOD, None, seen.traffic_at, None)
    since = _since(interface, seen.status)
    no_traffic = NO_TRAFFIC_KNOWN.format(age_text(rule.stale_after.total_seconds()))
    gaps = [text for text, known in ((NO_SINCE_KNOWN, since), (no_traffic, seen.traffic_at))
            if known is None]  # fmt: skip
    quiet = None if seen.traffic_at is None else rule.now - seen.traffic_at
    level = level_of(word, watched=watched(interface), quiet_for=quiet,
                     stale_after=rule.stale_after)  # fmt: skip
    return LinkView(word, level, since, seen.traffic_at, "; ".join(gaps) or None)


def sample_traffic(sample: Sample | None) -> datetime | None:
    """Return the time of a sample that shows traffic (E.56).

    Args:
        sample: A port's newest sample, if any.

    Returns:
        datetime | None: Its time when it counted more than 0 octets in or out since the
        sample before it; ``None`` when it shows none, or no rate could be derived.

    Raises:
        None
    """
    if sample is None:
        return None
    o = sample.observation
    return sample.observed_at if (o.in_bps or 0) > 0 or (o.out_bps or 0) > 0 else None
