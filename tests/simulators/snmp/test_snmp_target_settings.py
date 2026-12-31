"""SNMP-016, SNMP-T11, E.51: a credential's port and a collector's source address reach a session.

``vakr snmp discover`` without ``--port`` polls snmpsim at the port that the
credential names, and sends from ``snmp.source_ipv4``. A source address that
this host doesn't have is collector trouble (exit 5), never the device.

Dependencies:
    pytest; snmpsim (``snmpsim_fleet``); the relocated credentials layout.

Example:
    $ uv run pytest tests/simulators/snmp/test_snmp_target_settings.py
"""

from pathlib import Path

import pytest

from tests.simulators.snmp.snmpsim_server import SnmpsimFleet
from tests.unit.credentials.credentials_testkit import Install, v2c_table
from vakr.cli import cmd_snmp
from vakr.cli.main import main
from vakr.paths import InstallPaths


@pytest.mark.parametrize(("source", "code"), [("127.0.0.1", 0), ("192.0.2.99", 5)])
def test_snmp_t11_the_credentials_port_and_the_source_reach_the_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, snmpsim_fleet: SnmpsimFleet,
    capsys: pytest.CaptureFixture[str], source: str, code: int,
) -> None:  # fmt: skip
    """SNMP-T11: no ``--port``: the credential's port; no ``--source``: the collector's key.

    Args:
        tmp_path: Test directory.
        monkeypatch: Sets ``VAKR_ROOT``.
        snmpsim_fleet: The running fleet.
        capsys: Output capture.
        source: ``snmp.source_ipv4``.
        code: The exit status: 0, or 5 for an address this host lacks.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    community = snmpsim_fleet.communities["rtr-sim-001"]
    Install.under(tmp_path).write(v2c_table("rtr-sim-001", community)
                                  + f"port = {snmpsim_fleet.port}\n")  # fmt: skip
    config_dir = InstallPaths.from_environment().config_dir
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "config.toml").write_text(f'[snmp]\nsource_ipv4 = "{source}"\n')
    argv = ["snmp", "discover", "127.0.0.1", "--credential", "rtr-sim-001", "--dev"]
    assert main(argv) == code
    out = capsys.readouterr()
    if code == 0:
        assert f"SNMP discovery of 127.0.0.1:{snmpsim_fleet.port}" in out.out
    else:
        assert "cannot send from 192.0.2.99" in out.err
    assert community not in out.out + out.err


def test_snmp_017_the_command_keeps_to_the_mtu(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SNMP-017, E.74: ``vakr snmp`` takes ``snmp.mtu`` from the configuration, as polling does.

    Args:
        tmp_path: Test directory.
        monkeypatch: Sets ``VAKR_ROOT`` and catches the request.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    Install.under(tmp_path).write(v2c_table("rtr", "generated-for-this-test"))
    config_dir = InstallPaths.from_environment().config_dir
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "config.toml").write_text("[snmp]\nmtu = 1280\n")
    made, real = [], cmd_snmp._request
    monkeypatch.setattr(cmd_snmp, "_request", lambda args: made.append(real(args)))
    main(["snmp", "discover", "192.0.2.1", "--credential", "rtr", "--dev"])
    assert [request.settings.mtu for request in made if request is not None] == [1280]
