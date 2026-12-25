#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = ["jsonschema>=4.25"]
# ///
"""Check, document, draw and diff the network operations exchange contract.

The contract is one JSON Schema file, contract/netops-exchange.schema.json. It is the
authoritative model. Everything else is checked against it or generated from it:

- check      the schema, its conventions, the interface-name vectors, the example
             bundles, the crosswalk's coverage, and that generated files are current.
- validate   one or more bundle files, as a producer (--strict) or a consumer.
- generate   docs/dictionary.md, docs/crosswalk.md and docs/diagram/er.mmd from the schema and
             contract/crosswalk.json.
- render     docs/diagram/er.svg from docs/diagram/er.mmd with mermaid-cli (mmdc).
- diff       two versions of the schema: classify each change and fail when the
             version bump is too small for it.
- devices    a bundle's devices as CSV, one row for each device that a tool can connect
             to (D-24).

Example:
    uv run tools/contract.py check
    uv run tools/contract.py validate --strict contract/examples/valid/*.json
    uv run tools/contract.py diff old.schema.json contract/netops-exchange.schema.json
    uv run tools/contract.py devices bundle.json > devices.csv
"""

from __future__ import annotations

import argparse
import copy
import csv
import datetime as dt
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import zoneinfo
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "contract"
SCHEMA = CONTRACT / "netops-exchange.schema.json"
NAMES = CONTRACT / "interface-names.json"
CROSSWALK = CONTRACT / "crosswalk.json"
EXAMPLES = CONTRACT / "examples"
DOCS = ROOT / "docs"
DICTIONARY = DOCS / "dictionary.md"
CROSSWALK_MD = DOCS / "crosswalk.md"
ER_MMD = DOCS / "diagram" / "er.mmd"
ER_SVG = DOCS / "diagram" / "er.svg"
IDENTITY = ("id", "hid", "origin", "external_ids", "updated_at", "record_status")
PROJECTS = ("hirdir", "vakr", "sunstone", "karvi", "lldp-runner")
STATUS = {
    "I": "",
    "T": " (untested)",
    "D": " (documented only)",
    "P": " (planned)",
    "V": " (derived)",
    "U": " (unverified)",
}
LIST_OF = {
    "Region": "regions",
    "Site": "sites",
    "Location": "locations",
    "Operator": "operators",
    "Vendor": "vendors",
    "CatalogEntry": "catalog_entries",
    "DeviceGroup": "device_groups",
    "Device": "devices",
    "Interface": "interfaces",
    "CarrierNetwork": "carrier_networks",
    "Circuit": "circuits",
    "Link": "links",
    "DeviceObservation": "device_observations",
    "InterfaceObservation": "interface_observations",
    "NeighborObservation": "neighbor_observations",
    "Tombstone": "tombstones",
}

Json = dict[str, Any]


def load(path: Path) -> Any:
    """Read a JSON file.

    Args:
        path: The file to read.

    Returns:
        The parsed JSON value.

    Raises:
        OSError: If the file cannot be read.
        json.JSONDecodeError: If the file is not JSON.
    """
    return json.loads(path.read_text(encoding="utf-8"))


# --- The interface-name rule -------------------------------------------------------


def interface_key(name: str, table: list[Json]) -> str:
    """Return an interface name in the one comparison form (P-331, interface-names.json).

    Args:
        name: The interface name as written, such as "Gi0/0/1".
        table: The "types" list of interface-names.json.

    Returns:
        The comparison form, such as "gigabitethernet0/0/1".

    Raises:
        None.

    Example:
        >>> interface_key(" GigabitEthernet 1/0/1", load(NAMES)["types"])
        'gigabitethernet1/0/1'
    """
    flat = re.sub(r"\s+", "", name).lower()
    match = re.match(r"^([^0-9]*)(.*)$", flat)
    prefix, rest = (match.group(1), match.group(2)) if match else (flat, "")
    for entry in table:
        if prefix == entry["canonical"] or prefix in entry["short"] + entry["aliases"]:
            return entry["canonical"] + rest
    return flat


# --- Schema helpers ------------------------------------------------------------------


def entities(schema: Json) -> dict[str, Json]:
    """Return the definitions that describe an entity (they carry x-entity).

    Args:
        schema: The contract schema.

    Returns:
        Entity name to its definition, in file order.

    Raises:
        None.
    """
    return {k: v for k, v in schema["$defs"].items() if "x-entity" in v}


def resolve(schema: Json, prop: Json) -> Json:
    """Merge a property with the definition it refers to, the property's keys winning.

    Args:
        schema: The contract schema.
        prop: A property schema, perhaps with $ref or a oneOf of a $ref and null.

    Returns:
        A flat view of the property for documentation.

    Raises:
        None.
    """
    base: Json = {}
    ref = prop.get("$ref")
    if ref is None:
        for option in prop.get("oneOf", []):
            if "$ref" in option:
                ref = option["$ref"]
    if ref:
        name = ref.split("/")[-1]
        base = dict(resolve(schema, schema["$defs"][name]))
        base.setdefault("x-def", name)
        if "oneOf" in prop:
            base["nullable"] = True
    return base | {k: v for k, v in prop.items() if k != "$ref"}


def embedded_target(schema: Json, prop: Json) -> str | None:
    """Return the embedded entity a property holds, alone or in a list, if any.

    Args:
        schema: The contract schema.
        prop: A property schema.

    Returns:
        The entity name, or None.

    Raises:
        None.
    """
    refs = [prop.get("$ref"), prop.get("items", {}).get("$ref")]
    refs += [o.get("$ref") for o in prop.get("oneOf", [])]
    for ref in filter(None, refs):
        name = ref.split("/")[-1]
        if schema["$defs"][name].get("x-entity", {}).get("embedded_in"):
            return name
    return None


def ref_fields(schema: Json, entity: str) -> Iterator[tuple[tuple[str, ...], str]]:
    """Yield the reference fields of an entity, embedded parts included.

    Args:
        schema: The contract schema.
        entity: The entity's name.

    Yields:
        (path, target entity) pairs, such as (("a", "device_id"), "Device").

    Raises:
        None.
    """
    for field, prop in schema["$defs"][entity]["properties"].items():
        if "x-ref" in prop:
            yield (field,), prop["x-ref"]["entity"]
        inner = embedded_target(schema, prop)
        if inner:
            for path, target in ref_fields(schema, inner):
                yield (field, *path), target


def type_text(prop: Json) -> str:
    """Describe a property's type and constraints in a few words.

    Args:
        prop: A resolved property schema.

    Returns:
        Text such as "string, max 40" or "one of: a, z".

    Raises:
        None.
    """
    named = {
        "Timestamp": "UTC time, RFC 3339, ending in Z",
        "Hid": "HID: UUIDv7, lower case",
        "TimeZone": "IANA zone name",
        "IpAddress": "IP address literal",
        "Latitude": "number, -90 to 90",
        "Longitude": "number, -180 to 180",
        "Mbps": "number >= 0, at most two decimals",
    }
    if prop.get("x-def") in named:
        return named[prop["x-def"]]
    if "enum" in prop:
        values = [str(v) for v in prop["enum"] if v is not None]
        return "one of: " + ", ".join(f"`{v}`" for v in values)
    if "const" in prop:
        return f"`{prop['const']}`"
    kind = prop.get("type", "object")
    kind = [k for k in kind if k != "null"] if isinstance(kind, list) else [kind]
    parts = ["/".join(kind)]
    if kind == ["array"]:
        item = prop.get("items", {}).get("$ref", "").split("/")[-1]
        parts = [f"list of {item}" if item else "list"]
    if "pattern" in prop and "format" not in prop and prop.get("type") == "string":
        parts.append("pattern")
    for key, word in (("minLength", "min"), ("maxLength", "max"), ("minimum", ">="), ("maximum", "<=")):
        if key in prop:
            parts.append(f"{word} {prop[key]}")
    return ", ".join(parts)


def nullable(prop: Json) -> bool:
    """Tell whether a property may be null.

    Args:
        prop: A resolved property schema.

    Returns:
        True when null is allowed.

    Raises:
        None.
    """
    kind = prop.get("type")
    return (
        bool(prop.get("nullable"))
        or (isinstance(kind, list) and "null" in kind)
        or None in prop.get("enum", [0])
        or any(o.get("type") == "null" for o in prop.get("oneOf", []))
    )


# --- Validation of bundles ------------------------------------------------------------


def relax(node: Any) -> Any:
    """Drop every additionalProperties: false, for a consumer's tolerant reading.

    Args:
        node: A schema or part of one.

    Returns:
        A copy that accepts unknown fields.

    Raises:
        None.
    """
    if isinstance(node, dict):
        return {k: relax(v) for k, v in node.items() if not (k == "additionalProperties" and v is False)}
    if isinstance(node, list):
        return [relax(v) for v in node]
    return node


def schema_errors(bundle: Json, schema: Json, strict: bool) -> list[str]:
    """Validate a bundle against the schema.

    Args:
        bundle: The bundle.
        schema: The contract schema.
        strict: True for a producer: unknown fields fail.

    Returns:
        One line per error, with its JSON path.

    Raises:
        None.
    """
    checked = schema if strict else relax(copy.deepcopy(schema))
    validator = Draft202012Validator(checked, format_checker=FormatChecker())
    return [
        f"schema {e.json_path}: {e.message}"
        for e in sorted(validator.iter_errors(bundle), key=lambda e: e.json_path)
    ]


def records(bundle: Json, entity: str) -> list[Json]:
    """Return the records of one entity in a bundle.

    Args:
        bundle: The bundle.
        entity: The entity's name.

    Returns:
        Its list, or an empty list.

    Raises:
        None.
    """
    return bundle.get(LIST_OF[entity], [])


def dig(record: Json, path: tuple[str, ...]) -> list[Any]:
    """Follow a path of keys into a record, through every item of a list on the way.

    Args:
        record: A record.
        path: Keys to follow.

    Returns:
        The values found, without any that is missing or null.

    Raises:
        None.
    """
    found: list[Any] = [record]
    for key in path:
        steps = [value.get(key) for value in found if isinstance(value, dict)]
        found = [v for step in steps for v in (step if isinstance(step, list) else [step])]
    return [value for value in found if value is not None]


def check_keys(bundle: Json, schema: Json) -> list[str]:
    """Check that ids are unique, hids are unique, and references resolve.

    Args:
        bundle: The bundle.
        schema: The contract schema.

    Returns:
        One line per error. In a changes bundle an unresolved reference is a warning,
        prefixed with "warning".

    Raises:
        None.
    """
    errors: list[str] = []
    ids = {name: {r.get("id") for r in records(bundle, name)} for name in LIST_OF}
    owners: dict[str, str] = {}
    for name in LIST_OF:
        seen: set[str] = set()
        for rec in records(bundle, name):
            rid = rec.get("id")
            if rid is not None and name != "Tombstone":
                if rid in seen:
                    errors.append(f"key: two {name} records have id {rid!r}")
                seen.add(rid)
            hid = rec.get("hid")
            if hid and name != "Tombstone":
                if hid in owners and not stack_pair(owners[hid], name):
                    errors.append(f"key: hid {hid} is on a {owners[hid]} and a {name}")
                owners[hid] = name
            for path, target in ref_fields(schema, name) if name in entities(schema) else []:
                for value in dig(rec, path):
                    if value in ids[target]:
                        continue
                    level = "warning" if bundle.get("mode") == "changes" else "reference"
                    errors.append(
                        f"{level}: {name} {rec.get('id')!r} {'.'.join(path)} = "
                        f"{value!r} names no {target} in the bundle"
                    )
    return errors


def stack_pair(first: str, second: str) -> bool:
    """Tell whether two entities may share one hid (a stack is a device and a group).

    Args:
        first: One entity name.
        second: The other entity name.

    Returns:
        True for a Device and a DeviceGroup.

    Raises:
        None.
    """
    return {first, second} == {"Device", "DeviceGroup"}


def check_values(bundle: Json, table: list[Json]) -> list[str]:
    """Check the rules JSON Schema cannot express on single values and pairs.

    Args:
        bundle: The bundle.
        table: The interface-name types.

    Returns:
        One line per error.

    Raises:
        None.
    """
    errors: list[str] = []
    codes: dict[str, str] = {}
    for site in bundle.get("sites", []):
        key = site["code"].casefold()
        if key in codes:
            errors.append(f"unique: sites {codes[key]!r} and {site['id']!r} share code {site['code']!r}")
        codes[key] = site["id"]
    ecids: set[str] = set()
    for circuit in bundle.get("circuits", []):
        ecid = circuit.get("enterprise_circuit_id")
        if ecid and ecid in ecids:
            errors.append(f"unique: two circuits have enterprise_circuit_id {ecid!r}")
        ecids.add(ecid or "")
    ports: set[tuple[str, str]] = set()
    for port in bundle.get("interfaces", []):
        want = interface_key(port["name"], table)
        if port["name_key"] != want:
            errors.append(
                f"name_key: interface {port['id']!r} has {port['name_key']!r}, the rule gives {want!r}"
            )
        pair = (port["device_id"], port["name_key"])
        if pair in ports:
            errors.append(f"unique: device {pair[0]!r} has two interfaces {pair[1]!r}")
        ports.add(pair)
    errors += check_places(bundle)
    errors += check_sides(bundle)
    errors += check_members(bundle)
    errors += check_catalog(bundle)
    errors += check_times(bundle)
    errors += check_rates(bundle)
    errors += check_addresses(bundle)
    for link in bundle.get("links", []):
        ends = [(e["device_id"], interface_key(e["interface"], table)) for e in (link["a"], link["b"])]
        if ends[0] == ends[1]:
            errors.append(f"link: {link['id']!r} has the same port at both ends")
    return errors


def check_places(bundle: Json) -> list[str]:
    """Check registrations, places that disagree, and parents that form a cycle.

    Args:
        bundle: The bundle.

    Returns:
        One line per error.

    Raises:
        None.
    """
    errors: list[str] = []
    locations = {loc["id"]: loc for loc in bundle.get("locations", [])}
    for loc in locations.values():
        parent = locations.get(loc.get("parent_id") or "")
        if parent and parent["site_id"] != loc["site_id"]:
            errors.append(f"place: location {loc['id']!r} and its parent are at different sites")
    for rec in bundle.get("devices", []) + bundle.get("device_groups", []):
        systems = [r["system"] for r in rec.get("registrations", [])]
        if len(systems) != len(set(systems)):
            errors.append(f"unique: {rec['id']!r} has two registrations with one system")
    for dev in bundle.get("devices", []):
        loc = locations.get(dev.get("location_id") or "")
        if loc and dev.get("site_id") and loc["site_id"] != dev["site_id"]:
            errors.append(
                f"place: device {dev['id']!r} is at site {dev['site_id']!r} but its location is not"
            )
    for kind in ("regions", "locations"):
        parents = {r["id"]: r.get("parent_id") for r in bundle.get(kind, [])}
        for start, first in parents.items():
            node, steps = first, 0
            while node and steps <= len(parents):
                if node == start:
                    errors.append(f"place: {kind} {start!r} is its own ancestor")
                    break
                node, steps = parents.get(node), steps + 1
    return errors


def check_sides(bundle: Json) -> list[str]:
    """Check that a circuit's side ends in one kind of place, and names a device once.

    Args:
        bundle: The bundle.

    Returns:
        One line per error.

    Raises:
        None.
    """
    errors: list[str] = []
    for circuit in bundle.get("circuits", []):
        for side in ("a", "z"):
            end = circuit.get(side) or {}
            if end.get("carrier_network_id") and (end.get("site_id") or end.get("location_id")):
                errors.append(f"side: circuit {circuit['id']!r} {side} names a carrier network and a place")
            devices = dig(end, ("device_id",)) + dig(end, ("other_devices", "device_id"))
            if len(devices) != len(set(devices)):
                errors.append(f"side: circuit {circuit['id']!r} {side} names one device twice")
    return errors


def check_members(bundle: Json) -> list[str]:
    """Check that a group's units have their own keys, and one master at most.

    Args:
        bundle: The bundle.

    Returns:
        One line per error.

    Raises:
        None.
    """
    errors: list[str] = []
    for group in bundle.get("device_groups", []):
        ids = dig(group, ("members", "id"))
        if len(ids) != len(set(ids)):
            errors.append(f"member: two units of group {group['id']!r} have one id")
        if dig(group, ("members", "role")).count("master") > 1:
            errors.append(f"member: group {group['id']!r} has two masters")
    return errors


def check_catalog(bundle: Json) -> list[str]:
    """Check the rules of the catalog that JSON Schema cannot express (D-21, hirdir's P-337).

    Args:
        bundle: The bundle.

    Returns:
        One line per error.

    Raises:
        None.
    """
    errors: list[str] = []
    numbers: dict[int, str] = {}
    vendors = {v.get("id"): v for v in bundle.get("vendors", [])}
    for vendor in vendors.values():
        number = vendor.get("enterprise_number")
        if number is not None and number in numbers:
            errors.append(
                f"catalog: vendors {numbers[number]!r} and {vendor['id']!r} have one enterprise number"
            )
        numbers.setdefault(number, vendor["id"])
    held: dict[str, str] = {}
    spelled: dict[tuple[str, str], str] = {}
    for entry in bundle.get("catalog_entries", []):
        number = vendors.get(entry.get("vendor_id"), {}).get("enterprise_number")
        for identifier in entry.get("sys_object_ids", []):
            if identifier in held:
                errors.append(f"catalog: entries {held[identifier]!r} and {entry['id']!r} hold {identifier}")
            held.setdefault(identifier, entry["id"])
            if number is not None and not identifier.startswith(f"1.3.6.1.4.1.{number}."):
                errors.append(
                    f"catalog: entry {entry['id']!r} holds {identifier}, outside its vendor's number"
                )
        for name in [entry.get("pid", ""), *entry.get("pid_aliases", [])]:
            key = (entry.get("vendor_id", ""), name.casefold())
            if key in spelled and spelled[key] != entry["id"]:
                errors.append(
                    f"catalog: entries {spelled[key]!r} and {entry['id']!r} of one vendor share {name!r}"
                )
            spelled.setdefault(key, entry["id"])
    return errors


def walk_times(node: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """Yield every timestamp-like field in a bundle.

    Args:
        node: The bundle or a part of it.
        path: The path so far.

    Yields:
        (path, value) for keys that end in _at.

    Raises:
        None.
    """
    if isinstance(node, dict):
        for key, value in node.items():
            if key.endswith("_at") and isinstance(value, str):
                yield f"{path}.{key}", value
            else:
                yield from walk_times(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from walk_times(value, f"{path}[{i}]")


def walk_rates(node: Any, path: str = "") -> Iterator[tuple[str, int | float]]:
    """Yield every rate in a bundle.

    Args:
        node: The bundle or a part of it.
        path: The path so far.

    Yields:
        (path, value) for keys that end in _mbps and hold a number.

    Raises:
        None.
    """
    if isinstance(node, dict):
        for key, value in node.items():
            if key.endswith("_mbps") and isinstance(value, int | float):
                yield f"{path}.{key}", value
            else:
                yield from walk_rates(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from walk_rates(value, f"{path}[{i}]")


def check_rates(bundle: Json) -> list[str]:
    """Check that a rate has at most two decimals, as it is written.

    JSON Schema's multipleOf cannot say so: 4.35 / 0.01 is not a whole number in binary
    floating point. The shortest text of the number is what the producer wrote.

    Args:
        bundle: The bundle.

    Returns:
        One line per error.

    Raises:
        None.
    """
    return [
        f"rate: {path} = {value} has more than two decimals"
        for path, value in walk_rates(bundle)
        if Decimal(repr(value)) != round(Decimal(repr(value)), 2)
    ]


def check_times(bundle: Json) -> list[str]:
    """Check that times are real moments, zones are real, and nothing is in the future.

    Args:
        bundle: The bundle.

    Returns:
        One line per error.

    Raises:
        None.
    """
    errors: list[str] = []
    try:
        limit = dt.datetime.fromisoformat(bundle["generated_at"]) + dt.timedelta(minutes=5)
    except KeyError, ValueError:
        return ["time: generated_at is not a moment"]
    for path, value in walk_times(bundle):
        try:
            moment = dt.datetime.fromisoformat(value)
        except ValueError:
            errors.append(f"time: {path} = {value!r} is not a moment")
            continue
        if path.endswith("observed_at") and moment > limit:
            errors.append(f"time: {path} is after generated_at")
    zones = zoneinfo.available_timezones() - {"localtime", "Factory"}
    found = [s.get("time_zone") for s in bundle.get("sites", [])]
    found.append(bundle.get("producer", {}).get("time_zone"))
    errors += [f"time: {z!r} is not an IANA zone" for z in found if z and z not in zones]
    return errors


def check_addresses(bundle: Json) -> list[str]:
    """Check that management addresses are written in canonical form.

    Args:
        bundle: The bundle.

    Returns:
        One line per error.

    Raises:
        None.
    """
    errors: list[str] = []
    for dev in bundle.get("devices", []):
        for item in dev.get("management_addresses", []):
            try:
                canonical = ipaddress.ip_address(item["address"]).compressed
            except ValueError:
                continue
            if canonical != item["address"]:
                errors.append(
                    f"address: device {dev['id']!r} writes {item['address']!r}, canonical {canonical!r}"
                )
    return errors


def validate(bundle: Json, strict: bool) -> tuple[list[str], list[str]]:
    """Validate one bundle: the schema, then the cross-record rules.

    Args:
        bundle: The bundle.
        strict: True for a producer: unknown fields fail.

    Returns:
        (errors, warnings).

    Raises:
        None.
    """
    schema = load(SCHEMA)
    errors = schema_errors(bundle, schema, strict)
    if errors:
        return errors, []
    found = check_keys(bundle, schema) + check_values(bundle, load(NAMES)["types"])
    return [e for e in found if not e.startswith("warning")], [e for e in found if e.startswith("warning")]


# --- The check command ---------------------------------------------------------------


def check_conventions(schema: Json) -> list[str]:
    """Check that every entity field is described and every reference is known.

    Args:
        schema: The contract schema.

    Returns:
        One line per problem.

    Raises:
        None.
    """
    problems: list[str] = []
    names = entities(schema)
    for name, ent in names.items():
        for field, prop in ent["properties"].items():
            if not resolve(schema, prop).get("description"):
                problems.append(f"convention: {name}.{field} has no description")
            target = prop.get("x-ref", {}).get("entity")
            if target and target not in names:
                problems.append(f"convention: {name}.{field} refers to unknown {target}")
    return problems


def check_vectors() -> list[str]:
    """Check the interface-name rule against its own vectors.

    Returns:
        One line per vector that fails.

    Raises:
        None.
    """
    names = load(NAMES)
    return [
        f"vector: {v['given']!r} gives {interface_key(v['given'], names['types'])!r}, want {v['key']!r}"
        for v in names["vectors"]
        if interface_key(v["given"], names["types"]) != v["key"]
    ]


def check_examples() -> list[str]:
    """Check that valid examples pass and invalid ones fail for the stated reason.

    Returns:
        One line per example that does not behave.

    Raises:
        None.
    """
    problems: list[str] = []
    for path in sorted((EXAMPLES / "valid").glob("*.json")):
        errors, _ = validate(load(path), strict=True)
        problems += [f"example {path.name}: {e}" for e in errors]
    for path in sorted((EXAMPLES / "invalid").glob("*.json")):
        expect = path.with_suffix(".expect").read_text(encoding="utf-8").strip()
        errors, _ = validate(load(path), strict=True)
        if not any(expect in e for e in errors):
            problems.append(f"example {path.name}: expected an error with {expect!r}, got {errors}")
    return problems


def check_crosswalk(schema: Json) -> list[str]:
    """Check that the crosswalk names real fields and covers every shared field.

    Args:
        schema: The contract schema.

    Returns:
        One line per problem.

    Raises:
        None.
    """
    problems: list[str] = []
    named: set[str] = set()
    for row in load(CROSSWALK)["rows"]:
        for ref in row["canonical"]:
            ent, _, field = ref.partition(".")
            if field not in schema["$defs"].get(ent, {}).get("properties", {}):
                problems.append(f"crosswalk {row['id']}: {ref} is not in the schema")
            named.add(field if field in IDENTITY else ref)
        for cite in row["evidence"]:
            if (
                cite.startswith("lab-evidence/")
                and (ROOT / "lab-evidence").is_dir()
                and not (ROOT / cite).exists()
            ):
                problems.append(f"crosswalk {row['id']}: {cite} does not exist")
    for name, ent in entities(schema).items():
        for field in ent["properties"]:
            if field not in named and f"{name}.{field}" not in named:
                problems.append(f"crosswalk: no row names {name}.{field}")
    return problems


def check_generated() -> list[str]:
    """Check that the generated files match what the generators write now.

    Returns:
        One line per stale file.

    Raises:
        None.
    """
    return [
        f"generated: {path.relative_to(ROOT)} is stale; run generate"
        for path, text in outputs().items()
        if not path.exists() or path.read_text(encoding="utf-8") != text
    ]


def cmd_check(_: argparse.Namespace) -> int:
    """Run every check of the contract and print what fails.

    Args:
        _: Unused arguments.

    Returns:
        0 when everything passes, else 1.

    Raises:
        None.
    """
    schema = load(SCHEMA)
    Draft202012Validator.check_schema(schema)
    steps = {
        "conventions": check_conventions(schema),
        "interface names": check_vectors(),
        "examples": check_examples(),
        "crosswalk": check_crosswalk(schema),
        "generated files": check_generated(),
    }
    for step, problems in steps.items():
        print(f"{'FAIL' if problems else 'ok  '} {step}")
        for problem in problems:
            print(f"     {problem}")
    return 1 if any(steps.values()) else 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Validate bundle files and print errors and warnings.

    Args:
        args: files, and strict.

    Returns:
        0 when every file passes, else 1.

    Raises:
        None.
    """
    failed = False
    for name in args.files:
        errors, warnings = validate(load(Path(name)), args.strict)
        print(f"{'FAIL' if errors else 'ok  '} {name}")
        for line in errors + warnings:
            print(f"     {line}")
        failed = failed or bool(errors)
    return 1 if failed else 0


# --- The device list ------------------------------------------------------------------

DEVICE_COLUMNS = (
    "id",
    "hid",
    "name",
    "fqdn",
    "management_address",
    "network",
    "site",
    "platform",
    "vendor",
    "pid",
    "model_name",
    "admin_state",
)


def left_out(device: Json, audience: str | None) -> str | None:
    """Say why a tool that connects to devices passes over a device (D-23).

    Args:
        device: One device of a bundle.
        audience: The bundle's audience, or None.

    Returns:
        The reason, or None when the device goes in the list.

    Raises:
        None.
    """
    status = device.get("record_status", "active")
    if status != "active":
        return status
    for registration in device.get("registrations", []):
        if registration["system"] == audience and registration["status"] == "removed":
            return f"removed from {audience}"
    if not device.get("management_addresses"):
        return "no management address"
    return None


def device_rows(bundle: Json) -> tuple[list[list[str]], list[str]]:
    """Flatten a bundle's devices into one row each, for a tool that takes a device list.

    The address is the primary one, else the first. The platform is the device's, else its
    catalog entry's (D-10). The rows are sorted by name, without regard to case.

    Args:
        bundle: A bundle that passed validate.

    Returns:
        (one row for each device a tool can connect to, in the order of DEVICE_COLUMNS;
        one line for each device left out, with why).

    Raises:
        None.

    Example:
        rows, left = device_rows(load(Path("bundle.json")))
    """
    sites = {site["id"]: site["code"] for site in bundle.get("sites", [])}
    platforms: dict[str, str | None] = {}
    for entry in bundle.get("catalog_entries", []):
        for key in {entry["id"], entry.get("hid") or entry["id"]}:
            platforms[key] = entry.get("platform")
    rows: list[list[str]] = []
    left: list[str] = []
    for device in sorted(bundle.get("devices", []), key=lambda d: (d["name"].casefold(), d["id"])):
        if reason := left_out(device, bundle.get("audience")):
            left.append(f"{device['name']} ({device['id']}): {reason}")
            continue
        addresses = device["management_addresses"]
        address = next((one for one in addresses if one.get("primary")), addresses[0])
        values = {
            **device,
            "management_address": address["address"],
            "network": address.get("network"),
            "site": sites.get(device.get("site_id")),
            "platform": device.get("platform") or platforms.get(device.get("catalog_entry_hid")),
        }
        rows.append(["" if values.get(column) is None else str(values[column]) for column in DEVICE_COLUMNS])
    return rows, left


def cmd_devices(args: argparse.Namespace) -> int:
    """Write a bundle's devices as CSV on stdout, and name each device left out on stderr.

    Args:
        args: bundle, the file to read.

    Returns:
        0 when the bundle passes as a consumer reads it, else 1, with no list.

    Raises:
        None.
    """
    bundle = load(Path(args.bundle))
    errors, _ = validate(bundle, strict=False)
    if errors:
        for line in errors:
            print(f"error: {line}", file=sys.stderr)
        return 1
    rows, left = device_rows(bundle)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(DEVICE_COLUMNS)
    out.writerows(rows)
    for line in left:
        print(f"left out: {line}", file=sys.stderr)
    return 0


# --- Generators ----------------------------------------------------------------------


def cell(value: list[str] | None) -> str:
    """Render one crosswalk cell.

    Args:
        value: [field text, status code], or None for absent.

    Returns:
        Markdown text.

    Raises:
        None.
    """
    if not value:
        return "— absent"
    return f"{value[0]}{STATUS[value[1]]}".replace("|", "\\|")


def gen_crosswalk(schema: Json) -> str:
    """Write the crosswalk page from crosswalk.json and the schema.

    Args:
        schema: The contract schema.

    Returns:
        Markdown text.

    Raises:
        None.
    """
    data = load(CROSSWALK)
    out = [
        "# Field crosswalk",
        "",
        (
            "Generated by `tools/contract.py generate` from `contract/crosswalk.json` and "
            "`contract/netops-exchange.schema.json`. Do not edit by hand."
        ),
        "",
        "Reviewed: " + "; ".join(f"{p} {r}" for p, r in data["reviewed"].items()) + ".",
        "",
        (
            "A plain field is implemented. *(planned)*, *(derived)*, *(untested)*, "
            "*(documented only)* and *(unverified)* say otherwise; — absent means the project "
            "has no such field. Tags: alias, homonym (same name, other meaning), lossy, unit, "
            "identity, constraint, gap (needed, not held), local (stays project-specific)."
        ),
        "",
        (
            "| Concept | `hirdir` field | `vakr` field | `sunstone` field | Proposed canonical field "
            "| Type, units, and constraints | Mapping or conflict | Evidence |"
        ),
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in data["rows"]:
        canon = "<br>".join(f"`{c}`" for c in row["canonical"]) or "stays project-specific"
        tags = f"**{', '.join(row['tags'])}.** " if row["tags"] else ""
        out.append(
            f'| <a id="{row["id"]}"></a>{row["concept"]} | '
            + " | ".join(cell(row.get(p)) for p in PROJECTS[:3])
            + f" | {canon} | {canon_type(schema, row)} | "
            f"{tags}{row['mapping']} | {'; '.join(row['evidence'])} |"
        )
    out += [
        "",
        "## karvi and lldp-runner",
        "",
        "| Concept | `karvi` field | `lldp-runner` field | Proposed canonical field |",
        "|---|---|---|---|",
    ]
    for row in data["rows"]:
        if row.get("karvi") or row.get("lldp-runner"):
            canon = "<br>".join(f"`{c}`" for c in row["canonical"]) or "stays project-specific"
            out.append(
                f"| [{row['concept']}](#{row['id']}) | {cell(row.get('karvi'))} | "
                f"{cell(row.get('lldp-runner'))} | {canon} |"
            )
    for tag, title in (("homonym", "Same name, different meaning"), ("local", "Stays project-specific")):
        out += ["", f"## {title}", ""]
        out += [f"- [{r['concept']}](#{r['id']}): {r['mapping']}" for r in data["rows"] if tag in r["tags"]]
    return "\n".join(out) + "\n"


def canon_type(schema: Json, row: Json) -> str:
    """Describe the type, unit and constraints of a row's first canonical field.

    Args:
        schema: The contract schema.
        row: A crosswalk row.

    Returns:
        Markdown text, or a dash.

    Raises:
        None.
    """
    if not row["canonical"]:
        return "—"
    ent, _, field = row["canonical"][0].partition(".")
    prop = resolve(schema, schema["$defs"][ent]["properties"][field])
    unit = prop.get("x-unit")
    return type_text(prop) + (f"; {unit}" if unit else "") + ("; may be null" if nullable(prop) else "")


def gen_dictionary(schema: Json) -> str:
    """Write the data dictionary from the schema and the crosswalk.

    Args:
        schema: The contract schema.

    Returns:
        Markdown text.

    Raises:
        None.
    """
    out = [
        "# Data dictionary",
        "",
        (
            "Generated by `tools/contract.py generate` from `contract/netops-exchange.schema.json`. "
            "Do not edit by hand: change the schema, then generate."
        ),
        "",
        f"Contract `{schema['$id']}`, version {schema['x-version']} ({schema['x-status']}).",
        "",
        "## Rules",
        "",
    ]
    out += [f"- **{k}.** {v}" for k, v in schema["x-rules"].items()]
    out += [
        "",
        (
            "**Authority** is who supplies the value when the projects are integrated. "
            "**Kind** is configured (typed by a person or a file), discovered (read from the "
            "device once), observed (read again and again) or derived (worked out). **Where** "
            "says where the canonical name belongs: the exchange bundle, each project's API, "
            "its storage."
        ),
        "",
    ]
    for name, ent in entities(schema).items():
        meta = ent["x-entity"]
        out += [
            f"## {name}",
            "",
            ent["description"],
            "",
            f"Owner when integrated: {meta['owner_integrated']}. Owner when alone: "
            f"{meta['owner_alone']}. Stage {meta['stage']}."
            + (f" Held inside {meta['embedded_in']}." if meta.get("embedded_in") else ""),
            "",
            ("| Field | Type and constraints | Null | Meaning | Normalization | Authority, kind | Where |"),
            "|---|---|---|---|---|---|---|",
        ]
        required = set(ent.get("required", []))
        for field, raw in ent["properties"].items():
            prop = resolve(schema, raw)
            unit = f"; {prop['x-unit']}" if prop.get("x-unit") else ""
            out.append(
                f"| `{field}`{' (required)' if field in required else ''} | "
                f"{type_text(prop)}{unit} | {'yes' if nullable(prop) else 'no'} | "
                f"{prop.get('description', '')} | {prop.get('x-normalize', '')} | "
                f"{prop.get('x-owner', '')}, {prop.get('x-source-kind', '')} | "
                f"{', '.join(prop.get('x-placement', []))} |"
            )
        out.append("")
    out += [
        "## Look up a current field",
        "",
        (
            "Find a project's field, then its canonical field and what changes. Status: "
            "see the crosswalk legend."
        ),
        "",
        "| Project | Current field | Canonical field | Implication | Row |",
        "|---|---|---|---|---|",
    ]
    for row in load(CROSSWALK)["rows"]:
        canon = ", ".join(f"`{c}`" for c in row["canonical"]) or "stays project-specific"
        for project in PROJECTS:
            if row.get(project):
                out.append(
                    f"| {project} | {cell(row[project])} | {canon} | "
                    f"{implication(row, project)} | [{row['concept']}](crosswalk.md#{row['id']}) |"
                )
    return "\n".join(out) + "\n"


def implication(row: Json, project: str) -> str:
    """Say in a few words what a project must do for a crosswalk row.

    Args:
        row: A crosswalk row.
        project: The project's name.

    Returns:
        A short phrase.

    Raises:
        None.
    """
    status = row[project][1]
    if not row["canonical"]:
        return "none: stays the project's own"
    if status == "P":
        return "build it under the canonical name"
    tags = set(row["tags"])
    if "identity" in tags:
        return "a key: follow the identity rules (docs/DECISIONS.md, D-02)"
    if "homonym" in tags:
        return "map with care: same word, other meaning"
    if tags & {"alias", "unit", "lossy"}:
        return "map at the adapter" + (" (loses detail)" if "lossy" in tags else "")
    return "send as is"


def mermaid_name(name: str) -> str:
    """Return an entity name that Mermaid accepts.

    Args:
        name: An entity or extension name.

    Returns:
        The same name with any other character replaced by an underscore.

    Raises:
        None.
    """
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


def gen_er(schema: Json) -> str:
    """Write the Mermaid ER diagram: shared entities, keys, cardinalities, extensions.

    Args:
        schema: The contract schema.

    Returns:
        Mermaid source.

    Raises:
        None.
    """
    out = [
        "%% Generated by tools/contract.py generate from contract/netops-exchange.schema.json.",
        "%% Do not edit by hand. Fields here are keys only; the dictionary has the rest.",
        "erDiagram",
    ]
    shown = {n: e for n, e in entities(schema).items() if e["x-entity"]["group"] != "envelope"}
    for name, ent in shown.items():
        holder = ent["x-entity"].get("embedded_in")
        if holder:
            out.append(f'  {holder} {ent["x-entity"].get("cardinality", "||--|{")} {name} : "has"')
        for field, prop in ent["properties"].items():
            ref = prop.get("x-ref")
            if ref:
                out.append(f'  {name} {ref["cardinality"]} {ref["entity"]} : "{ref["label"]}"')
    for ext in schema["x-extensions"]:
        out.append(f'  {mermaid_name(ext["name"])} {ext["cardinality"]} {ext["to"]} : "{ext["via"]}"')
    for name, ent in shown.items():
        out.append(f"  {name} {{")
        for field, prop in ent["properties"].items():
            mark = key_mark(field, prop)
            if mark:
                out.append(f"    {mermaid_type(resolve(schema, prop))} {field} {mark}")
        out.append("  }")
    for ext in schema["x-extensions"]:
        out += [f"  {mermaid_name(ext['name'])} {{", f'    string project "{ext["project"]} only"', "  }"]
    out += [
        "  classDef place fill:#dbeafe,stroke:#1e3a8a,color:#0b1b3a",
        "  classDef device fill:#dcfce7,stroke:#166534,color:#06220f",
        "  classDef connection fill:#ede9fe,stroke:#5b21b6,color:#1c0b44",
        "  classDef observation fill:#f1f5f9,stroke:#475569,color:#0f172a,stroke-dasharray:4 3",
        "  classDef ext fill:#fef3c7,stroke:#92400e,color:#3b1d02,stroke-dasharray:6 3",
    ]
    groups: dict[str, list[str]] = {}
    for name, ent in shown.items():
        group = ent["x-entity"]["group"]
        groups.setdefault("place" if group == "party" else group, []).append(name)
    groups["ext"] = [mermaid_name(e["name"]) for e in schema["x-extensions"]]
    out += [f"  class {','.join(names)} {group}" for group, names in groups.items()]
    return "\n".join(out) + "\n"


def key_mark(field: str, prop: Json) -> str:
    """Return the Mermaid key mark for a field worth drawing, or an empty string.

    Args:
        field: The field's name.
        prop: Its schema.

    Returns:
        "PK", "UK", "FK" or "" for a field the diagram leaves out.

    Raises:
        None.
    """
    if field == "id":
        return "PK"
    if field in ("hid", "code", "name_key", "enterprise_circuit_id"):
        return "UK"
    return "FK" if "x-ref" in prop else ""


def mermaid_type(prop: Json) -> str:
    """Return a one-word type for the diagram.

    Args:
        prop: A resolved property schema.

    Returns:
        "uuid", "string", "int" and so on.

    Raises:
        None.
    """
    if "Hid" in json.dumps(prop):
        return "uuid"
    kind = prop.get("type", "string")
    kind = next((k for k in kind if k != "null"), "string") if isinstance(kind, list) else kind
    return {"integer": "int", "number": "number"}.get(kind, "string")


def outputs() -> dict[Path, str]:
    """Return every generated file and its current text.

    Returns:
        Path to text.

    Raises:
        None.
    """
    schema = load(SCHEMA)
    return {DICTIONARY: gen_dictionary(schema), CROSSWALK_MD: gen_crosswalk(schema), ER_MMD: gen_er(schema)}


def cmd_generate(_: argparse.Namespace) -> int:
    """Write the generated files.

    Args:
        _: Unused arguments.

    Returns:
        0.

    Raises:
        OSError: If a file cannot be written.
    """
    for path, text in outputs().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


def cmd_render(_: argparse.Namespace) -> int:
    """Render diagram/er.svg from diagram/er.mmd with mermaid-cli.

    The browser sandbox cannot start on some hosts; MMDC_PUPPETEER_CONFIG names a
    puppeteer config file (for example one with "--no-sandbox") when it is needed.

    Args:
        _: Unused arguments.

    Returns:
        mmdc's exit code, or 1 when mmdc is not installed.

    Raises:
        None.
    """
    mmdc = shutil.which("mmdc")
    if not mmdc:
        print("mmdc (mermaid-cli) is not installed")
        return 1
    command = [mmdc, "-i", str(ER_MMD), "-o", str(ER_SVG), "-b", "white"]
    config = os.environ.get("MMDC_PUPPETEER_CONFIG")
    if config:
        command += ["-p", config]
    return subprocess.run(command, check=False).returncode


# --- Diff ----------------------------------------------------------------------------

SEMANTIC = ("description", "examples", "default", "title")


def shape(prop: Any) -> Any:
    """Return a property schema without wording and notes, to compare what it accepts.

    Args:
        prop: A property schema or part of one.

    Returns:
        The same structure without description, examples, default, title and x- keys.

    Raises:
        None.
    """
    if isinstance(prop, dict):
        return {k: shape(v) for k, v in prop.items() if k not in SEMANTIC and not k.startswith("x-")}
    if isinstance(prop, list):
        return [shape(v) for v in prop]
    return prop


def changes(old: Json, new: Json) -> list[tuple[str, str]]:
    """List the changes from one schema to the next, each with its class.

    Args:
        old: The schema before.
        new: The schema after.

    Returns:
        (class, text) pairs; class is breaking, additive or semantic.

    Raises:
        None.
    """
    found: list[tuple[str, str]] = []
    for name in sorted(set(old["$defs"]) | set(new["$defs"])):
        before, after = old["$defs"].get(name), new["$defs"].get(name)
        if before is None:
            found.append(("additive", f"new definition {name}"))
        elif after is None:
            found.append(("breaking", f"definition {name} removed"))
        else:
            found += def_changes(name, before, after)
    # The bundle itself is compared as any definition is, without what each version changes.
    apart = ("$defs", "$id", "x-version", "x-status")
    before, after = ({k: v for k, v in s.items() if k not in apart} for s in (old, new))
    return found + def_changes("Bundle", before, after)


def def_changes(name: str, before: Json, after: Json) -> list[tuple[str, str]]:
    """List the changes to one definition.

    Args:
        name: The definition's name.
        before: It before.
        after: It after.

    Returns:
        (class, text) pairs.

    Raises:
        None.
    """
    found: list[tuple[str, str]] = []
    old_props, new_props = before.get("properties", {}), after.get("properties", {})
    old_req, new_req = set(before.get("required", [])), set(after.get("required", []))
    for field in sorted(set(old_props) | set(new_props)):
        label = f"{name}.{field}"
        if field not in new_props:
            found.append(("breaking", f"{label} removed (a rename is a removal and an addition)"))
        elif field not in old_props:
            kind = "breaking" if field in new_req else "additive"
            found.append((kind, f"{label} added{' as required' if field in new_req else ''}"))
        elif shape(old_props[field]) != shape(new_props[field]):
            kind = "additive" if widened(old_props[field], new_props[field]) else "breaking"
            found.append((kind, f"{label} now accepts {'more' if kind == 'additive' else 'other'} values"))
        elif old_props[field] != new_props[field]:
            found.append(("semantic", f"{label} wording or notes changed: a person reviews the meaning"))
    for field in sorted(new_req - old_req - (set(new_props) - set(old_props))):
        found.append(("breaking", f"{name}.{field} became required"))
    for field in sorted(old_req - new_req):
        found.append(("additive", f"{name}.{field} became optional"))
    old_own, new_own = (
        {k: v for k, v in d.items() if k not in ("properties", "required")} for d in (before, after)
    )
    if shape(old_own) != shape(new_own):
        kind = "additive" if widened(old_own, new_own) else "breaking"
        found.append((kind, f"{name} now accepts {'more' if kind == 'additive' else 'other'} values"))
    elif old_own != new_own:
        found.append(("semantic", f"{name}'s own wording or notes changed: a person reviews the meaning"))
    return found


def widened(before: Json, after: Json) -> bool:
    """Tell whether a field's only change is new enum values.

    Args:
        before: The field before.
        after: The field after.

    Returns:
        True when the new enum holds every old value and nothing else changed.

    Raises:
        None.
    """
    old_enum, new_enum = before.get("enum"), after.get("enum")
    if old_enum is None or new_enum is None or not set(map(str, old_enum)) <= set(map(str, new_enum)):
        return False
    return shape({k: v for k, v in before.items() if k != "enum"}) == shape(
        {k: v for k, v in after.items() if k != "enum"}
    )


def bump(old: str, new: str) -> str:
    """Name the size of a version step.

    Args:
        old: MAJOR.MINOR.PATCH before.
        new: MAJOR.MINOR.PATCH after.

    Returns:
        major, minor, patch, or none.

    Raises:
        ValueError: If a version is not three numbers.
    """
    a, b = [tuple(int(x) for x in v.split(".")) for v in (old, new)]
    if b[0] > a[0]:
        return "major"
    if b[0] == a[0] and b[1] > a[1]:
        return "minor"
    if b[:2] == a[:2] and b[2] > a[2]:
        return "patch"
    return "none"


def cmd_diff(args: argparse.Namespace) -> int:
    """Compare two schema versions and fail when the version step is too small.

    Args:
        args: old and new schema paths.

    Returns:
        0 when the step covers every change, else 1.

    Raises:
        None.
    """
    old, new = load(Path(args.old)), load(Path(args.new))
    found = changes(old, new)
    need = (
        "major"
        if any(c == "breaking" for c, _ in found)
        else "minor"
        if any(c == "additive" for c, _ in found)
        else "patch"
        if found
        else "none"
    )
    step = bump(old["x-version"], new["x-version"])
    rank = ["none", "patch", "minor", "major"]
    major_ok = new["$id"].rsplit("/", 1)[-1] == new["x-version"].split(".")[0]
    for kind, text in found:
        print(f"{kind:9s} {text}")
    print(f"version {old['x-version']} -> {new['x-version']}: a {step} step; the changes need {need}")
    if any(c == "semantic" for c, _ in found):
        print("review: a wording change may change a meaning; each project's maintainer confirms it")
    if not major_ok:
        print(f"FAIL: $id {new['$id']} does not carry major version {new['x-version'].split('.')[0]}")
        return 1
    if rank.index(step) < rank.index(need) or (found and step == "none"):
        print("FAIL: the version step is too small for these changes")
        return 1
    print("PASS")
    return 0


def main() -> int:
    """Parse the command line and run a command.

    Returns:
        The command's exit code.

    Raises:
        None.
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="check the contract and its generated files").set_defaults(run=cmd_check)
    p_validate = sub.add_parser("validate", help="validate bundle files")
    p_validate.add_argument("files", nargs="+")
    p_validate.add_argument("--strict", action="store_true", help="producer mode: unknown fields fail")
    p_validate.set_defaults(run=cmd_validate)
    sub.add_parser("generate", help="write the dictionary, crosswalk and diagram source").set_defaults(
        run=cmd_generate
    )
    sub.add_parser("render", help="render diagram/er.svg with mmdc").set_defaults(run=cmd_render)
    p_diff = sub.add_parser("diff", help="classify changes between two schema versions")
    p_diff.add_argument("old")
    p_diff.add_argument("new")
    p_diff.set_defaults(run=cmd_diff)
    p_devices = sub.add_parser(
        "devices", help="write a bundle's devices as CSV, for a tool that takes a device list"
    )
    p_devices.add_argument("bundle")
    p_devices.set_defaults(run=cmd_devices)
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
