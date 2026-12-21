"""SNMP-001, SNMP-016, SNMP-T11, SEC-015: SNMPv3 through the collector's own path.

One snmpsim serves a router under a context name, for one authPriv user
with SHA-1 and AES-192, so the privacy key is extended (E.51). The
credentials file names the user, the agent's port and the context; the
collector's ``snmp.port`` is wrong on purpose, and its ``snmp.source_ipv4``
is 127.0.0.1. Discovery (the collector's ``attempt``) and one poll
(``vakr collector once``) go through the one target builder, the
credentials provider, the guardrails and the SNMPv3 adapter, as
``vakr snmp`` does from the command line. A wrong passphrase is a
credential problem, and without ``security.allow_loopback_targets`` the
SNMPv3 path refuses the target as the SNMPv2c path does. The passphrases
are made up at test time and never appear in the output.

Dependencies:
    pytest; snmpsim (``snmpsim_server``); the collector lab's install root.

Example:
    $ uv run pytest tests/simulators/snmp/test_snmpv3_joined.py
"""

import asyncio
import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.integration.collector.collector_lab import LabInventory, lab_device, make_root
from tests.simulators.snmp.iosxe_dataset import device_records, router
from tests.simulators.snmp.simkit import fake_community
from tests.simulators.snmp.snmpsim_server import V3User, snmpsim
from vakr.app.collector import inventory as inventory_seam
from vakr.app.collector.build import pysnmp_factory
from vakr.app.collector.discovery_attempt import Attempt, attempt
from vakr.app.collector.once import poll_once
from vakr.cli.main import main
from vakr.collectors.snmp.config import snmp_config
from vakr.config.loader import load_effective_config
from vakr.credentials import FileCredentialProvider
from vakr.domain.enums import SnmpState, SnmpVersion
from vakr.domain.snmp_observations import SnmpDeviceObservation
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock

NAME = "v3-join"
AUTH = f"sim-auth-{secrets.token_hex(6)}"
PRIV = f"sim-priv-{secrets.token_hex(6)}"


@pytest.fixture(scope="module")
def agent(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[int, str]]:
    """Run snmpsim with one SNMPv3 authPriv user for this module.

    Args:
        tmp_path_factory: Temporary directories.

    Returns:
        Iterator[tuple[int, str]]: Yields the port and the router's context name.

    Raises:
        RuntimeError: If snmpsim does not start.
    """
    context = fake_community("ctx")
    user = V3User("v3join", auth=("SHA", AUTH), priv=("AES192", PRIV))
    devices = {context: device_records(router(1))}
    with snmpsim(tmp_path_factory.mktemp("v3join"), devices, [user]) as port:
        yield port, context


def install(
    tmp_path: Path, agent: tuple[int, str], auth: str = AUTH, loopback: bool = True
) -> InstallPaths:
    """Write the collector's configuration and an SNMPv3 credential with a port and a context.

    Args:
        tmp_path: The test's directory.
        agent: snmpsim's port and context name.
        auth: The authentication passphrase the credential holds.
        loopback: Whether ``security.allow_loopback_targets`` stays on.

    Returns:
        InstallPaths: The install.

    Raises:
        None
    """
    port, context = agent
    paths = make_root(tmp_path, 9)  # snmp.port is wrong on purpose: the credential's wins
    config = paths.config_dir / "config.toml"
    text = config.read_text().replace("retries = 0\n", 'retries = 0\nsource_ipv4 = "127.0.0.1"\n')
    if not loopback:
        text = text.replace("allow_loopback_targets = true", "allow_loopback_targets = false")
    config.write_text(text)
    (paths.secrets_dir / "credentials.toml").write_text(
        f'[credentials.{NAME}]\nversion = "3"\nusername = "v3join"\nsecurity_level = "authPriv"\n'
        f'auth_protocol = "SHA"\nauth_secret = "{auth}"\nprivacy_protocol = "AES192"\n'
        f'privacy_secret = "{PRIV}"\nport = {port}\ncontext = "{context}"\n'
    )
    return paths


async def discover_once(paths: InstallPaths, inventory: LabInventory) -> Attempt:
    """Discover the lab device as the collector's discovery runner does.

    Args:
        paths: The install.
        inventory: The lab inventory; it keeps the plan.

    Returns:
        Attempt: The outcome.

    Raises:
        None
    """
    config = snmp_config(load_effective_config(paths.config_dir))
    provider = FileCredentialProvider(paths.secrets_dir, development=True)
    clock = SystemClock()
    try:
        factory = pysnmp_factory(provider, clock)
        device = inventory.items[0]
        return await attempt(inventory, factory, clock, config, device, provider.summary)
    finally:
        provider.forget()


def test_snmp_016_snmpv3_discovers_and_polls_through_the_collector(
    agent: tuple[int, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SNMP-016, SNMP-T11: the credential's port and context and the source reach SNMPv3.

    Args:
        agent: The running simulator.
        tmp_path: Test directory.
        monkeypatch: Wires the lab inventory.

    Returns:
        None

    Raises:
        None
    """
    paths = install(tmp_path, agent)
    inventory = LabInventory([lab_device(NAME, 1)])
    monkeypatch.setattr(inventory_seam, "INVENTORY_FACTORY", lambda _ctx: inventory)
    found = asyncio.run(discover_once(paths, inventory))
    assert found.ok, found.why
    result = asyncio.run(poll_once(paths, NAME, development=True))
    device = [o for o in result.progress.observations if isinstance(o, SnmpDeviceObservation)]
    assert [o.snmp_version for o in device] == [SnmpVersion.V3]
    assert device[0].state is SnmpState.RESPONDING


def test_snmp_016_a_wrong_passphrase_is_a_credential_problem(
    agent: tuple[int, str], tmp_path: Path
) -> None:
    """Blueprint 4.3: discovery with a wrong passphrase names it, never "did not answer".

    Args:
        agent: The running simulator.
        tmp_path: Test directory.

    Returns:
        None

    Raises:
        None
    """
    paths = install(tmp_path, agent, auth=f"sim-wrong-{secrets.token_hex(6)}")
    found = asyncio.run(discover_once(paths, LabInventory([lab_device(NAME, 1)])))
    assert not found.ok
    assert "authentication failed" in found.why


def test_sec015_the_snmpv3_path_refuses_loopback_as_snmpv2c_does(
    agent: tuple[int, str], tmp_path: Path
) -> None:
    """SEC-015: without the lab setting, the SNMPv3 session refuses 127.0.0.1 before any packet.

    Args:
        agent: The running simulator.
        tmp_path: Test directory.

    Returns:
        None

    Raises:
        None
    """
    paths = install(tmp_path, agent, loopback=False)
    found = asyncio.run(discover_once(paths, LabInventory([lab_device(NAME, 1)])))
    assert not found.ok
    assert "loopback" in found.why
    assert "security.allow_loopback_targets" in found.why


def test_snmp_016_vakr_snmp_polls_with_the_snmpv3_credential(
    agent: tuple[int, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """SNMP-001, SNMP-016: ``vakr snmp poll`` takes the credential's port and context.

    Args:
        agent: The running simulator.
        tmp_path: Test directory.
        monkeypatch: Sets ``VAKR_ROOT``.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    paths = install(tmp_path, agent)
    monkeypatch.setenv("VAKR_ROOT", str(paths.root))
    assert main(["snmp", "poll", "127.0.0.1", "--credential", NAME, "--dev"]) == 0
    out = capsys.readouterr()
    head = f"SNMP poll of 127.0.0.1:{agent[0]} with credential '{NAME}' (SNMPv3): responding"
    assert head in out.out
    for secret in (AUTH, PRIV):
        assert secret not in out.out + out.err
