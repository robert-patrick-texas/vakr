"""E.51: each collector's SNMP source addresses in its own config.toml (SNMP-016, CONF-009).

``snmp.source_ipv4`` and ``snmp.source_ipv6`` take one unicast address of
their family, or nothing. ``vakr config validate`` and ``next_start``
refuse a wrong one. An address that this host doesn't have is a note: the
host may get it later, and the collector names it at each poll.

Dependencies:
    pytest; vakr.lifecycle.configmerge, vakr.cli.main, vakr.health.next_start.

Example:
    $ uv run pytest tests/unit/config/test_config_snmp_source.py
"""

from collections.abc import Callable

import pytest

from vakr.cli.main import main
from vakr.health import next_start, service_check
from vakr.health.model import Status
from vakr.lifecycle.configmerge.checks import problems
from vakr.lifecycle.configmerge.values import ValueSpec
from vakr.lifecycle.update.process import RunResult
from vakr.paths import InstallPaths
from vakr.service.units import API, COLLECTOR

V4 = "expected a unicast IPv4 address in its standard form, such as 192.0.2.10"
V6 = "expected a unicast IPv6 address in its standard form, such as 2001:db8::10"


@pytest.mark.parametrize(
    ("kind", "value", "said"),
    [
        ("ipv4", "", None),
        ("ipv4", "198.51.100.7", None),
        ("ipv4", "127.0.0.1", None),
        ("ipv4", "2001:db8::7", V4),
        ("ipv4", "198.51.100", V4),
        ("ipv4", "224.0.0.1", V4),
        ("ipv4", "0.0.0.0", V4),  # noqa: S104 - a value to refuse, never bound
        ("ipv4", "255.255.255.255", V4),
        ("ipv4", "198.51.100.7/32", V4),
        ("ipv6", "2001:db8::7", None),
        ("ipv6", "2001:DB8::7", V6),
        ("ipv6", "198.51.100.7", V6),
        ("ipv6", "ff02::1", V6),
        ("ipv6", "::", V6),
        ("ipv6", "::ffff:192.0.2.1", V6),
        ("ipv6", "fe80::1", V6),
        ("ipv6", "fe80::1%eth0", None),
    ],
)
def test_e51_a_source_is_one_unicast_address_of_its_family(
    kind: str, value: str, said: str | None
) -> None:
    """E.51: the catalog's formats ``ipv4`` and ``ipv6`` take one unicast address or nothing.

    Args:
        kind: The format.
        value: The value.
        said: The problem, or ``None``.

    Returns:
        None

    Raises:
        None
    """
    assert problems(ValueSpec("str", text_format=kind), value) == ([("", said)] if said else [])


def _systemd(monkeypatch: pytest.MonkeyPatch, root: InstallPaths) -> None:
    """Let systemd run on the relocated node, with the collector up and the API off.

    Args:
        monkeypatch: Replaces the command runner.
        root: Relocated installation.

    Returns:
        None

    Raises:
        None
    """
    units = {COLLECTOR: "active enabled", API: "inactive disabled"}
    answer: Callable[..., RunResult] = lambda argv, **_: RunResult(0, "\n".join(  # noqa: E731
        f"Id={n}\nActiveState={units[n].split()[0]}\nUnitFileState={units[n].split()[1]}\n"
        for n in argv[3:]))  # fmt: skip
    monkeypatch.setattr(service_check, "run_command", answer)
    (root.run_dir.parent / "systemd/system").mkdir(parents=True)


def test_e51_validate_refuses_a_wrong_source_and_notes_a_missing_one(
    root: InstallPaths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """SNMP-016, CONF-009, E.51: a wrong family stops a start; an absent address is a note.

    Args:
        root: Relocated installation.
        monkeypatch: Replaces the command runner.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    _systemd(monkeypatch, root)
    drop_in = root.config_dir / "conf.d/50.toml"
    drop_in.write_text('[snmp]\nsource_ipv4 = "2001:db8::7"\n')
    assert main(["config", "validate"]) == 78
    assert f"snmp.source_ipv4: {V4}" in capsys.readouterr().err
    assert next_start.check_next_start().status is Status.WARNING
    drop_in.write_text('[snmp]\nsource_ipv4 = "192.0.2.77"\nsource_ipv6 = "::1"\n')
    status = main(["config", "validate"])
    out = capsys.readouterr().out
    assert "note: not checked: snmp.source_ipv4: this host can't use 192.0.2.77 now" in out
    assert "snmp.source_ipv6" not in out  # loopback is this host's
    assert status == 0, out
