"""Read a bundle whole, and tell whether vakr may pull it (META-017, ADR-037, blueprint E.43).

Two layers. ``read_bundle`` takes any bundle of the shared format, whoever
wrote it and for whom. ``check_pull`` refuses the ones that a pull may not
take: those of another producer or for another reader, and those that don't
hold everything. Whether a bundle is older than the last one applied is for the
pull to say, from ``Bundle.generated_at``.

What vakr takes is checked, and so is every reference in it. What vakr passes
over (locations, clusters, interfaces, links, observations) is not, but for the
keys that other records name: a mistake there changes nothing in vakr, so it
stops no pull. A stack's group is read: its units are the device's (ADR-038).
So is the model catalog (ADR-038 phase 1b, E.47).

Dependencies:
    decimal, json, re: Parsing, with each rate exactly as written.
    vakr.inventory.parse: The bounds of an inventory (E.26).
    vakr.inventory.source.places, devices, circuits: The readers.

Safety:
    Pure: bytes in, records out. The size is checked before anything is parsed,
    and the counts before anything is read. A bundle is refused at its first
    mistake, with the place and the reason. A message holds no value from the
    bundle but the name of a system, whose form was checked.

Example:
    >>> read_bundle(b'{"contract": "netops/exchange/2"}')
    Traceback (most recent call last):
    vakr.inventory.source.rows.BundleError: contract: is version 2 of the format; vakr reads 1
"""

import json
import re
from collections.abc import Iterator
from decimal import Decimal
from typing import NoReturn

from vakr.domain.model_catalog import MAX_CATALOG_ENTRIES, MAX_CATALOG_VENDORS
from vakr.domain.regions import MAX_REGIONS
from vakr.inventory.parse import MAX_ANNOTATIONS, MAX_DEVICES, MAX_SITES
from vakr.inventory.source.catalog import LISTS as CATALOG_LISTS
from vakr.inventory.source.catalog import read_catalog
from vakr.inventory.source.circuits import read_circuits
from vakr.inventory.source.devices import read_devices, read_tombstones
from vakr.inventory.source.places import read_operators, read_regions, read_sites
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.rows import BundleError, Row, Seen, harmless
from vakr.inventory.source.values import MAX_ID, hid, moment, system

MAX_BUNDLE_BYTES = 32 * 1024 * 1024
"""Largest bundle (E.43). A pull reads one byte more at most, to know."""
MAX_RECORDS = {
    "regions": MAX_REGIONS, "sites": MAX_SITES, "devices": MAX_DEVICES, "circuits": MAX_ANNOTATIONS,
    "vendors": MAX_CATALOG_VENDORS, "catalog_entries": MAX_CATALOG_ENTRIES,
}  # fmt: skip
"""Most records of each kind that vakr takes (E.43)."""

PRODUCER = "hirdir"
"""The one system that vakr takes its inventory from (ADR-037)."""
FULL, CHANGES = "full", "changes"

NAMED = (
    "regions", "sites", "locations", "operators", "device_groups", "devices", "carrier_networks",
    "circuits", "vendors", "catalog_entries",
)  # fmt: skip
"""The lists whose keys are checked, because a record that vakr takes may name them."""
TOP_FIELDS = frozenset({
    "contract", "contract_version", "producer", "generated_at", "mode", "audience", "since",
    "cursor", *NAMED, "interfaces", "links", "device_observations", "interface_observations",
    "neighbor_observations", "tombstones",
})  # fmt: skip
"""The bundle's own fields."""
PRODUCER_FIELDS = frozenset({"system", "version", "instance", "time_zone"})

_CONTRACT = re.compile(r"netops/exchange/([0-9]{1,9})")
_VERSION = re.compile(r"1\.[0-9]+\.[0-9]+")


def read_bundle(data: bytes) -> Bundle:
    """Read a bundle of the shared format, version 1.x.

    Args:
        data: The bundle as it was received.

    Returns:
        Bundle: What vakr takes from it.

    Raises:
        BundleError: If it is too large, cut off, or breaks the format.
    """
    seen = Seen()
    top = Row(_parsed(data), "", seen)
    version = _require_version(top)
    top.note_unknown(TOP_FIELDS)
    mode = harmless(top.required("mode", MAX_ID))
    if mode == CHANGES:
        top.required("since", MAX_BUNDLE_BYTES)
    seen.whole = mode != CHANGES
    by = top.child("producer")
    if by is None:
        raise top.error("producer", "is missing or empty")
    by.note_unknown(PRODUCER_FIELDS)
    over = _read_keys(top)
    operators = read_operators(top)
    return Bundle(
        producer=system(by, "system"),
        version=by.required("version", MAX_ID),
        generated_at=moment(top, "generated_at"),
        mode=mode,
        audience=system(top, "audience") if top.given(frozenset({"audience"})) else None,
        regions=read_regions(top),
        sites=read_sites(top),
        operators=operators,
        devices=read_devices(top, {one.id: one.label for one in operators}),
        circuits=read_circuits(top),
        tombstones=read_tombstones(top),
        catalog=None if over else read_catalog(top),
        catalog_over=over,
        unknown=tuple(seen.unknown),
        contract_version=version,
    )


def _parsed(data: bytes) -> object:
    """Parse the JSON of a bundle.

    Args:
        data: The bytes.

    Returns:
        object: The value, its decimals exact.

    Raises:
        BundleError: If there are too many bytes, they are not one JSON value, or an
            object has a field twice.
    """
    if len(data) > MAX_BUNDLE_BYTES:
        raise BundleError("", f"is larger than {MAX_BUNDLE_BYTES // 1024**2} MiB")
    try:
        return json.loads(data.decode("utf-8"), parse_float=Decimal, parse_constant=_no_number,
                          object_pairs_hook=_object)  # fmt: skip
    except BundleError:
        raise
    except ValueError, ArithmeticError, RecursionError:
        # Not chained: the parser's error holds the whole text.
        raise BundleError("", "is not whole JSON; it may have been cut off") from None


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Build one JSON object, and refuse a field that stands in it twice.

    Python would take the last one in silence, and another reader the first.

    Args:
        pairs: The fields, in order.

    Returns:
        dict[str, object]: The object.

    Raises:
        BundleError: If two fields have one name.
    """
    found = dict(pairs)
    if len(found) != len(pairs):
        raise BundleError("", "has a JSON object with one field twice")
    return found


def _no_number(_: str) -> NoReturn:
    """Refuse ``NaN`` and ``Infinity``, which Python reads and JSON doesn't have.

    Args:
        _: The word.

    Returns:
        NoReturn: Never.

    Raises:
        ValueError: Always.
    """
    raise ValueError


def _require_version(top: Row) -> str:
    """Refuse what is not a bundle of version 1.x of the shared format.

    Args:
        top: The bundle.

    Returns:
        str: The exact version, such as ``1.1.0``.

    Raises:
        BundleError: If it is something else, or another major version.
    """
    contract = _CONTRACT.fullmatch(top.required("contract", MAX_ID))
    if contract is None:
        raise top.error("contract", "is not the shared format netops/exchange/1")
    if int(contract[1]) != 1:
        raise top.error("contract", f"is version {int(contract[1])} of the format; vakr reads 1")
    if not _VERSION.fullmatch(version := top.required("contract_version", MAX_ID)):
        raise top.error("contract_version", "is not a version 1.x.y of the format")
    return version


def _read_keys(top: Row) -> tuple[tuple[str, int, int], ...]:
    """Gather the keys of the records, so that a reference can be checked.

    Args:
        top: The bundle; its ``seen.ids`` is filled.

    Returns:
        tuple[tuple[str, int, int], ...]: Each list of the catalog that holds more than
        vakr takes, with its count and its limit. The pull then keeps its last copy of the
        catalog and takes the rest (E.49 #5): the bundle's size bounds what was parsed.

    Raises:
        BundleError: If another list holds too many records, or a key stands twice.
    """
    hids: set[str] = set()
    over = []
    for name in NAMED:
        if (count := len(top.items(name))) > MAX_RECORDS.get(name, MAX_BUNDLE_BYTES):
            if name not in CATALOG_LISTS:
                raise top.error(name, f"holds more than {MAX_RECORDS[name]:,} records")
            over.append((name, count, MAX_RECORDS[name]))
            continue
        ids: set[str] = set()
        for row in top.rows(name):
            key = row.required("id", MAX_ID)
            if key in ids:
                raise row.error("id", "is the key of an earlier record too")
            ids.add(key)
            shared = hid(row)
            if shared is None or name == "device_groups":  # a stack is in both lists
                continue
            if shared in hids:
                raise row.error("hid", "is the key of an earlier record too")
            hids.add(shared)
        top.seen.ids[name] = frozenset(ids)
    return tuple(over)


def check_pull(bundle: Bundle, audience: str) -> None:
    """Refuse a bundle that a pull may not take (E.43 #2).

    Afterwards each record's ``id`` is its ``hid``, every reference is a ``hid``,
    and no record is both there and ended: hirdir promises all three.

    Args:
        bundle: The bundle.
        audience: The short name that vakr has in hirdir.

    Returns:
        None

    Raises:
        BundleError: If the bundle is another producer's, is for another reader,
            doesn't hold everything, or breaks one of hirdir's promises.
    """
    if bundle.producer != PRODUCER:
        raise BundleError("producer.system", f"is {bundle.producer}; vakr reads only {PRODUCER}")
    if bundle.mode != FULL:
        raise BundleError("mode", f"is not {FULL}: the bundle doesn't hold every record")
    if bundle.audience is None:
        raise BundleError("audience", f"is missing: the bundle was not written for {audience}")
    if bundle.audience != audience:
        raise BundleError("audience", f"is {bundle.audience}, not {audience}")
    held = set()
    for place, entity, key, its_hid in _keys(bundle):
        if its_hid != key:
            raise BundleError(f"{place}.hid", "is not the same as the id")
        if (entity, key) in held:
            raise BundleError(f"{place}.id", "is in the bundle already, as a record or as ended")
        held.add((entity, key))


def _keys(bundle: Bundle) -> Iterator[tuple[str, str, str, str | None]]:
    """List the key of each record, then of each one that ended.

    Args:
        bundle: The bundle.

    Yields:
        tuple[str, str, str, str | None]: The place, the kind of record, the ``id``
        and the ``hid``.

    Raises:
        None
    """
    records = {"region": bundle.regions, "site": bundle.sites, "operator": bundle.operators,
               "device": bundle.devices, "circuit": bundle.circuits}  # fmt: skip
    for entity, found in records.items():
        for i, one in enumerate(found):
            yield f"{entity}s[{i}]", entity, one.id, one.hid
    for i, ended in enumerate(bundle.tombstones):
        yield f"tombstones[{i}]", ended.entity, ended.id, ended.hid
