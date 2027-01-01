"""This collector's own part of a check: one ping and one SNMP read (MPOS-011, E.85).

The pings come from a script, and the SNMP read goes to the in-process agent,
through the same target rules as a poll. Covered: one ping when the first gets
an answer and up to three when it does not, what the device says of itself in
one request, each reason for no answer, and that this host's own trouble is
said as such.

Dependencies:
    pytest; tests.simulators.snmp.simlab; vakr.app.collector.own_check.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_own_check.py
"""

import asyncio
from collections.abc import Mapping
from datetime import timedelta

import pytest

from tests.simulators.snmp.iosxe_dataset import router
from tests.simulators.snmp.simlab import FAST, Lab, lab
from tests.unit.app.collector.col_fakes import CID, ScriptedProber, make_device
from vakr.app.collector.own_check import OwnCheck
from vakr.collectors.icmp.settings import IcmpSettings
from vakr.collectors.snmp.config import SnmpConfig
from vakr.domain.check_answers import CheckAnswer
from vakr.domain.targets import TargetPolicy
from vakr.ports.clock import SystemClock
from vakr.ports.icmp import ProbeRequest, ProbeResult

SPEC = router(1)


def own_check(sim: Lab, prober: ScriptedProber, icmp: IcmpSettings | None = None) -> OwnCheck:
    """Build the part over a scripted prober and the lab.

    Args:
        sim: The running lab.
        prober: The pings.
        icmp: The ``[icmp]`` settings; the defaults without guardrails when ``None``.

    Returns:
        OwnCheck: The part.

    Raises:
        None
    """
    config = SnmpConfig(sim.port, FAST, timedelta(days=1), timedelta(days=7))
    return OwnCheck(CID, prober, sim.factory, SystemClock(), lambda: icmp or IcmpSettings(),
                    lambda: config)  # fmt: skip


def checked(
    prober: ScriptedProber, icmp: IcmpSettings | None = None,
    changes: Mapping[str, object] | None = None,
) -> tuple[CheckAnswer, Lab]:  # fmt: skip
    """Check one device, by default the simulated router.

    Args:
        prober: The pings.
        icmp: The ``[icmp]`` settings.
        changes: Fields of the device.

    Returns:
        tuple[CheckAnswer, Lab]: The answer, and the lab as it was.

    Raises:
        None
    """
    own = {"poll_address": "127.0.0.1", "credential_ref": SPEC.name}
    asked = make_device(1, **(own | dict(changes or {})))

    async def scenario() -> tuple[CheckAnswer, Lab]:
        """Run one check against the lab.

        Args:
            None

        Returns:
            tuple[CheckAnswer, Lab]: The answer and the lab.

        Raises:
            None
        """
        async with lab([SPEC]) as sim:
            return await own_check(sim, prober, icmp).check(asked), sim

    return asyncio.run(scenario())


def test_mpos011_a_check_sends_one_ping_and_one_snmp_request() -> None:
    """MPOS-011: one ping with an answer is enough, and four objects fit in one request.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    prober = ScriptedProber([850])
    found, sim = checked(prober)
    assert found.collector_id == CID
    assert found.ping is not None
    assert (found.ping.sent, found.ping.rtt_us, found.ping.error) == (1, 850, None)
    assert [r.count for r in prober.requests] == [1]
    assert found.snmp is not None
    assert found.snmp.error is None
    assert found.snmp.name == f"{SPEC.name}.example.net"
    assert found.snmp.description
    assert found.snmp.uptime_ticks is not None
    assert found.snmp.object_id is not None
    assert found.snmp.object_id.startswith("1.3.6.1.4.1.9.")
    assert found.snmp.rtt_us is not None
    assert found.snmp.rtt_us > 0
    assert sum(d.requests for d in sim.devices.values()) == 1


@pytest.mark.parametrize(
    ("script", "sent", "rtt", "error"),
    [
        ([[-1], [900]], 2, 900, None),
        ([[-1]], 3, None, "no answer to 3 pings"),
        ([["u"]], 3, None, "no answer to 3 pings: host unreachable"),
        ([["n"]], 0, None, "not sent: the collector was too busy"),
    ],
)
def test_mpos011_up_to_three_pings_and_each_reason(
    script: list[list[int | str]], sent: int, rtt: int | None, error: str | None
) -> None:
    """MPOS-011, OBS-002: a lost first ping is asked again; this host's trouble is no silence.

    Args:
        script: What each ping gets.
        sent: Pings that the answer counts.
        rtt: The time of the answer, if any.
        error: How the reason begins, if any.

    Returns:
        None

    Raises:
        None
    """
    found, _ = checked(ScriptedProber(*script))
    assert found.ping is not None
    assert (found.ping.sent, found.ping.rtt_us) == (sent, rtt)
    if error is None:
        assert found.ping.error is None
    else:
        assert found.ping.error is not None
        assert found.ping.error.startswith(error)
    assert found.snmp is not None
    assert found.snmp.error is None  # the ping says nothing of SNMP


def test_mpos011_the_snmp_time_is_that_of_the_answer_and_not_of_a_lost_packet() -> None:
    """MPOS-011, SNMP-018: the wait for a request that got no answer is no time of the device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> CheckAnswer:
        """Let the agent drop the first request.

        Args:
            None

        Returns:
            CheckAnswer: The answer.

        Raises:
            None
        """
        async with lab([SPEC]) as sim:
            (agent,) = sim.devices.values()
            agent.faults.drop_next = 1
            device = make_device(1, poll_address="127.0.0.1", credential_ref=SPEC.name)
            found = await own_check(sim, ScriptedProber([850])).check(device)
            assert agent.requests == 2
            return found

    found = asyncio.run(scenario())
    assert found.snmp is not None
    assert found.snmp.rtt_us is not None
    assert 0 < found.snmp.rtt_us < FAST.timeout_s * 1_000_000


def test_mpos011_an_address_that_vakr_may_not_poll_gets_no_ping() -> None:
    """SEC-015: the guardrails hold for a check as for every poll.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    prober = ScriptedProber([850])
    found, _ = checked(prober, IcmpSettings(targets=TargetPolicy()))
    assert found.ping is not None
    assert found.ping.sent == 0
    assert found.ping.error is not None
    assert "loopback" in found.ping.error
    assert prober.requests == []


@pytest.mark.parametrize(
    ("device", "why"),
    [
        ({"credential_ref": None}, "no SNMP credential"),
        ({"credential_ref": "nowhere"}, "nowhere"),
        ({"poll_address": "127.0.0.2"}, "no answer"),
    ],
)
def test_mpos011_snmp_says_why_it_has_no_answer(device: dict[str, object], why: str) -> None:
    """MPOS-011: no credential, a credential that this node lacks, and a silent device.

    Args:
        device: Fields of the device.
        why: A part of the reason.

    Returns:
        None

    Raises:
        None
    """
    found, _ = checked(ScriptedProber([850]), changes=device)
    assert found.snmp is not None
    assert found.snmp.rtt_us is None
    assert found.snmp.error is not None
    assert why in found.snmp.error
    assert found.ping is not None
    assert found.ping.rtt_us == 850


def test_mpos011_a_failure_inside_one_half_leaves_the_other() -> None:
    """MPOS-011: an unexpected error is this collector's, and the other half stands.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    class Broken(ScriptedProber):
        """A prober with a defect."""

        async def probe(self, request: ProbeRequest) -> ProbeResult:
            """Fail.

            Args:
                request: The request.

            Returns:
                ProbeResult: Never.

            Raises:
                RuntimeError: Always.
            """
            raise RuntimeError(request.target)

    found, _ = checked(Broken([1]))
    assert found.ping is not None
    assert found.ping.error == "an error inside the collector (RuntimeError)"
    assert found.snmp is not None
    assert found.snmp.error is None
