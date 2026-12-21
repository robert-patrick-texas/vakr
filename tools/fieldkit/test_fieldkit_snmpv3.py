# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""The ``snmp`` profile walks SNMPv3 devices; no secret leaves the private file (FIELD-002).

The fake ``snmpbulkwalk`` and ``snmpget`` of ``test_fieldkit_snmp`` record
their argument list, environment, and the private ``snmp.conf``. With
``--snmpv3-file`` the file holds net-snmp's SNMPv3 directives at mode 0600,
and no passphrase is in argv, the environment, the manifest, or the bundle.

Dependencies:
    pytest; fieldkit, fieldkit_snmpv3; the fixtures of ``test_fieldkit_snmp``.

Safety:
    The passphrases are made up for each run (``secrets.token_hex``). No
    network traffic.

Example:
    $ uv run pytest tools/fieldkit/test_fieldkit_snmpv3.py
"""

import json
import secrets
from pathlib import Path
from typing import Any

import fieldkit
import pytest
from fieldkit_snmpconf import CredentialError
from fieldkit_snmpv3 import v3_lines
from test_fieldkit_snmp import members, snmp_env  # noqa: F401 - the fixture

AUTH = f"fk-auth-{secrets.token_hex(6)}"
PRIV = f"fk-priv-{secrets.token_hex(6)}"
SETTINGS = (
    'username = "netmon"\nsecurity_level = "authPriv"\nauth_protocol = "SHA256"\n'
    f'auth_secret = "{AUTH}"\nprivacy_protocol = "AES128"\nprivacy_secret = "{PRIV}"\n'
    'context = "vlan-10"\n'
)


def _collect(paths: dict[str, Path], *extra: str) -> int:
    """Run ``collect --profile snmp`` with the SNMPv3 settings file.

    Args:
        paths: Paths from the ``snmp_env`` fixture; ``v3`` is the settings file.
        *extra: Additional options.

    Returns:
        int: The exit status.

    Raises:
        SystemExit: On a usage error.
    """
    return fieldkit.main(["collect", "--profile", "snmp", "--devices", str(paths["devices"]),
                          "--snmpv3-file", str(paths["v3"]), "--no-encrypt",
                          "--output-dir", str(paths["out"]), "--uptime-gap", "0",
                          "--device-pause", "0", *extra])  # fmt: skip


@pytest.fixture
def v3_env(snmp_env: dict[str, Path]) -> dict[str, Path]:  # noqa: F811 - the imported fixture
    """Add an SNMPv3 settings file at mode 0600 to the fake SNMP environment.

    Args:
        snmp_env: Fake SNMP environment.

    Returns:
        dict[str, Path]: Its paths and ``v3``.

    Raises:
        None
    """
    snmp_env["v3"] = snmp_env["out"].parent / "snmpv3.toml"
    snmp_env["v3"].write_text(SETTINGS, encoding="utf-8")
    snmp_env["v3"].chmod(0o600)
    return snmp_env


def test_field002_snmpv3_settings_reach_net_snmp_only_through_the_private_file(
    v3_env: dict[str, Path],
) -> None:
    """FIELD-002, FIELD-004, E.51: SNMPv3 and the port go in the 0600 snmp.conf, never argv.

    Args:
        v3_env: Fake SNMP environment with the settings file.

    Returns:
        None

    Raises:
        None
    """
    assert _collect(v3_env, "--snmp-port", "1161") == 0
    calls = [json.loads(line) for line in v3_env["log"].read_text().splitlines()]
    assert calls
    for call in calls:
        assert call["conf"] == (
            "defVersion 3\ndefSecurityName netmon\ndefSecurityLevel authPriv\n"
            f"defAuthType SHA-256\ndefAuthPassphrase {AUTH}\ndefPrivType AES\n"
            f"defPrivPassphrase {PRIV}\ndefContext vlan-10\ndefaultPort 1161\n"
        )
        assert (call["conf_mode"], call["dir_mode"]) == (0o600, 0o700)
        shown = " ".join(call["argv"]) + json.dumps(call["env"])
        assert AUTH not in shown
        assert PRIV not in shown
    content = members(v3_env["out"])
    assert not any(s.encode() in data for data in content.values() for s in (AUTH, PRIV))
    manifest = json.loads(content["manifest.json"])
    assert manifest["parameters"]["snmp_credentials"] == {"version": "3", "source": "file",
                                                          "port": 1161}  # fmt: skip
    assert manifest["errors"] == []


def test_field002_an_unprotected_or_doubled_settings_file_is_refused(
    v3_env: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """FIELD-004: a group-readable file, or a community beside it, stops the run first.

    Args:
        v3_env: Fake SNMP environment with the settings file.
        capsys: Captures the error line.

    Returns:
        None

    Raises:
        None
    """
    v3_env["v3"].chmod(0o640)
    assert _collect(v3_env) == 2
    assert "readable by group or others" in capsys.readouterr().out
    v3_env["v3"].chmod(0o600)
    assert _collect(v3_env, "--community-file", str(v3_env["community"])) == 2
    assert "not both" in capsys.readouterr().out
    v3_env["v3"].write_text(f'auth_secret = "{AUTH}\n', encoding="utf-8")  # unclosed string
    assert _collect(v3_env) == 2
    said = capsys.readouterr().out
    assert ":1: not valid TOML" in said
    assert AUTH not in said
    assert not v3_env["log"].exists()


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"user": "x"}, "unknown keys ['user']"),
        ({"security_level": "authpriv"}, "security_level must be one of"),
        ({"security_level": "noAuthNoPriv"}, "auth settings are not used with noAuthNoPriv"),
        ({"auth_protocol": "SHA-256"}, "auth_protocol must be one of"),
        ({"privacy_secret": "short"}, "privacy_secret is shorter than 8 characters"),
        ({"auth_secret": " lead-blank"}, "auth_secret starts or ends with a blank"),
        ({"context": "x" * 33}, "context is longer than 32 characters"),
        ({"username": None}, "username is missing or not text"),
    ],
)
def test_field002_unusable_settings_are_refused_without_echo(
    changes: dict[str, Any], said: str
) -> None:
    """FIELD-004: each mistake is named by its key, and no value is repeated.

    Args:
        changes: Keys to set, or to drop with ``None``.
        said: Part of the message.

    Returns:
        None

    Raises:
        None
    """
    table: dict[str, Any] = {"username": "netmon", "security_level": "authPriv",
                             "auth_protocol": "SHA256", "auth_secret": AUTH,
                             "privacy_protocol": "AES128", "privacy_secret": PRIV}  # fmt: skip
    table |= changes
    table = {k: v for k, v in table.items() if v is not None}
    with pytest.raises(CredentialError) as refused:
        v3_lines(table)
    assert said in str(refused.value)
    assert not any(value in str(refused.value) for value in (AUTH, PRIV, "lead-blank"))


def test_field002_aes_192_and_256_extend_the_key_as_the_poller_does() -> None:
    """FIELD-004, E.51: AES-192 and AES-256 are net-snmp's Cisco variants, as vakr polls.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    table = {"username": "netmon", "security_level": "authPriv", "auth_protocol": "SHA",
             "auth_secret": AUTH, "privacy_secret": PRIV}  # fmt: skip
    for vakr_name, net_snmp in (("AES192", "AES-192-C"), ("AES256", "AES-256-C")):
        lines, _ = v3_lines({**table, "privacy_protocol": vakr_name})
        assert f"defPrivType {net_snmp}" in lines
