"""hirdir's model catalog, and the model vakr recognizes from it (ADR-038 phase 1b, E.47).

The catalog lists the vendors and their models. vakr keeps a copy, from
hirdir's bundle (contract 1.2.0, D-21) or from ``catalog.toml`` where there is
no hirdir, and recognizes each device's model from what the device reports:
its PID (``entPhysicalModelName``), then a PID alias, then its ``sysObjectID``.
The vendor is the one whose enterprise number follows ``1.3.6.1.4.1.`` in the
``sysObjectID``. A PID is unique only within a vendor, so the PID and the alias
are looked up among that vendor's models when the vendor is known.

What vakr recognizes is an observation. It never changes hirdir's record, and
vakr never guesses: two models that fit equally well give no model.

Dependencies:
    dataclasses, enum, uuid: Frozen records.
    vakr.domain.errors, observed_identity: The refusal, and the enterprise number of a
        ``sysObjectID``.

Safety:
    Pure. Text compares trimmed and without regard to case, as the contract's rule.

Example:
    >>> from uuid import UUID
    >>> cisco = CatalogVendor(UUID(int=1), "Cisco", (), 9)
    >>> c9300 = CatalogEntry(UUID(int=2), cisco.hid, "C9300-48P", ("C9300-48P-A",))
    >>> found = recognize(ModelCatalog((cisco,), (c9300,)), " c9300-48p-a", "1.3.6.1.4.1.9.1.2494")
    >>> found.entry.pid, found.matched_by, found.vendor.name
    ('C9300-48P', <MatchedBy.ALIAS: 'alias'>, 'Cisco')
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from vakr.domain.errors import ValidationError
from vakr.domain.observed_identity import enterprise_number

MAX_CATALOG_ENTRIES = 20_000
"""Models in one catalog (E.47): twice the 10,000 of hirdir's own test, about 8 MB."""
MAX_CATALOG_VENDORS = 2_000
"""Vendors in one catalog (E.47)."""


@dataclass(frozen=True, slots=True)
class CatalogVendor:
    """A maker of devices.

    Attributes:
        hid: Its key in hirdir.
        name: Its name, such as ``Cisco``.
        aliases: Its other names, such as the text of ``entPhysicalMfgName``.
        enterprise_number: Its IANA Private Enterprise Number, such as 9.
    """

    hid: UUID
    name: str
    aliases: tuple[str, ...] = ()
    enterprise_number: int | None = None


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    """A model, and how vakr recognizes it.

    Attributes:
        hid: Its key in hirdir: what a device's ``catalog_entry_hid`` names.
        vendor_hid: Its vendor.
        pid: The maker's product ID.
        pid_aliases: Other spellings of the PID that a device gives.
        model_name: Its name for people.
        kind: What sort of thing it is, such as ``hardware``.
        type: Its type, from hirdir's own list, such as ``switch``.
        function: What a device of the model does by default, such as ``access``.
        sys_object_ids: Its ``sysObjectID`` values, dotted decimal.
    """

    hid: UUID
    vendor_hid: UUID
    pid: str
    pid_aliases: tuple[str, ...] = ()
    model_name: str | None = None
    kind: str | None = None
    type: str | None = None
    function: str | None = None
    sys_object_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ModelCatalog:
    """The whole catalog, each list in the order of its keys.

    Attributes:
        vendors: The vendors.
        entries: The models.
    """

    vendors: tuple[CatalogVendor, ...] = ()
    entries: tuple[CatalogEntry, ...] = ()


class MatchedBy(StrEnum):
    """How vakr recognized a model."""

    PID = "pid"
    ALIAS = "alias"
    SYS_OBJECT_ID = "sys_object_id"


@dataclass(frozen=True, slots=True)
class Recognized:
    """The model and the vendor that vakr recognizes; ``None`` where none fits.

    Attributes:
        vendor: The vendor of the enterprise number, else the model's vendor.
        entry: The model: its ``hid`` is the device's ``observed_catalog_entry_hid``.
        matched_by: How the model was found.
    """

    vendor: CatalogVendor | None = None
    entry: CatalogEntry | None = None
    matched_by: MatchedBy | None = None


def fold(text: str) -> str:
    """Return text as the catalog compares it: trimmed, and without regard to case.

    Args:
        text: The text.

    Returns:
        str: The folded text.

    Raises:
        None
    """
    return text.strip().casefold()


def _one[T](found: Sequence[T]) -> T | None:
    """Return the one item, or ``None`` for none or several: vakr never guesses.

    Args:
        found: The candidates.

    Returns:
        T | None: The single candidate.

    Raises:
        None
    """
    return found[0] if len(found) == 1 else None


def recognize(catalog: ModelCatalog, pid: str | None, sys_object_id: str | None) -> Recognized:
    """Recognize a device's model: by PID, then by a PID alias, then by ``sysObjectID``.

    Args:
        catalog: The catalog.
        pid: What the device reports as its model (``entPhysicalModelName``).
        sys_object_id: Its ``sysObjectID``.

    Returns:
        Recognized: The vendor and the model; each ``None`` where none fits.

    Raises:
        None
    """
    number = enterprise_number(sys_object_id)
    vendor = _one(
        [v for v in catalog.vendors if number is not None and v.enterprise_number == number]
    )
    mine = [e for e in catalog.entries if vendor is None or e.vendor_hid == vendor.hid]
    wanted, oid = fold(pid or ""), sys_object_id or ""
    for how, found in (
        (MatchedBy.PID, [e for e in mine if wanted and fold(e.pid) == wanted]),
        (MatchedBy.ALIAS, [e for e in mine if wanted and wanted in map(fold, e.pid_aliases)]),
        (MatchedBy.SYS_OBJECT_ID, [e for e in catalog.entries if oid and oid in e.sys_object_ids]),
    ):
        if (entry := _one(found)) is not None:
            maker = vendor or _one([v for v in catalog.vendors if v.hid == entry.vendor_hid])
            return Recognized(maker, entry, how)
    return Recognized(vendor)


def model_label(model_name: str | None, pid: str | None) -> str | None:
    """Name a model for people: its name and its PID, or either alone.

    Args:
        model_name: The model's name, such as ``Catalyst 9300``.
        pid: Its PID.

    Returns:
        str | None: Such as ``Catalyst 9300 (C9300-48P)``; ``None`` with neither.

    Raises:
        None
    """
    if model_name and pid:
        return f"{model_name} ({pid})"
    return model_name or pid


def ordered(catalog: ModelCatalog) -> ModelCatalog:
    """Return a catalog with each list in the order of its keys, as ``load`` gives it.

    Args:
        catalog: The catalog.

    Returns:
        ModelCatalog: The same records, ordered.

    Raises:
        ValidationError: If a model names a vendor that the catalog lacks.
    """
    known = {v.hid for v in catalog.vendors}
    if any(e.vendor_hid not in known for e in catalog.entries):
        raise ValidationError("a model of the catalog names a vendor that the catalog lacks")
    return ModelCatalog(tuple(sorted(catalog.vendors, key=lambda v: v.hid.bytes)),
                        tuple(sorted(catalog.entries, key=lambda e: e.hid.bytes)))  # fmt: skip
