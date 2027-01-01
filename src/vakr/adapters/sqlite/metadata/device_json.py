"""The parts of a device stored as JSON: what hirdir declares, and the choices (E.46, E.83).

``specs_inventory`` maps a device to its row. Two of its columns hold a
list that no query reads inside, so each is one JSON text that travels to
the peer with its row: ``declared_members`` (ADR-038) and
``collector_choices`` (ADR-042). ``NULL`` stands for an empty list.

Dependencies:
    json, sqlite3.
    vakr.adapters.sqlite.encoding: UUID and time values.
    vakr.domain: The records.

Safety:
    Decoding builds frozen domain records, whose own checks refuse a
    damaged value.

Example:
    >>> encode_choices(()) is None, decode_choices(None)
    (True, ())
"""

import json
import sqlite3
from uuid import UUID

from vakr.adapters.sqlite.encoding import decode_time, encode_time, optional_blob, optional_uuid
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.hardware import DeclaredHardware, DeclaredMember
from vakr.domain.ids import CollectorId
from vakr.domain.json_values import canonical_json

_MEMBER_KEYS = ("position", "role", "serial_number", "pid", "name")


def encode_choices(choices: tuple[CollectorChoice, ...]) -> str | None:
    """Encode what a person chose for each collector (MPOS-009).

    Args:
        choices: The device's choices.

    Returns:
        str | None: Canonical JSON, or ``None`` for none.

    Raises:
        None
    """
    found = [{"collector": str(c.collector), "mode": c.mode.value, "since": encode_time(c.since),
              "before": [[mode.value, encode_time(since)] for mode, since in c.before]}
             for c in choices]  # fmt: skip
    return canonical_json(found).decode() if found else None


def decode_choices(text: str | None) -> tuple[CollectorChoice, ...]:
    """Decode what a person chose for each collector.

    Args:
        text: The stored JSON, or ``None``.

    Returns:
        tuple[CollectorChoice, ...]: The choices.

    Raises:
        ValueError: If a stored value breaks a domain rule.
    """
    if text is None:
        return ()
    return tuple(
        CollectorChoice(
            CollectorId(UUID(c["collector"])), CollectorMode(c["mode"]), decode_time(c["since"]),
            tuple((CollectorMode(mode), decode_time(at)) for mode, at in c.get("before", ())),
        )
        for c in json.loads(text)
    )  # fmt: skip


def _uuid_text(text: str | None) -> UUID | None:
    """Read a UUID kept as text in a JSON column.

    Args:
        text: Canonical UUID text, or ``None``.

    Returns:
        UUID | None: The UUID.

    Raises:
        ValueError: If the text is no UUID.
    """
    return None if text is None else UUID(text)


def encode_declared(h: DeclaredHardware) -> tuple[object, ...]:
    """Encode what hirdir declares of the hardware (ADR-038).

    Args:
        h: The declared hardware.

    Returns:
        tuple[object, ...]: Values in the order of the ``declared_*`` columns;
        the members as canonical JSON, or ``NULL`` for none.

    Raises:
        None
    """
    members = [{"hid": None if m.hid is None else str(m.hid),
                **{k: getattr(m, k) for k in _MEMBER_KEYS}} for m in h.members]  # fmt: skip
    return (
        h.vendor, h.pid, h.model_name, optional_blob(h.catalog_entry_hid), h.kind, h.type,
        h.function, h.serial_number, h.expected_members,
        canonical_json(members).decode() if members else None,
    )  # fmt: skip


def decode_declared(r: sqlite3.Row) -> DeclaredHardware:
    """Decode what hirdir declares of the hardware.

    Args:
        r: The device row.

    Returns:
        DeclaredHardware: The declared fields.

    Raises:
        ValueError: If a stored value breaks a domain rule.
    """
    text = r["declared_members"]
    members = tuple(
        DeclaredMember(_uuid_text(m["hid"]), **{k: m[k] for k in _MEMBER_KEYS})
        for m in (json.loads(text) if text else ())
    )
    return DeclaredHardware(
        r["declared_vendor"], r["declared_pid"], r["declared_model_name"],
        optional_uuid(r["catalog_entry_hid"]), r["declared_kind"], r["declared_type"],
        r["declared_function"], r["declared_serial_number"], r["expected_members"], members,
    )  # fmt: skip
