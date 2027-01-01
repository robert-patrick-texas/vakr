"""This collector's own part of a check: one ping and one SNMP read (MPOS-011, E.85).

A check asks what would answer, so it works for a device that nothing polls.
It sends one ping, and up to two more where the first gets no answer: a router
often drops the first packet to a new neighbour, and "no answer" would be
wrong. Beside it, one SNMP request reads what the device says of itself: name,
description, uptime and the maker's number. It stores no observation, and it
touches no plan, no baseline and no state.

The rules of every poll hold here too: the target guardrails (SEC-015), this
collector's source addresses and its SNMP budget (E.51), and one SNMP request
at a time for each device (SNMP-012).

Dependencies:
    vakr.app.collector.icmp_step, snmp_parts: The address to ping, and the SNMP target.
    vakr.discovery: The read of the system group.

Safety:
    Bounded: ``CHECKS_AT_ONCE`` devices, ``MAX_PINGS`` pings, and ``CHECK_DEADLINE_S``
    for each half. A failure of this collector is said as such, never as a device that is down.

Example:
    >>> READ
    ('sysName', 'sysDescr', 'sysUpTime', 'sysObjectID')
"""

import asyncio
import logging
from collections.abc import Callable

from vakr.app.collector.icmp_step import IcmpResolutionError, resolve_address
from vakr.app.collector.snmp_parts import snmp_target
from vakr.collectors.icmp.settings import IcmpSettings
from vakr.collectors.icmp.words import FAULTS
from vakr.collectors.snmp.config import SnmpConfig, SummaryLookup
from vakr.discovery import SubtableStatus, read_system
from vakr.domain.check_answers import MAX_PINGS, CheckAnswer, PingAnswer, SnmpAnswer
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device
from vakr.domain.object_sets import MAX_VALUE_CHARS
from vakr.domain.operations import clip
from vakr.domain.targets import target_problem
from vakr.operations.limits import CHECK_DEADLINE_S, CHECKS_AT_ONCE
from vakr.ports.clock import Clock
from vakr.ports.icmp import OBSERVED, IcmpProber, ProbeOutcome, ProbeRequest
from vakr.ports.snmp import SnmpSessionError, SnmpSessionFactory, SnmpStats

_LOG = logging.getLogger(__name__)
READ = ("sysName", "sysDescr", "sysUpTime", "sysObjectID")
"""What the SNMP read asks for: four objects fit in one request."""


class OwnCheck:
    """Checks a device from this collector."""

    def __init__(
        self, collector_id: CollectorId, prober: IcmpProber, factory: SnmpSessionFactory,
        clock: Clock, icmp: Callable[[], IcmpSettings], snmp: Callable[[], SnmpConfig],
        credentials: SummaryLookup | None = None,
    ) -> None:  # fmt: skip
        """Bind the check to what the collector polls with.

        Args:
            collector_id: This collector.
            prober: Sends pings; shared with the polls, so one cap holds for both.
            factory: Opens SNMP sessions; shared with the polls.
            clock: UTC time.
            icmp: Gives the ``[icmp]`` settings in force.
            snmp: Gives the ``[snmp]`` settings in force.
            credentials: Describes a credential, for its port and context (E.51).

        Returns:
            None

        Raises:
            None
        """
        self.collector_id, self._prober, self._factory = collector_id, prober, factory
        self._clock, self._icmp, self._config = clock, icmp, snmp
        self._credentials = credentials
        self._slots = asyncio.Semaphore(CHECKS_AT_ONCE)

    async def check(self, device: Device) -> CheckAnswer:
        """Ping a device and read it over SNMP, side by side.

        Args:
            device: The device, whatever its state.

        Returns:
            CheckAnswer: Both halves.

        Raises:
            None
        """
        async with self._slots:
            at = self._clock.now_utc()
            ping, snmp = await asyncio.gather(self._ping(device), self._snmp(device))
        return CheckAnswer(self.collector_id, at, ping, snmp)

    async def _ping(self, device: Device) -> PingAnswer:
        """Send one ping, and up to two more where no answer comes.

        Args:
            device: The device.

        Returns:
            PingAnswer: The time of the first answer, or the reason.

        Raises:
            None
        """
        sent = 0
        try:
            settings = self._icmp()
            address = await resolve_address(device)
            if settings.targets is not None and (why := target_problem(address, settings.targets)):
                return PingAnswer(0, error=f"not sent: the address {why}")
            timeout, last = min(settings.timeout_s, CHECK_DEADLINE_S / MAX_PINGS), ""
            for sent in range(1, MAX_PINGS + 1):
                result = await self._prober.probe(ProbeRequest(address, 1, 0.0, timeout))
                (sample,) = result.samples
                if sample.outcome is ProbeOutcome.REPLY:
                    return PingAnswer(sent, rtt_us=sample.rtt_us)
                if sample.outcome not in OBSERVED:  # this host's trouble, not the device's
                    why = "collector problem" if sample.fault is None else FAULTS[sample.fault]
                    return PingAnswer(sent - 1, error=f"not sent: {why}")
                last = f": {sample.detail}" if sample.detail else ""
            return PingAnswer(sent, error=clip(f"no answer to {sent} pings{last}"))
        except IcmpResolutionError:
            return PingAnswer(0, error="not sent: the name of the device gives no address here")
        except Exception as exc:  # noqa: BLE001 - one half must not take the other with it
            return PingAnswer(max(sent - 1, 0), error=_inside(device, exc))

    async def _snmp(self, device: Device) -> SnmpAnswer:
        """Read what the device says of itself.

        Args:
            device: The device.

        Returns:
            SnmpAnswer: The values with the time of the answer, or the reason.

        Raises:
            None
        """
        try:
            async with asyncio.timeout(CHECK_DEADLINE_S):
                config = self._config()
                target = await snmp_target(device, config, self._credentials)
                async with self._factory.open(target, config.settings) as session:
                    facts, read = await read_system(session, READ)
                    took_us = _answer_us(session.stats, config.settings.timeout_s)
            if read.status is SubtableStatus.FAILED and read.error is not None:
                return SnmpAnswer(error=clip(read.error.message))
            return SnmpAnswer(
                took_us, None, _kept(facts.sys_name), _kept(facts.sys_descr),
                facts.sys_uptime_ticks, _kept(facts.sys_object_id),
            )  # fmt: skip
        except SnmpSessionError as exc:
            return SnmpAnswer(error=clip(exc.error.message))
        except TimeoutError:
            return SnmpAnswer(error=f"no answer within {CHECK_DEADLINE_S:g} s")
        except Exception as exc:  # noqa: BLE001 - one half must not take the other with it
            return SnmpAnswer(error=_inside(device, exc))


def _answer_us(spent: SnmpStats, timeout_s: float) -> int:
    """Return the time of the answer, without the waits for requests that got none.

    With them, a device that answers in 2 ms would look slow after one lost packet.

    Args:
        spent: The effort of the session.
        timeout_s: How long it waited for each request that got no answer.

    Returns:
        int: Microseconds.

    Raises:
        None
    """
    return round(max(spent.elapsed_s - spent.timeouts * timeout_s, 0.0) * 1_000_000)


def _kept(text: str | None) -> str | None:
    """Cut a device's text to what vakr keeps of a device.

    Args:
        text: The text, or ``None``.

    Returns:
        str | None: At most ``MAX_VALUE_CHARS`` characters.

    Raises:
        None
    """
    return None if text is None else text[:MAX_VALUE_CHARS]


def _inside(device: Device, error: Exception) -> str:
    """Log an unexpected failure, and say it for the answer.

    Args:
        device: The device.
        error: What was raised.

    Returns:
        str: The words; the type of the error and nothing of its text.

    Raises:
        None
    """
    _LOG.warning("the check of %s failed inside the collector (%s)", device.name,
                 type(error).__name__, extra={"event_id": "operations.check_failed"})  # fmt: skip
    return f"an error inside the collector ({type(error).__name__})"
