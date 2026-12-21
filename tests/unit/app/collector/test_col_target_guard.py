"""Each poll checks the address it sends to against the target guardrails (SEC-015, E.51).

The ICMP step and the SNMP session check the address they resolve, a DNS
name's too, with no lookup of their own. A refused target sends nothing. It
is a configuration problem of that device: the ICMP step raises, the
scheduler records the step as skipped, and the SNMP session fails with the
collector-side kind ``REFUSED``, never as the device being down. Both
steps list the device and leave the collector healthy.

Dependencies:
    pytest; tests.unit.app.collector.col_fakes; vakr.app.collector; vakr.adapters.snmp.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_target_guard.py
"""

import asyncio
from datetime import timedelta
from pathlib import Path

import pytest

from tests.unit.app.collector.col_fakes import ScriptedProber, make_device, make_target, poll_ctx
from vakr.adapters.snmp import PysnmpSessionFactory
from vakr.app.collector.baselines import BaselineStore
from vakr.app.collector.icmp_step import CollectorIcmpStep, IcmpRefusedError
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.snmp_step import CollectorSnmpStep
from vakr.app.collector.tally import FaultTally
from vakr.cli.cmd_icmp import configured_settings
from vakr.cli.main import main
from vakr.collectors.icmp.cycle import IcmpCollector
from vakr.collectors.icmp.settings import IcmpSettings, settings_from_config
from vakr.collectors.snmp.config import SnmpConfig, snmp_config
from vakr.config.loader import EffectiveConfig
from vakr.domain.enums import AddressFamily, ReachabilityStrategy
from vakr.domain.quality import Quality
from vakr.domain.targets import DEFAULT_DENIED, TargetPolicy
from vakr.ports.clock import SystemClock
from vakr.ports.snmp import SnmpSessionError, SnmpSettings, SnmpTarget
from vakr.ports.snmp.errors import SnmpErrorKind
from vakr.scheduler.runner import PollProgress, run_poll
from vakr.scheduler.steps import PollSteps, StepStatus

DEFAULT = TargetPolicy.parse([], list(DEFAULT_DENIED))


def _step(targets: TargetPolicy | None) -> tuple[CollectorIcmpStep, ScriptedProber]:
    """Build an ICMP step whose prober answers every probe.

    Args:
        targets: The guardrails, or ``None`` for the fixed rules only.

    Returns:
        tuple[CollectorIcmpStep, ScriptedProber]: The step and its prober.

    Raises:
        None
    """
    prober = ScriptedProber([900, 900])
    collector = IcmpCollector(prober, IcmpSettings(probes=2, targets=targets))
    return CollectorIcmpStep(collector, FaultTally()), prober


@pytest.mark.parametrize(
    ("address", "family"),
    [("127.0.0.1", None), ("localhost", AddressFamily.IPV4), ("169.254.169.254", None)],
)
def test_sec015_icmp_refuses_a_target_and_sends_nothing(
    address: str, family: AddressFamily | None
) -> None:
    """SEC-015: loopback, a name that resolves to it, and a denied address send no probe.

    Args:
        address: The poll address.
        family: Its address family, for the name.

    Returns:
        None

    Raises:
        None
    """
    step, prober = _step(DEFAULT)
    device = make_device(1, poll_address=address, address_family=family)
    with pytest.raises(IcmpRefusedError, match=r"loopback|denied"):
        asyncio.run(step.icmp(poll_ctx(make_target(device))))
    assert prober.requests == []


def test_sec015_icmp_polls_loopback_once_allowed() -> None:
    """SEC-015: with ``security.allow_loopback_targets``, loopback is probed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    lab = TargetPolicy.parse([], list(DEFAULT_DENIED), allow_loopback=True)
    step, prober = _step(lab)
    result = asyncio.run(step.icmp(poll_ctx(make_target(make_device(1, poll_address="127.0.0.1")))))
    assert (result.replies, [r.target for r in prober.requests]) == (2, ["127.0.0.1"])


@pytest.mark.parametrize("address", ["127.0.0.1", "localhost"])
def test_sec015_snmp_refuses_the_address_it_resolves_as_collector_trouble(address: str) -> None:
    """SEC-015, invariant 2: the session never opens; the kind is collector-side ``REFUSED``.

    Args:
        address: A loopback literal, or a name that resolves to loopback.

    Returns:
        None

    Raises:
        None
    """
    target = SnmpTarget(address, "lab-v2c", family=AddressFamily.IPV4)

    async def attempt() -> None:
        """Open a session that the guardrails refuse.

        Args:
            None

        Returns:
            None

        Raises:
            SnmpSessionError: Always.
        """
        async with PysnmpSessionFactory(resolver=None).open(target, SnmpSettings(targets=DEFAULT)):
            pass

    with pytest.raises(SnmpSessionError) as caught:
        asyncio.run(attempt())
    error = caught.value.error
    assert (error.kind, error.collector_side) == (SnmpErrorKind.REFUSED, True)
    assert "loopback" in error.message
    assert "security.allow_loopback_targets" in error.message


def test_sec015_both_steps_read_the_guardrails_from_the_configuration() -> None:
    """SEC-015, E.51: ICMP and SNMP settings carry one policy; a reload rebuilds both.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    lab = EffectiveConfig({"security": {"allow_loopback_targets": True}})
    for config, loopback in ((EffectiveConfig({}), False), (lab, True)):
        icmp, snmp = settings_from_config(config).targets, snmp_config(config).settings.targets
        assert icmp == snmp == TargetPolicy.parse([], list(DEFAULT_DENIED), loopback)


def test_sec015_diagnostic_commands_ignore_a_malformed_guardrail_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """SEC-015, E.51: ``vakr snmp`` and ``vakr icmp probe`` read no guardrail keys.

    They apply only the fixed rules, so a malformed guardrail entry neither
    stops ``vakr snmp`` nor drops the operator's ``[icmp]`` settings.

    Args:
        tmp_path: The relocated install.
        monkeypatch: Sets ``VAKR_ROOT``.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    config_dir = tmp_path / "etc/vakr"
    config_dir.mkdir(parents=True)
    text = '[icmp]\nprobes = 3\n\n[security]\nallowed_target_cidrs = ["no-cidr"]\n'
    (config_dir / "config.toml").write_text(text)
    assert configured_settings().probes == 3
    assert main(["snmp", "poll", "192.0.2.1", "--credential", "lab-v2c", "--dev"]) == 5
    err = capsys.readouterr().err
    assert "lab-v2c" in err  # it went on to the credential, which this install lacks
    assert "security.allowed_target_cidrs" not in err
    assert "Traceback" not in err


@pytest.mark.parametrize(
    ("strategy", "listed"),
    [
        (ReachabilityStrategy.ICMP_ONLY, {"icmp_refused": 1}),
        (ReachabilityStrategy.ICMP_GATED, {"icmp_refused": 1, "snmp_refused": 1}),
        (ReachabilityStrategy.SNMP_ONLY, {"snmp_refused": 1}),
    ],
)
def test_sec015_a_refused_device_leaves_the_collector_healthy(
    strategy: ReachabilityStrategy, listed: dict[str, int]
) -> None:
    """SEC-015, E.51 #21: a refused target is that device's problem, never a collector fault.

    The poll is flagged COLLECTOR_DEGRADED, so the device reads Unknown. Each
    step lists the device; the collector's fault count, which turns its health
    degraded for every device, stays at zero under every strategy.

    Args:
        strategy: The device's reachability strategy.
        listed: The device-side problems the poll lists.

    Returns:
        None

    Raises:
        None
    """
    first, prober = _step(DEFAULT)
    tally = FaultTally()
    icmp = CollectorIcmpStep(first.collector, tally)
    config = SnmpConfig(161, SnmpSettings(targets=DEFAULT), timedelta(days=1), timedelta(days=7))
    factory = PysnmpSessionFactory(resolver=None)
    snmp = CollectorSnmpStep(
        factory, config, PlanBook(), BaselineStore(), SystemClock(), tally, "b"
    )
    ctx = poll_ctx(make_target(make_device(1, poll_address="127.0.0.1"), strategy))
    progress, clock = PollProgress(), iter(range(10))
    asyncio.run(run_poll(ctx, PollSteps(icmp, snmp), progress, lambda: next(clock)))
    if strategy is not ReachabilityStrategy.SNMP_ONLY:
        assert (progress.steps[0].status, progress.steps[0].error) == (
            StepStatus.SKIPPED, "IcmpRefusedError"
        )  # fmt: skip
    assert progress.quality & Quality.COLLECTOR_DEGRADED
    assert prober.requests == []
    assert dict(tally.take_device_period().counts) == listed
    assert tally.take_period().total == 0
