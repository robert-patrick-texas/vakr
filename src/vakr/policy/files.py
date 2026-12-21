"""Read policy and interface-fact files: TOML, or JSON when the name ends in ``.json``.

``/etc/vakr/policies.toml`` (section 11.1) holds the rules; fact fixtures
feed ``vakr policy explain`` until inventory storage exists. This is the
only module in the package that touches the filesystem, so the engine stays
pure. Every problem is reported with the file name in front of the dotted
path, for example ``policies.toml: interface_policy.rules[0].name: required``.

A TOML policies file states the ``config_version`` of the other operator
files, and one written for an older release is read through the same
migrations, in memory (CFGM-007), so the collector starts on it after an
update. A JSON policies file and a facts file state no version.

Dependencies:
    json, tomllib: Parsers from the standard library.
    vakr.config.records: The bounded read, and the migrations of a TOML file.

Safety:
    Files are read with a size cap and parsed as data; nothing is executed
    or included. Messages name files and paths, never file contents.

Example:
    >>> parse_policy_file(b"", "policies.toml").rules
    ()
"""

import hashlib
import json
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from vakr.config.records import RecordsError, read_bounded, tables
from vakr.lifecycle.configmerge.lines import key_lines
from vakr.policy.errors import PolicyError, PolicyIssue
from vakr.policy.facts import InterfaceFacts
from vakr.policy.facts_parse import parse_facts
from vakr.policy.rules import Policy
from vakr.policy.rules_parse import parse_policy

POLICIES_FILE = "policies.toml"
"""The collection rules file in the configuration directory (11.1)."""


def _read(path: Path) -> bytes:
    """Read a file that must exist, at most 4 MiB.

    Args:
        path: The file.

    Returns:
        bytes: Its content.

    Raises:
        PolicyError: If the file is missing, unreadable, or too large.
    """
    try:
        raw = read_bounded(path)
    except RecordsError as exc:
        raise PolicyError([PolicyIssue(str(path), exc.reason)]) from None
    if raw is None:
        raise PolicyError([PolicyIssue(str(path), "cannot read: no such file")])
    return raw


def _is_json(path: Path) -> bool:
    """Tell the format from the file name.

    Args:
        path: The file.

    Returns:
        bool: ``True`` for ``.json``; anything else is TOML.

    Raises:
        None
    """
    return path.suffix.lower() == ".json"


def read_document(path: Path) -> dict[str, Any]:
    """Read and parse one TOML or JSON document that states no version.

    Args:
        path: File to read; ``.json`` selects JSON, anything else TOML.

    Returns:
        dict[str, Any]: The top-level table.

    Raises:
        PolicyError: If the file cannot be read, is too large, or does not
            parse to a table.
    """
    return _document(path, _read(path))


def _document(path: Path, raw: bytes) -> dict[str, Any]:
    """Parse one TOML or JSON document that states no version.

    Args:
        path: Its file; ``.json`` selects JSON, anything else TOML.
        raw: Its content.

    Returns:
        dict[str, Any]: The top-level table.

    Raises:
        PolicyError: If it does not parse to a table.
    """
    kind = "JSON" if _is_json(path) else "TOML"
    try:
        text = raw.decode("utf-8")
        data = json.loads(text) if kind == "JSON" else tomllib.loads(text)
    except (ValueError, RecursionError) as exc:
        raise PolicyError([PolicyIssue(str(path), f"not valid {kind}: {exc}")]) from None
    if not isinstance(data, dict):
        raise PolicyError([PolicyIssue(str(path), f"{kind} document must be a table")])
    return data


def _in_file(path: Path, error: PolicyError, raw: object = None) -> PolicyError:
    """Prefix every issue with the file it came from, and the line of its key (E.50).

    Args:
        path: The file.
        error: Problems with paths relative to the document.
        raw: The TOML file's bytes, which give each key's line; anything else gives none.

    Returns:
        PolicyError: The same problems, each starting with the file name, as
        ``policies.toml:7: rules[0].action`` where the line is known.

    Raises:
        None
    """
    lines = key_lines(raw.decode("utf-8", "replace")) if isinstance(raw, bytes) else {}
    return PolicyError([
        PolicyIssue(f"{i.where(str(path), lines)}: {i.path}" if i.path else str(path), i.reason)
        for i in error.issues
    ])  # fmt: skip


def parse_policy_file(raw: bytes, source: str) -> Policy:
    """Check a TOML policies file, migrating an older one in memory (CFGM-007).

    Args:
        raw: File content.
        source: File name for display.

    Returns:
        Policy: The validated rules.

    Raises:
        PolicyError: If it is not TOML, states a version this release does
            not read, or any rule is invalid; paths are relative to the file.
    """
    try:
        data = tables(raw)
    except RecordsError as exc:
        raise PolicyError([PolicyIssue(exc.key, exc.reason)]) from None
    return parse_policy(data, source)


def content_problems(data: Mapping[str, Any]) -> Sequence[PolicyIssue]:
    """Check a policies file's content, as ``vakr config upgrade`` does before it writes.

    Args:
        data: The file's tables, from ``vakr.config.records.tables``.

    Returns:
        Sequence[PolicyIssue]: Every problem, with paths relative to the file.

    Raises:
        None
    """
    try:
        parse_policy(data, POLICIES_FILE)
    except PolicyError as exc:
        return exc.issues
    return ()


def load_policy_file(path: Path) -> Policy:
    """Read and validate a policies file.

    Args:
        path: File such as ``/etc/vakr/policies.toml``.

    Returns:
        Policy: The validated rules, with ``source`` set to the path.

    Raises:
        PolicyError: If the file is unreadable or any rule is invalid.
    """
    return load_policy_digest(path)[0]


def load_policy_digest(path: Path) -> tuple[Policy, str]:
    """Read and validate a policies file, and name the bytes read by their SHA-256 (SEC-018).

    Args:
        path: File such as ``/etc/vakr/policies.toml``.

    Returns:
        tuple[Policy, str]: The validated rules, and the hex digest of the
        bytes they came from, read once, so the digest names what was parsed.

    Raises:
        PolicyError: If the file is unreadable or any rule is invalid.
    """
    raw = _read(path)
    content = _document(path, raw) if _is_json(path) else raw
    try:
        if isinstance(content, bytes):
            policy = parse_policy_file(content, str(path))
        else:
            policy = parse_policy(content, str(path))
    except PolicyError as exc:
        raise _in_file(path, exc, content) from None
    return policy, hashlib.sha256(raw).hexdigest()


def load_facts_file(path: Path) -> tuple[InterfaceFacts, ...]:
    """Read and validate an interface-facts fixture.

    Args:
        path: TOML or JSON file with ``[[interfaces]]`` entries.

    Returns:
        tuple[InterfaceFacts, ...]: The interfaces, in file order.

    Raises:
        PolicyError: If the file is unreadable or any entry is invalid.
    """
    data = read_document(path)
    try:
        return parse_facts(data)
    except PolicyError as exc:
        raise _in_file(path, exc) from None
