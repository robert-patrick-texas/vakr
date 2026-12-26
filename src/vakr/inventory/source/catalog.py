"""hirdir's model catalog in a bundle: read it, and keep vakr's copy (ADR-038 phase 1b, E.47).

Contract 1.2.0 (D-21) adds two lists to the bundle, ``vendors`` and
``catalog_entries``. A bundle with neither, as hirdir 0.9.27 and earlier
write, leaves vakr's copy as it was. A retired vendor or model is left out:
vakr recognizes no retired model. Contract 1.4.0 gives each model its usual
``platform`` (D-10): vakr monitors without it, so it is known and passed over (E.50).

The pull keeps the copy in ``metadata.db``, so the peer copies it. It is not a
part of the plan: the collector reads the copy itself (E.49 #4).

Dependencies:
    re, uuid: The format's patterns and the keys.
    vakr.inventory.source.rows, values: Reading the bundle.
    vakr.domain.model_catalog: The records and their bounds.

Safety:
    A bundle whose catalog breaks the format is refused, with the place and the
    reason. A catalog over a limit is left out, and the pull keeps the last copy
    (E.49 #5). A message holds no value from the bundle.

Example:
    >>> from vakr.inventory.source.rows import Row, Seen
    >>> read_catalog(Row({"devices": []}, "", Seen())) is None
    True
"""

import re
from collections.abc import Sequence
from uuid import UUID

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome
from vakr.domain.ids import AuditEventId, new_id
from vakr.domain.model_catalog import CatalogEntry, CatalogVendor, ModelCatalog
from vakr.domain.plurals import counted
from vakr.inventory.source.rows import Row
from vakr.inventory.source.values import MAX_ID, hid, reference
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

LISTS = frozenset({"vendors", "catalog_entries"})
VENDOR_FIELDS = frozenset({"id", "hid", "origin", "updated_at", "record_status", "name", "aliases",
                           "enterprise_number"})  # fmt: skip
ENTRY_FIELDS = frozenset({"id", "hid", "origin", "updated_at", "record_status", "vendor_id", "pid",
                          "pid_aliases", "model_name", "kind", "type", "function", "platform",
                          "sys_object_ids"})  # fmt: skip
_OID = re.compile(r"1\.3\.6\.1\.4\.1\.[0-9]+(\.[0-9]+)*")
_ARC = 4_294_967_295
"""The largest enterprise number: an arc of an OID is 32 bits."""
_RETIRED = "retired"
_TEXTS = (("model_name", 200), ("kind", 100), ("type", 100), ("function", 100))
"""A model's optional texts, in the order of ``CatalogEntry``, with the format's longest."""
_WORDS = {"vendors": "vendors", "catalog_entries": "models"}
"""Each list's word for people."""


def over_lines(over: Sequence[tuple[str, int, int]]) -> list[str]:
    """Say that a catalog over a limit was left out, and the last copy kept (E.49 #5).

    Args:
        over: Each list over its limit, with its count and limit (``Bundle.catalog_over``).

    Returns:
        list[str]: Such as ``Catalog over 20,000 models: kept the last copy.``; empty for none.

    Raises:
        None
    """
    return [f"Catalog over {limit:,} {_WORDS[name]}: kept the last copy."
            for name, _, limit in over]  # fmt: skip


def _key(row: Row) -> UUID:
    """Read the key that vakr keeps a catalog record by: its ``hid``.

    Args:
        row: The record.

    Returns:
        UUID: hirdir's key.

    Raises:
        BundleError: If it is missing or not such a key.
    """
    if (key := hid(row)) is None:
        raise row.error("hid", "is missing; vakr keeps the catalog by hirdir's key")
    return UUID(key)


def _texts(row: Row, name: str, limit: int, oids: bool = False) -> tuple[str, ...]:
    """Read a list of text, such as a model's aliases.

    Args:
        row: The record.
        name: The field.
        limit: Longest text, in characters.
        oids: Whether each text must be a ``sysObjectID``.

    Returns:
        tuple[str, ...]: The texts, in order; empty when the list is left out.

    Raises:
        BundleError: If an item is not such a text.
    """
    found = row.items(name)
    if not all(isinstance(t, str) and 0 < len(t) <= limit and (not oids or _OID.fullmatch(t))
               for t in found):  # fmt: skip
        what = "sysObjectIDs that begin 1.3.6.1.4.1.," if oids else "text,"
        raise row.error(name, f"must be a list of {what} each 1 to {limit} characters long")
    return tuple(str(t) for t in found)


def _number(row: Row) -> int | None:
    """Read a vendor's enterprise number.

    Args:
        row: The vendor.

    Returns:
        int | None: The number; ``None`` when it is left out or ``null``.

    Raises:
        BundleError: If it is not a whole number from 0 to 4,294,967,295.
    """
    value = row.value("enterprise_number")
    if value is not None and (type(value) is not int or not 0 <= value <= _ARC):
        raise row.error("enterprise_number", f"must be a whole number from 0 to {_ARC:,}")
    return value


def read_catalog(top: Row) -> ModelCatalog | None:
    """Read the catalog of a bundle.

    Args:
        top: The bundle; its keys were gathered (``bundle._read_keys``).

    Returns:
        ModelCatalog | None: The vendors and models that are not retired; ``None`` when
        the bundle gives neither list.

    Raises:
        BundleError: If a record breaks the format, or names a vendor that is not there.
    """
    if not top.given(LISTS):
        return None
    vendors, keys = [], {}
    for row in top.rows("vendors"):
        row.note_unknown(VENDOR_FIELDS)
        vendor = CatalogVendor(_key(row), row.required("name", 200), _texts(row, "aliases", 200),
                               _number(row))  # fmt: skip
        if row.value("record_status") != _RETIRED:
            vendors.append(vendor)
            keys[row.required("id", MAX_ID)] = vendor.hid
    entries = []
    for row in top.rows("catalog_entries"):
        row.note_unknown(ENTRY_FIELDS)
        made_by = row.required("vendor_id", MAX_ID)
        reference(row, "vendor_id", "vendors")  # a full bundle holds the vendor
        key, pid, aliases = _key(row), row.required("pid", 100), _texts(row, "pid_aliases", 100)
        said = [row.text(name, limit) for name, limit in _TEXTS]
        oids = _texts(row, "sys_object_ids", 200, oids=True)
        if made_by in keys and row.value("record_status") != _RETIRED:
            entries.append(CatalogEntry(key, keys[made_by], pid, aliases, *said, oids))
    return ModelCatalog(tuple(vendors), tuple(entries))


def keep_catalog(factory: MetadataUnitOfWorkFactory, catalog: ModelCatalog, actor: str,
                 clock: Clock) -> bool:  # fmt: skip
    """Keep a bundle's catalog as vakr's copy, with an audit event when it changed.

    Args:
        factory: Opens units of work.
        catalog: The catalog that the bundle gives.
        actor: Who pulled, such as ``timer:vakr-inventory``.
        clock: Time source.

    Returns:
        bool: Whether the copy changed.

    Raises:
        DomainError: From storage; the copy stays as it was.
    """
    with factory() as uow:
        if not uow.model_catalog.replace(catalog):
            return False
        summary = (
            f"{counted(len(catalog.vendors), 'vendor')}, {counted(len(catalog.entries), 'model')}"
        )
        uow.audit.append(AuditEvent(new_id(AuditEventId), clock.now_utc(), actor,
                                    "inventory.source.catalog", "inventory", None,
                                    AuditOutcome.SUCCESS, summary))  # fmt: skip
        uow.commit()
    return True
