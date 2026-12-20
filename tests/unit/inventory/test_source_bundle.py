"""CFG-016: reading a bundle of the shared format, and refusing one (META-017, E.43).

Each valid example of the shared format is read. Each invalid one is refused
with the place and the reason, but for those that vakr lets in, each for a
reason that ``LET_IN`` gives.

Dependencies:
    pytest; tests.unit.inventory.source_bundles; vakr.inventory.source.

Example:
    $ uv run pytest tests/unit/inventory/test_source_bundle.py
"""

import json
from dataclasses import fields
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tests.unit.inventory.source_bundles import (
    CONTRACT,
    EXAMPLES,
    GONE,
    NEW,
    OLD,
    REPLACEMENT,
    STACK,
    changed,
    raw,
    replacement,
)
from vakr.domain.enums import AdminState
from vakr.inventory.source import bundle as bundle_module
from vakr.inventory.source import catalog, circuits, declared, devices, places
from vakr.inventory.source.bundle import MAX_BUNDLE_BYTES, check_pull, read_bundle
from vakr.inventory.source.declared import SourceHardware, SourceMember
from vakr.inventory.source.records import (
    Port,
    Registration,
    SourceCircuit,
    SourceDevice,
    SourceOperator,
    SourceRegion,
    SourceSite,
    Tombstone,
)
from vakr.inventory.source.report import OWN_STATE_FROM
from vakr.inventory.source.rows import BundleError, Row

VALID = sorted((EXAMPLES / "valid").glob("*.json"))
INVALID = sorted((EXAMPLES / "invalid").glob("*.json"))
SCHEMA = json.loads((CONTRACT / "netops-exchange.schema.json").read_text("utf-8"))
SYSTEM = ("system", "version")

KINDS = {
    "regions": (SourceRegion, "Region"), "sites": (SourceSite, "Site"),
    "operators": (SourceOperator, "Operator"), "devices": (SourceDevice, "Device"),
    "circuits": (SourceCircuit, "Circuit"), "tombstones": (Tombstone, "Tombstone"),
}  # fmt: skip
"""Each list that vakr takes: the record, and its name in the schema."""

LIMITED = [
    ("regions.0.name", "Region"), ("regions.0.code", "Region"), ("sites.1.name", "Site"),
    ("sites.1.code", "Site"), ("operators.0.label", "Operator"), ("devices.0.name", "Device"),
    ("devices.0.hostname", "Device"), ("devices.0.fqdn", "Device"),
    ("devices.0.registrations.0.id", "Registration"), ("circuits.0.id", "Circuit"),
    ("circuits.0.name", "Circuit"), ("circuits.0.enterprise_circuit_id", "Circuit"),
    ("circuits.0.circuit_type", "Circuit"), ("circuits.0.carrier", "Circuit"),
    ("circuits.0.carrier_circuit_id", "Circuit"), ("circuits.0.a.interface", "CircuitEnd"),
    ("circuits.1.a.other_devices.0.interface", "CircuitDevice"),
]  # fmt: skip
"""Each text that vakr keeps and the schema limits."""

REFUSED = {
    "carrier-network-unknown":
        "circuits[1].z.carrier_network_id: names a record that is not in carrier_networks",
    "catalog-vendor-unknown":
        "catalog_entries[3].vendor_id: names a record that is not in vendors",
    "changes-without-since": "since: is missing or empty",
    "dangling-site": "devices[0].site_id: names a record that is not in sites",
    "duplicate-site-code": "sites[1].code: is the code of an earlier site too",
    "hid-not-version-7": "devices[0].hid: is not a UUID of version 7 in small letters",
    "latitude-without-longitude": "sites[0].latitude: and a longitude must come together",
    "local-offset-time": "generated_at: is not a time in UTC that ends in Z",
    "rate-with-three-decimals": "circuits[0].down_mbps: has more than two decimals",
    "second-device-unknown":
        "circuits[1].a.other_devices[0].device_id: names a record that is not in devices",
    "side-with-network-and-site":
        "circuits[1].z.carrier_network_id: names a carrier network beside a site or location",
    "side-with-one-device-twice":
        "circuits[1].a.other_devices[0].device_id: names a device that this side names already",
    "site-zone-localtime": "sites[0].time_zone: is not an IANA time zone",
    "two-primary-addresses":
        "devices[0].management_addresses[1].primary: marks a second address of this device",
    "two-registrations-one-system":
        "devices[0].registrations[1].system: has an earlier registration of this device too",
}  # fmt: skip
"""Each invalid example, and the whole message."""

LET_IN = {
    "name-key-not-the-rule": "it is about interfaces, which vakr discovers and doesn't take",
    "own-admin-state-unknown": "it is about what a tool saw, which vakr writes and doesn't take",
    "stack-with-one-unit-twice": "vakr copies a stack's units as hirdir has them, for people",
    "stack-with-two-masters": "vakr copies a stack's units as hirdir has them, for people",
    "catalog-enterprise-number-twice": "vakr recognizes no model from two that fit (E.47 #3)",
    "catalog-pid-alias-twice": "vakr recognizes no model from two that fit (E.47 #3)",
    "catalog-sys-object-id-outside-vendor": "vakr finds a sysObjectID among all models (E.47 #3)",
    "catalog-sys-object-id-twice": "vakr recognizes no model from two that fit (E.47 #3)",
    "unknown-field": "a reader ignores a field that it doesn't know (E.43 #3)",
    "unknown-registration-status": "the plan lists the record, and the rest is applied (E.43 #3)",
}
"""The invalid examples that vakr reads all the same, and why."""


def refusal(data: bytes) -> str:
    """Return why a bundle is refused.

    Args:
        data: The bundle.

    Returns:
        str: The message.

    Raises:
        Failed: If the bundle is read.
    """
    with pytest.raises(BundleError) as refused:
        read_bundle(data)
    return str(refused.value)


def ports(side: dict[str, Any] | None) -> tuple[Port, ...]:
    """Read the devices of one side of a circuit, as the records should have them.

    Args:
        side: The side in JSON.

    Returns:
        tuple[Port, ...]: The devices, the one in ``device_id`` first.

    Raises:
        None
    """
    side = side or {}
    first = [side] if side.get("device_id") else []
    return tuple(Port(one["device_id"], one.get("interface"))
                 for one in [*first, *side.get("other_devices", [])])  # fmt: skip


def declared_of(row: dict[str, Any], stacks: dict[str, Any]) -> SourceHardware:
    """Build what a device declares of its hardware, by another way than the reader (ADR-038).

    Args:
        row: The device in JSON.
        stacks: The device group of each stack in JSON, by its ``id``.

    Returns:
        SourceHardware: The fields, and those that the bundle gives.

    Raises:
        None
    """
    names = {*declared.TEXTS, "catalog_entry_hid"}
    given, count, units = set(row) & names, None, ()
    if (group := stacks.get(row["id"])) is not None:
        given |= set(group) & set(declared.STACK)
        count = group.get("expected_members")
        units = tuple(SourceMember(*(one.get(n) for n in ("hid", "position", "role",
                                                          "serial_number", "pid", "name")))
                      for one in group.get("members", []))  # fmt: skip
    elif "form" in row and row["form"] != "stack":
        given |= set(declared.STACK)
    return SourceHardware(**{n: row.get(n) for n in names}, expected_members=count,
                          members=units, given=frozenset(given))  # fmt: skip


def should_be(kind: Any, entity: str, row: dict[str, Any], labels: dict[str, str],
              stacks: dict[str, Any]) -> Any:  # fmt: skip
    """Build the record that a JSON object should give, by another way than the reader.

    Args:
        kind: The record's class, a dataclass.
        entity: Its name in the schema.
        row: The JSON object.
        labels: The label of each operator, by its key.
        stacks: The device group of each stack, by its ``id``.

    Returns:
        Any: The record.

    Raises:
        None
    """
    marked = [one["address"] for one in row.get("management_addresses", []) if one.get("primary")]
    built: dict[str, Any] = {
        "address": next(iter(marked), None),
        "operator": labels.get(row.get("operator_id") or ""),
        "registrations": tuple(Registration(one["system"], one["status"], one.get("id"))
                               for one in row.get("registrations", [])),
        "replaces": tuple(row.get("replaces", [])),
        "a": ports(row.get("a")), "z": ports(row.get("z")),
        "retired_at": datetime.fromisoformat(row.get("retired_at", "2026-12-13T00:00:00Z")),
    } | {name: Decimal(str(row[name])) if row.get(name) else None
         for name in ("port_mbps", "down_mbps", "up_mbps")}  # fmt: skip
    if entity == "Device":
        built["hardware"] = declared_of(row, stacks)
    names = {one.name for one in fields(kind)}
    kept = names - {"given"}
    values = {name: built[name] if name in built else row.get(name) for name in kept}
    if "given" in names:
        always = {*SCHEMA["$defs"][entity]["required"], "hid", "registrations", "replaces",
                  "record_status", "a", "z"}  # fmt: skip
        there = set(row) | ({"address"} if "management_addresses" in row else set())
        values["given"] = frozenset(there & kept - always)
    return kind(**values)


@pytest.mark.parametrize("path", [*VALID, REPLACEMENT], ids=lambda p: p.stem)
def test_cfg016_every_kept_field_of_a_valid_bundle_is_read(path: Path) -> None:
    """CFG-016, E.43 #1, #4: whoever wrote it, with no field unknown and no value lost.

    Args:
        path: The shared example, or vakr's own bundle.

    Returns:
        None

    Raises:
        AssertionError: If a record, a value, or what the bundle gives differs.
    """
    given = json.loads(path.read_text("utf-8"))
    read = read_bundle(path.read_bytes())
    assert (read.producer, read.version) == tuple(given["producer"][n] for n in SYSTEM)
    assert (read.mode, read.audience) == (given["mode"], given.get("audience"))
    assert read.generated_at == datetime.fromisoformat(given["generated_at"])
    assert read.contract_version == given["contract_version"]
    assert read.unknown == ()
    labels = {one["id"]: one["label"] for one in given.get("operators", [])}
    for name, (kind, entity) in KINDS.items():
        stacks = {g["id"]: g for g in given.get("device_groups", []) if g["type"] == "stack"}
        wanted = tuple(should_be(kind, entity, row, labels, stacks)
                       for row in given.get(name, []))  # fmt: skip
        assert getattr(read, name) == wanted


@pytest.mark.parametrize(("path", "entity"), LIMITED)
def test_cfg016_each_limit_is_the_shared_formats(path: str, entity: str) -> None:
    """CFG-016: text as long as the schema allows is read, and one character more is refused.

    Args:
        path: The field in vakr's own bundle.
        entity: The entity that has it in the schema.

    Returns:
        None

    Raises:
        AssertionError: If vakr's limit is another.
    """
    field = SCHEMA["$defs"][entity]["properties"][path.rpartition(".")[2]]
    limit = (SCHEMA["$defs"][field["$ref"].rpartition("/")[2]] if "$ref" in field else field)[
        "maxLength"
    ]
    assert read_bundle(changed(path, "x" * limit))
    assert refusal(changed(path, "x" * (limit + 1))).endswith(
        f": is longer than {limit} characters"
    )


def test_cfg016_the_longest_address_is_read() -> None:
    """CFG-016: an IPv6 address with no zeros to leave out fits.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If it is refused or changed.
    """
    longest = "2001:db8:1111:2222:3333:4444:5555:6666"
    read = read_bundle(changed("devices.0.management_addresses.0.address", longest))
    assert read.devices[0].address == longest


def test_cfg016_every_invalid_example_is_accounted_for() -> None:
    """CFG-016: a new example of the shared format must be put in one list or the other.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If an example is in neither list, or in both.
    """
    assert sorted([*REFUSED, *LET_IN]) == [path.stem for path in INVALID]


@pytest.mark.parametrize("name", REFUSED)
def test_cfg016_an_invalid_example_is_refused_with_place_and_reason(name: str) -> None:
    """CFG-016, E.43 #2: the message names the place and the reason, and no value.

    Args:
        name: The example.

    Returns:
        None

    Raises:
        AssertionError: If the message differs.
    """
    assert refusal((EXAMPLES / "invalid" / f"{name}.json").read_bytes()) == REFUSED[name]


@pytest.mark.parametrize("name", LET_IN)
def test_cfg016_what_vakr_passes_over_or_does_not_know_refuses_nothing(name: str) -> None:
    """CFG-016, E.43 #3: the examples that ``LET_IN`` explains are read.

    Args:
        name: The example.

    Returns:
        None

    Raises:
        AssertionError: If a name or a status is lost.
    """
    read = read_bundle((EXAMPLES / "invalid" / f"{name}.json").read_bytes())
    assert read.devices
    assert read.unknown == (("devices.platform",) if name == "unknown-field" else ())
    if name == "unknown-registration-status":
        assert read.devices[0].registration("vakr") == Registration("vakr", "active")


def test_cfg016_the_fields_vakr_knows_are_the_shared_ones() -> None:
    """CFG-016: each list of known fields is the schema's, so no field is wrongly "unknown".

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a list differs from the schema.
    """
    known = {
        "Producer": bundle_module.PRODUCER_FIELDS, "Region": places.REGION_FIELDS,
        "Site": places.SITE_FIELDS, "Operator": places.OPERATOR_FIELDS,
        "Device": devices.DEVICE_FIELDS, "Registration": devices.REGISTRATION_FIELDS,
        "ManagementAddress": devices.ADDRESS_FIELDS, "Tombstone": devices.TOMBSTONE_FIELDS,
        "Circuit": circuits.CIRCUIT_FIELDS, "CircuitEnd": circuits.SIDE_FIELDS,
        "CircuitDevice": circuits.OTHER_DEVICE_FIELDS, "DeviceGroup": declared.GROUP_FIELDS,
        "GroupMember": declared.MEMBER_FIELDS, "Vendor": catalog.VENDOR_FIELDS,
        "CatalogEntry": catalog.ENTRY_FIELDS,
    }  # fmt: skip
    for name, names in known.items():
        assert names == set(SCHEMA["$defs"][name]["properties"]), name
    assert set(SCHEMA["properties"]) == bundle_module.TOP_FIELDS


def test_e45_the_format_names_vakrs_five_states() -> None:
    """E.45 #11, #13: vakr's copy of the format has its five states, in order, in both places.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the copy is older than 1.1.0 or names other states.
    """
    words = [state.value for state in AdminState]
    found = SCHEMA["$defs"]
    assert found["Device"]["properties"]["admin_state"]["enum"] == words
    assert found["DeviceObservation"]["properties"]["own_admin_state"]["enum"] == words
    assert tuple(int(n) for n in SCHEMA["x-version"].split(".")) >= OWN_STATE_FROM


def test_meta017_a_full_bundle_with_a_replacement_is_read_and_may_be_pulled() -> None:
    """META-016, META-017: a router replaced, one removed, and a new stack.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a field differs.
    """
    read = read_bundle(REPLACEMENT.read_bytes())
    check_pull(read, "vakr")
    assert read.generated_at == datetime(2026, 12, 13, 12, 0, 0, 250_000, UTC)
    came, gone, stack = read.devices
    assert (came.id, came.hid, came.replaces, came.address) == (NEW, NEW, (OLD,), "192.0.2.10")
    vakr_id = "0193a8f0-1d2e-7b30-9c4d-5e6f7a001001"
    assert came.registration("vakr") == Registration("vakr", "registered", vakr_id)
    assert came.registration("sunstone") is None
    assert (came.operator, came.form, came.admin_state) == ("Example Ops", "single", "enabled")
    assert gone.id == GONE
    assert [r.status for r in gone.registrations] == ["removed"]
    assert (stack.id, stack.form, stack.admin_state) == (STACK, "stack", "maintenance")
    assert [(t.entity, t.reason, t.replaced_by) for t in read.tombstones] == [
        ("circuit", "not_shared", None),
        ("device", "replaced", NEW),
    ]
    central, americas = read.regions
    assert (central.parent_id, americas.code, read.sites[0].region_id) == (
        americas.id, "am", central.id)  # fmt: skip


def test_meta017_null_and_left_out_are_told_apart() -> None:
    """META-017, E.43 #4: ``null`` clears a value, and a field left out keeps it.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the two look alike.
    """
    _, gone, stack = read_bundle(REPLACEMENT.read_bytes()).devices
    assert (gone.hostname, "hostname" in gone.given) == (None, True)
    assert (gone.fqdn, "fqdn" in gone.given) == (None, False)
    assert (gone.admin_state, "admin_state" in gone.given) == (None, False)
    assert (gone.address, "address" in gone.given) == (None, True)
    assert (stack.fqdn, "fqdn" in stack.given) == (None, True)
    exa, exb = read_bundle(REPLACEMENT.read_bytes()).sites
    assert exa.given == {"region_id", "time_zone"}
    assert (exb.region_id, exb.given) == (None, {"region_id"})
    empty = read_bundle(changed("devices.0.hostname", "")).devices[0]
    assert (empty.hostname, "hostname" in empty.given) == (None, True)


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("producer.system", "sunstone", "producer.system: is sunstone; vakr reads only hirdir"),
        ("mode", "delta", "mode: is not full: the bundle doesn't hold every record"),
        ("audience", "sunstone", "audience: is sunstone, not vakr"),
        ("devices.0.hid", None, "devices[0].hid: is not the same as the id"),
        ("tombstones.1.id", NEW, "tombstones[1].hid: is not the same as the id"),
        ("tombstones.1", {"entity": "device", "id": NEW, "hid": NEW,
                          "retired_at": "2026-12-13T08:30:00Z"},
         "tombstones[1].id: is in the bundle already, as a record or as ended"),
    ],
)  # fmt: skip
def test_cfg016_a_pull_refuses_what_is_not_for_vakr(path: str, value: object, message: str) -> None:
    """CFG-016, E.43 #2: the format allows these bundles, and a pull does not.

    Args:
        path: What is changed.
        value: To what.
        message: The whole message.

    Returns:
        None

    Raises:
        AssertionError: If the pull takes it, or says something else.
    """
    read = read_bundle(changed(path, value))
    with pytest.raises(BundleError) as refused:
        check_pull(read, "vakr")
    assert str(refused.value) == message


def test_cfg016_a_pull_takes_one_shared_example_alone() -> None:
    """CFG-016, E.45 #11: of the eleven valid examples, two are full, hirdir's, and for vakr.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a pull takes another.
    """
    taken = []
    for path in VALID:
        read = read_bundle(path.read_bytes())
        try:
            check_pull(read, "vakr")
        except BundleError:
            continue
        taken.append(path.stem)
    assert taken == ["04-hirdir-after-join", "10-hirdir-ping"]


@pytest.mark.parametrize(
    "data",
    [
        REPLACEMENT.read_bytes()[:-400], b"", b"\xff\xfe", b"[" * 100_000, b'{"a": NaN}',
        b'{"a": 1e99999999999999999999}', b'{"a": ' + b"1" * 5_000 + b"}",
    ],
    ids=["cut-off", "empty", "not-utf-8", "too-deep", "nan", "huge-exponent", "huge-number"],
)  # fmt: skip
def test_cfg016_what_is_not_whole_json_is_refused(data: bytes) -> None:
    """CFG-016, E.43 #2: a bundle that was cut off is no JSON.

    Args:
        data: The bytes.

    Returns:
        None

    Raises:
        AssertionError: If it is read, or fails in another way.
    """
    assert refusal(data) == "is not whole JSON; it may have been cut off"


def test_cfg016_text_that_python_reads_and_others_would_not_is_refused() -> None:
    """CFG-016: a field that stands twice in one object, and half of a character.

    Python takes the last of two fields. A lone surrogate would stop a later print.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If one is read.
    """
    text = REPLACEMENT.read_text("utf-8")
    twice = text.replace('"label": "Example Ops"', '"label": "Other Ops", "label": "Example Ops"')
    assert refusal(twice.encode()) == "has a JSON object with one field twice"
    half = text.replace('"label": "Example Ops"', r'"label": "Example \ud83d"')
    assert refusal(half.encode()) == "operators[0].label: holds half of a character"
    whole = text.replace('"label": "Example Ops"', r'"label": "Example \ud83d\ude00"')
    assert read_bundle(whole.encode()).operators[0].label == "Example \U0001f600"


def test_cfg016_a_list_is_refused_at_its_first_bad_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """CFG-016: the records after the bad one are not built, however many there are.

    Args:
        monkeypatch: Counts the rows that are built.

    Returns:
        None

    Raises:
        AssertionError: If the whole list is built first.
    """
    built = []
    init = Row.__init__
    monkeypatch.setattr(Row, "__init__", lambda row, *a: (built.append(a[1]), init(row, *a))[1])
    assert refusal(changed("regions", [{}] * 1_000)) == "regions[0].id: is missing or empty"
    assert built == ["", "producer", "regions[0]"]


def test_cfg016_a_bundle_beyond_the_bounds_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """CFG-016, E.43, E.47: 32 MiB; the most regions, sites, devices, circuits and models.

    Args:
        monkeypatch: Lowers the bounds, so that no huge bundle is built.

    Returns:
        None

    Raises:
        AssertionError: If a bound is not kept.
    """
    assert bundle_module.MAX_RECORDS == {
        "regions": 1_000, "sites": 1_000, "devices": 5_000, "circuits": 20_000, "vendors": 2_000,
        "catalog_entries": 20_000}  # fmt: skip
    assert refusal(b" " * MAX_BUNDLE_BYTES) == "is not whole JSON; it may have been cut off"
    assert refusal(b" " * (MAX_BUNDLE_BYTES + 1)) == "is larger than 32 MiB"
    monkeypatch.setitem(bundle_module.MAX_RECORDS, "devices", 3)
    assert len(read_bundle(REPLACEMENT.read_bytes()).devices) == 3
    monkeypatch.setitem(bundle_module.MAX_RECORDS, "devices", 2)
    assert refusal(REPLACEMENT.read_bytes()) == "devices: holds more than 2 records"


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("contract", "netops/exchange/2", "contract: is version 2 of the format; vakr reads 1"),
        ("contract", "other", "contract: is not the shared format netops/exchange/1"),
        ("contract_version", "2.0.0", "contract_version: is not a version 1.x.y of the format"),
        ("generated_at", "2026-02-30T00:00:00Z",
         "generated_at: is not a time in UTC that ends in Z"),
        ("producer", None, "producer: is missing or empty"),
        ("devices", {}, "devices: must be a list"),
        ("devices.1", "x", "devices[1]: must be a JSON object"),
        ("devices.1.id", NEW, "devices[1].id: is the key of an earlier record too"),
        ("devices.1.hid", NEW, "devices[1].hid: is the key of an earlier record too"),
        ("devices.1.name", None, "devices[1].name: is missing or empty"),
        ("devices.1.name", "x" * 201, "devices[1].name: is longer than 200 characters"),
        ("devices.1.hostname", 5, "devices[1].hostname: must be text"),
        ("devices.1.form", None, "devices[1].form: must be text"),
        ("devices.1.replaces", ["x"],
         "devices[1].replaces: must be a list of UUIDs of version 7 in small letters"),
        ("devices.0.management_addresses.1.address", "2001:DB8::1",
         "devices[0].management_addresses[1].address: is not an IP address in its canonical form"),
        ("devices.0.management_addresses.1.address", "exa-wan-01.example.net",
         "devices[0].management_addresses[1].address: is not an IP address in its canonical form"),
        ("devices.0.management_addresses.1.primary", "no",
         "devices[0].management_addresses[1].primary: must be true or false"),
        ("devices.0.group_id", NEW,
         "devices[0].group_id: names a record that is not in device_groups"),
        ("regions.1.parent_id", "0193a8e2-6c1f-7a10-8b2c-3d4e5f000002",
         "regions[0].parent_id: is in a loop of regions"),
        ("sites.1.code", "EXA", "sites[1].code: is the code of an earlier site too"),
        ("sites.1.code", " exb", "sites[1].code: must be on one line, with no space around it"),
        ("circuits.1.enterprise_circuit_id", "EXC-000123",
         "circuits[1].enterprise_circuit_id: is the ID of an earlier circuit too"),
        ("circuits.1.a", None, "circuits[1].a: is missing or empty"),
        ("circuits.1.a.other_devices.0", {"interface": "Te1/1/1"},
         "circuits[1].a.other_devices[0].device_id: is missing or empty"),
        ("circuits.1.z.location_id", "0193a8e2-6c1f-7a10-8b2c-3d4e5f000020",
         "circuits[1].z.carrier_network_id: names a carrier network beside a site or location"),
        ("circuits.0.a.location_id", NEW,
         "circuits[0].a.location_id: names a record that is not in locations"),
        ("devices.1.location_id", NEW,
         "devices[1].location_id: names a record that is not in locations"),
        ("sites.0.time_zone", "posixrules", "sites[0].time_zone: is not an IANA time zone"),
        ("sites.0.time_zone", "Factory", "sites[0].time_zone: is not an IANA time zone"),
        ("sites.0.time_zone", "", "sites[0].time_zone: must not be empty"),
        ("devices.1.form", "", "devices[1].form: must not be empty"),
        ("devices.1.site_id", "", "devices[1].site_id: must not be empty"),
        ("devices.1.hid", "", "devices[1].hid: must not be empty"),
        ("devices.1.registrations.0.id", "", "devices[1].registrations[0].id: must not be empty"),
        ("devices.0.management_addresses.1.address", "fe80::1%eth0",
         "devices[0].management_addresses[1].address: is not an IP address in its canonical form"),
        ("circuits.1.up_mbps", 10**18, "circuits[1].up_mbps: is not a rate in Mb/s"),
        ("circuits.1.up_mbps", -1, "circuits[1].up_mbps: is not a rate in Mb/s"),
        ("circuits.1.up_mbps", True, "circuits[1].up_mbps: is not a rate in Mb/s"),
    ],
)  # fmt: skip
def test_cfg016_what_breaks_the_format_is_refused(path: str, value: object, message: str) -> None:
    """CFG-016, E.43 #2: the rules that the shared examples don't cover.

    Args:
        path: What is changed.
        value: To what.
        message: The whole message.

    Returns:
        None

    Raises:
        AssertionError: If it is read, or the message differs.
    """
    assert refusal(changed(path, value)) == message


def test_cfg016_a_refusal_holds_no_value_of_the_bundle() -> None:
    """CFG-016, SEC-003: a secret in the wrong place, or in another file, stays out of it.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a message or its chain holds the text.
    """
    for path in ("contract", "mode", "generated_at", "audience", "devices.0.site_id",
                 "devices.0.registrations.0.system", "sites.0.time_zone"):  # fmt: skip
        value = {"hunter2": 1} if path == "mode" else "hunter2 hunter2"
        assert "hunter2" not in refusal(changed(path, value)), path
    with pytest.raises(BundleError) as refused:
        read_bundle(b'{"token": "hunter2"')
    assert refused.value.__suppress_context__
    assert "hunter2" not in str(refused.value)


def test_cfg016_unknown_names_are_bounded_and_harmless() -> None:
    """CFG-016, E.43 #3: at most 20 names of 64 characters, with nothing a terminal obeys.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a name is too long, unsafe, or a value.
    """
    given = replacement()
    given["shelf"] = "value"
    given["x_hirdir_note"] = "a producer's own"
    for device in given["devices"]:
        device["os\x1b[2J"] = "value"
    given["devices"][0]["registrations"][0]["by"] = "value"
    given["circuits"][0] |= {f"{'n' * 80}{n}": "value" for n in range(2)}
    given["circuits"][1] |= {f"extra{n}": "value" for n in range(30)}
    unknown = read_bundle(raw(given)).unknown
    assert unknown[:4] == ("shelf", "devices.os?[2J", "devices.registrations.by",
                           "circuits." + "n" * 55)  # fmt: skip
    assert (len(unknown), max(map(len, unknown))) == (20, 64)


def test_cfg016_words_that_vakr_does_not_know_are_carried() -> None:
    """E.43 #3: a later version 1.x may add a word, so the plan gets the record with it.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a word is lost or refuses the bundle.
    """
    given = replacement()
    given["devices"][0]["registrations"][0]["status"] = "paused\n"
    given["devices"][0]["form"] = "chassis"
    given["tombstones"][0] |= {"reason": "lost", "entity": "shelf"}
    del given["tombstones"][1]["reason"]
    read = read_bundle(raw(given))
    (registration,) = read.devices[0].registrations
    assert (registration.status, read.devices[0].form) == ("paused?", "chassis")
    assert [(t.entity, t.reason) for t in read.tombstones] == [("shelf", "lost"), ("device", None)]
