# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""The ``snmp`` profile's credentials: an SNMPv2c community or an SNMPv3 user (FIELD-002).

``snmp_access`` reads the community as before (``--community-file`` or a
hidden prompt), or the SNMPv3 settings from ``--snmpv3-file``: a TOML file
that only its owner can read, with the key names of a vakr credential
(``username``, ``security_level``, ``auth_protocol``, ``auth_secret``,
``privacy_protocol``, ``privacy_secret``, ``context``). Both become lines of
net-snmp's private ``snmp.conf`` (``defVersion 3``, ``defSecurityName``,
``defSecurityLevel``, ``defAuthType``, ``defAuthPassphrase``, ``defPrivType``,
``defPrivPassphrase``, ``defContext``), and ``--snmp-port`` becomes
``defaultPort`` for either version.

Dependencies:
    tomllib: The settings file.
    fieldkit_snmpconf: The community, the private-file and value rules, and ``SnmpAccess``.

Safety:
    No secret goes on a command line, in a message, in the step log, or in the
    bundle: each is a redacted secret of the bundle writer. A TOML error keeps
    only its line number, because its message may quote the file.

Example:
    >>> v3_lines({"username": "netmon", "security_level": "noAuthNoPriv"})[0]
    ('defVersion 3', 'defSecurityName netmon', 'defSecurityLevel noAuthNoPriv')
"""

import argparse
import tomllib
from pathlib import Path
from typing import Any

from fieldkit_snmpconf import (
    CredentialError,
    SnmpAccess,
    check_conf_value,
    read_community,
    read_private,
)

LEVELS = ("noAuthNoPriv", "authNoPriv", "authPriv")
AUTH_TYPES = {"MD5": "MD5", "SHA": "SHA", "SHA224": "SHA-224", "SHA256": "SHA-256",
              "SHA384": "SHA-384", "SHA512": "SHA-512"}  # fmt: skip
"""vakr's names of the authentication protocols, and net-snmp's."""
# AES-192 and AES-256 extend the key as Cisco IOS XE and vakr's poller do (the
# Reeder draft): net-snmp names that variant with "-C" (E.51).
PRIV_TYPES = {"DES": "DES", "AES128": "AES", "AES192": "AES-192-C", "AES256": "AES-256-C"}
"""vakr's names of the privacy protocols, and net-snmp's."""
KEYS = ("username", "security_level", "auth_protocol", "auth_secret", "privacy_protocol",
        "privacy_secret", "context")  # fmt: skip
MAX_NAME = 32
"""Octets of a user or a context name (SnmpAdminString, RFC 3411)."""
MAX_UNKNOWN_KEYS = 5
"""Unknown keys that one error names, each cut at ``MAX_NAME`` (E.51)."""
MIN_PASSPHRASE = 8
"""RFC 3414 section 11.2."""


def snmp_access(args: argparse.Namespace) -> SnmpAccess:
    """Read the credentials of the ``snmp`` profile.

    Args:
        args: ``community_file``, ``snmpv3_file``, and ``snmp_port``.

    Returns:
        SnmpAccess: The private ``snmp.conf`` lines and the secrets in them.

    Raises:
        CredentialError: If the credentials are missing, unprotected, or
            unusable; the message never holds a secret.
        OSError: If a file cannot be read.
    """
    port = () if args.snmp_port is None else (f"defaultPort {args.snmp_port}",)
    if args.snmpv3_file is None:
        community = read_community(args.community_file)
        source = "file" if args.community_file else "prompt"
        return SnmpAccess("2c", source, ("defVersion 2c", f"defCommunity {community}", *port),
                          (community,))  # fmt: skip
    if args.community_file is not None:
        raise CredentialError("give --community-file or --snmpv3-file, not both")
    lines, secrets = v3_lines(_read_table(args.snmpv3_file))
    return SnmpAccess("3", "file", (*lines, *port), secrets)


def _read_table(path: Path) -> dict[str, Any]:
    """Read the SNMPv3 settings from a file only its owner can read.

    Args:
        path: ``--snmpv3-file``.

    Returns:
        dict[str, Any]: The TOML table.

    Raises:
        CredentialError: If the file is not a regular file, group or others
            may read it, or it is not TOML.
        OSError: If it cannot be read.
    """
    text = read_private(path)
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        line = exc.lineno  # the message may quote a secret, so only the line leaves here
    raise CredentialError(f"{path}:{line}: not valid TOML")


def v3_lines(table: dict[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Turn the SNMPv3 settings into net-snmp's directives.

    Args:
        table: The settings, with vakr's key names.

    Returns:
        tuple[tuple[str, ...], tuple[str, ...]]: The lines, and the secrets in them.

    Raises:
        CredentialError: On an unknown key, a missing or unusable value, or a
            protocol that the security level does not use.
    """
    # The error names unknown keys, never their values.
    if unknown := [k[:MAX_NAME] for k in sorted(set(table) - set(KEYS))[:MAX_UNKNOWN_KEYS]]:
        raise CredentialError(f"the SNMPv3 file has unknown keys {unknown!r}; "
                              f"it takes: {', '.join(KEYS)}")  # fmt: skip
    level = table.get("security_level")
    if level not in LEVELS:
        raise CredentialError(f"security_level must be one of: {', '.join(LEVELS)}")
    lines = ["defVersion 3", f"defSecurityName {_text(table, 'username', MAX_NAME)}",
             f"defSecurityLevel {level}"]  # fmt: skip
    secrets: list[str] = []
    for prefix, kinds, wanted in (("auth", AUTH_TYPES, level != "noAuthNoPriv"),
                                  ("privacy", PRIV_TYPES, level == "authPriv")):  # fmt: skip
        lines += _pair(table, prefix, kinds, wanted, secrets)
    if "context" in table:
        lines.append(f"defContext {_text(table, 'context', MAX_NAME)}")
    return tuple(lines), tuple(secrets)


def _pair(table: dict[str, Any], prefix: str, kinds: dict[str, str], wanted: bool,
          secrets: list[str]) -> list[str]:  # fmt: skip
    """Check one protocol and its passphrase against the security level.

    Args:
        table: The settings.
        prefix: ``auth`` or ``privacy``.
        kinds: vakr's protocol names and net-snmp's.
        wanted: Whether the security level uses the pair.
        secrets: Collects the passphrase.

    Returns:
        list[str]: The two directives, or none.

    Raises:
        CredentialError: If a wanted half is missing or unusable, or an
            unwanted one is set.
    """
    protocol, secret = f"{prefix}_protocol", f"{prefix}_secret"
    if not wanted:
        if protocol in table or secret in table:
            raise CredentialError(f"{prefix} settings are not used with {table['security_level']}")
        return []
    kind = table.get(protocol)
    if kind not in kinds:
        raise CredentialError(f"{protocol} must be one of: {', '.join(kinds)}")
    passphrase = _text(table, secret, 255, MIN_PASSPHRASE)
    secrets.append(passphrase)
    word = "Auth" if prefix == "auth" else "Priv"
    return [f"def{word}Type {kinds[kind]}", f"def{word}Passphrase {passphrase}"]


def _text(table: dict[str, Any], key: str, limit: int, minimum: int = 1) -> str:
    """Return one text value that net-snmp's ``snmp.conf`` carries verbatim.

    Args:
        table: The settings.
        key: The key.
        limit: Most characters.
        minimum: Fewest characters.

    Returns:
        str: The value.

    Raises:
        CredentialError: If it is missing, not text, or unusable.
    """
    value = table.get(key)
    if not isinstance(value, str):
        raise CredentialError(f"{key} is missing or not text")
    check_conf_value(key, value, limit, minimum)
    return value
