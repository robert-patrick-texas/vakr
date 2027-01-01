"""Typed field readers for ``inventory.toml`` tables (11.4, blueprint 17.6).

Each reader trims strings first, because a stray trailing space must not
become a different DNS name or credential reference, then checks one kind
of value: a bounded single-line name, a tag or group label (the E.15 tag
rule), a duration within the E.18 policy limits, a UUID, a comment, or a
poll address. IP literals are written canonically, so ``2001:DB8::1`` and
``2001:db8::1`` are the same device address. Problems go to the shared
``TableReader`` issue list with their path.

Dependencies:
    vakr.policy.reader, settings: Typed reads and the E.18 limits.
    vakr.domain: Enums and the poll-address rule.

Safety:
    Pure: no I/O.

Example:
    >>> from vakr.policy.reader import TableReader
    >>> issues = []
    >>> address(TableReader({"address": " 2001:DB8::1 "}, "devices[0]", issues, {"address"}), None)
    '2001:db8::1'
"""

import ipaddress
import re
from collections.abc import Collection, Mapping
from enum import StrEnum
from uuid import UUID

from vakr.domain.addressing import require_poll_address
from vakr.domain.circuits import RATE_FIELDS
from vakr.domain.enums import AddressFamily
from vakr.domain.errors import ValidationError
from vakr.domain.hidden import typed_name
from vakr.domain.ids import parse_uuid
from vakr.domain.regions import MAX_NAME_LENGTH
from vakr.lifecycle.configmerge.values import parse_duration
from vakr.policy.reader import TableReader
from vakr.policy.settings import SETTING_LIMITS, format_seconds

MAX_NAME = MAX_NAME_LENGTH  # long enough for a FQDN; bounded so a pasted blob cannot become a name
MAX_COMMENT = 4_096

_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")  # the keyword tag rule (E.15)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

_FIELD = {"interval": "interval_s", "discovery_interval": "discovery_interval_s",
          "high_priority": "interest", "public_dashboard_eligible": "public_dashboard",
          **RATE_FIELDS}  # fmt: skip
"""Entry field of each key whose name differs; every other key names its field."""


class Stored(str):
    """A name read back from storage that an edit keeps; it is not judged again (E.41 #19, E.49).

    Records don't check for characters that can't be seen, look-alike spaces or NFC, so such a name
    still loads, and a source such as hirdir may decide it. Only a name that a person gives now is
    judged and put in NFC form; a kept name stays exactly as stored.
    """


def given_fields(
    table: object, keys: Collection[str] | None, allowed: Collection[str]
) -> frozenset[str]:
    """Name the entry fields a table wrote, for an import's change-only-what-is-given rule.

    Args:
        table: The table as loaded.
        keys: Keys present (a CSV header); ``None`` uses the table's own keys.
        allowed: Keys the table may hold.

    Returns:
        frozenset[str]: Entry field names, such as ``interval_s``.

    Raises:
        None
    """
    present = keys if keys is not None else (table if isinstance(table, Mapping) else ())
    return frozenset(_FIELD.get(str(k), str(k)) for k in present if k in allowed)


def name(
    r: TableReader, key: str, *, required: bool = False, limit: int = MAX_NAME, refers: bool = False
) -> str | None:
    """Read a trimmed single-line name of at most ``limit`` characters.

    Args:
        r: The table reader.
        key: Key name.
        required: Whether the key must be present.
        limit: Most characters.
        refers: The value names another record, which may be stored with a
            character that can't be seen (E.41 #19), so the value may hold one too. It is
            still read in NFC form, as the names of the same file are (E.49 #31).

    Returns:
        str | None: The name in NFC form, a kept ``Stored`` one as it is, or ``None``
        when absent or invalid.

    Raises:
        None
    """
    raw = r.text(key, required=required)
    value = None if raw is None else raw.strip()
    why = None
    if value and not isinstance(raw, Stored):
        value, why = typed_name(value)  # NFC before the length check (E.49 #30)
    if raw is not None and (not value or len(value) > limit or _CONTROL.search(value)):
        r.problem(key, f"must be 1-{limit} characters on one line")
        return None
    if why and not refers:
        r.problem(key, why)
        return None
    return value


def labels(r: TableReader, key: str) -> tuple[str, ...]:
    """Read a list of tag or group names, sorted and without repeats.

    Args:
        r: The table reader.
        key: Key name.

    Returns:
        tuple[str, ...]: Valid names in code-point order.

    Raises:
        None
    """
    names = tuple(sorted({n.strip() for n in r.strings(key)}))
    for name in names:
        if not _LABEL.fullmatch(name):
            r.problem(key, f"{name!r}: use 1-64 letters, digits, '.', '_', ':' or '-'")
    return tuple(n for n in names if _LABEL.fullmatch(n))


def names(r: TableReader, key: str) -> tuple[str, ...]:
    """Read a list of names of other records, such as collectors, sorted and without repeats.

    Args:
        r: The table reader.
        key: Key name.

    Returns:
        tuple[str, ...]: Names in code-point order.

    Raises:
        None
    """
    found = tuple(sorted({n.strip() for n in r.strings(key)}))
    if any(not n or len(n) > MAX_NAME or _CONTROL.search(n) for n in found):
        r.problem(key, f"each name must be 1-{MAX_NAME} characters on one line")
        return ()
    return found


def enum_value[E: StrEnum](r: TableReader, key: str, kind: type[E]) -> E | None:
    """Read one value of a string enum.

    Args:
        r: The table reader.
        key: Key name.
        kind: The enum.

    Returns:
        E | None: The member, or ``None`` when absent or invalid.

    Raises:
        None
    """
    value = r.choice(key, [m.value for m in kind])
    return None if value is None else kind(value)


def seconds(r: TableReader, key: str, setting: str) -> int | None:
    """Read a duration within the policy limits of ``setting`` (E.18).

    Args:
        r: The table reader.
        key: Key name.
        setting: Policy setting whose range applies.

    Returns:
        int | None: Whole seconds, or ``None`` when absent or invalid.

    Raises:
        None
    """
    text = r.text(key)
    if text is None:
        return None
    limit = SETTING_LIMITS[setting]
    try:
        seconds = parse_duration(text)
    except ValueError as exc:
        r.problem(key, str(exc))
        return None
    if not limit.low <= seconds <= limit.high or seconds != int(seconds):
        r.problem(key, f"must be whole seconds between {format_seconds(limit.low)} and "
                       f"{format_seconds(limit.high)}")  # fmt: skip
        return None
    return int(seconds)


def uuid_value(r: TableReader, key: str) -> UUID | None:
    """Read an optional explicit UUID.

    Args:
        r: The table reader.
        key: Key name.

    Returns:
        UUID | None: The UUID, or ``None`` when absent or invalid.

    Raises:
        None
    """
    text = r.text(key)
    if text is None:
        return None
    try:
        return parse_uuid(text.strip(), key)
    except ValidationError as exc:
        r.problem(key, str(exc))
        return None


def comment(r: TableReader) -> str:
    """Read a free-form comment of at most ``MAX_COMMENT`` characters.

    Args:
        r: The table reader.

    Returns:
        str: The comment, trimmed; empty when absent or invalid.

    Raises:
        None
    """
    text = (r.text("comment") or "").strip()
    if len(text) > MAX_COMMENT:
        r.problem("comment", f"at most {MAX_COMMENT} characters")
        return ""
    return text


def address(r: TableReader, family: AddressFamily | None, *, required: bool = True) -> str | None:
    """Read the poll address: a canonical IP literal or an RFC 1123 host name.

    Args:
        r: The table reader.
        family: The preferred family, if set.
        required: Whether the key must be present (an import row may omit it).

    Returns:
        str | None: The address, IP literals in canonical form.

    Raises:
        None
    """
    text = name(r, "address", required=required)
    if text is None:
        return None
    try:
        text = str(ipaddress.ip_address(text))
    except ValueError:
        text = text.lower()
    try:
        require_poll_address(text, family)
    except ValidationError as exc:
        r.problem("address", str(exc).removeprefix("poll_address "))
        return None
    return text
