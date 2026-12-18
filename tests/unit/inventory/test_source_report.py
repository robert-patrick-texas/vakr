"""What vakr tells hirdir of each device (CFG-023, META-023, blueprint E.43 #30, #31).

Each test writes polls of one or two positions into a store, and reads the rows
that a report would have.

Dependencies:
    pytest; tests.unit.query.query_testkit, tests.unit.inventory.source_small.

Example:
    $ uv run pytest tests/unit/inventory/test_source_report.py
"""

from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest

from tests.unit.inventory.source_small import H, device, doc
from tests.unit.inventory.source_worlds import pulled
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.enums import (
    AdminState,
    CollectorState,
    DeviceForm,
    IcmpState,
    PollExecution,
    ReachabilityStrategy,
    SnmpState,
    UptimeContinuity,
)
from vakr.domain.inventory import Device
from vakr.domain.source import FromSource
from vakr.inventory.source.report import ReportFile, Row, report_files
from vakr.inventory.source.report_text import NO_OWN_STATE, row_lines
from vakr.query.positions import TooManyDevicesError
from vakr.query.settings import QueryLimits

type Records = dict[str, list[dict[str, str]]]


def joined(fleet: Fleet, number: int = 1, **fields: Any) -> Device:
    """Add a device that hirdir has as record ``number``.

    Args:
        fleet: The stores.
        number: The record in hirdir.
        **fields: Device fields.

    Returns:
        Device: The stored device.

    Raises:
        None
    """
    return fleet.device(f"r{number}", hid=UUID(H(number)), poll_address=f"192.0.2.{number}",
                        **fields)  # fmt: skip


def report(fleet: Fleet, *devices: dict[str, Any], telemetry: bool = True) -> Records:
    """Write the report that follows from the stores and one bundle.

    Args:
        fleet: The stores.
        *devices: The devices of the bundle; record 1 alone when left out.
        telemetry: ``False`` for a node whose telemetry can't be read.

    Returns:
        Records: The rows by kind of file.

    Raises:
        None
    """
    bundle = pulled(doc(devices=devices or [device(1, "r1", "192.0.2.1")]))
    files = report_files(bundle, "vakr", fleet.queries(telemetry=telemetry).sights().devices)
    return {file.entity: file.envelope["records"] for file in files}


def said(records: Records) -> list[tuple[str | None, str | None]]:
    """Return what the rows of the items say was seen.

    Args:
        records: The report.

    Returns:
        list[tuple[str | None, str | None]]: The status and its time, row by row.

    Raises:
        None
    """
    return [(r.get("observed_status"), r.get("observed_at")) for r in records["items"]]


def seen(ago: float) -> str:
    """Write a time as a row has it.

    Args:
        ago: Seconds before now.

    Returns:
        str: ISO 8601 in UTC.

    Raises:
        None
    """
    return (NOW - timedelta(seconds=ago)).isoformat()


UP, LOSS, DOWN = IcmpState.REACHABLE, IcmpState.IMPAIRED, IcmpState.UNREACHABLE
ANSWERS, SILENT = SnmpState.RESPONDING, SnmpState.TIMEOUT


@pytest.mark.parametrize(
    ("poll", "status"),
    [
        ({}, "online"),
        ({"snmp": SILENT}, "online"),
        ({"snmp": SnmpState.ERROR}, "online"),
        ({"snmp": SnmpState.PARTIAL}, "online"),
        ({"continuity": UptimeContinuity.RESET_DETECTED, "uptime_ticks": 100}, "online"),
        ({"icmp": LOSS}, "degraded"),
        ({"icmp": DOWN, "snmp": ANSWERS}, "degraded"),
        ({"icmp": DOWN, "snmp": None}, "unreachable"),
        ({"icmp": DOWN, "snmp": SILENT}, "unreachable"),
        ({"icmp": None, "snmp": SILENT, "reachability": ReachabilityStrategy.SNMP_ONLY},
         "unreachable"),
        ({"icmp": UP, "snmp": None, "reachability": ReachabilityStrategy.ICMP_ONLY}, "online"),
    ],
    ids=lambda value: value if isinstance(value, str) else None,
)  # fmt: skip
def test_cfg023_what_one_position_sees(poll: dict[str, Any], status: str) -> None:
    """Each state of E.2 that has a reading gives its word, with the time of that reading.

    Args:
        poll: The last poll.
        status: hirdir's word.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = joined(fleet)
    fleet.poll(one, ago=30, **poll)
    newest = 30 if poll.get("snmp", ANSWERS) is None else 28  # SNMP is read two seconds later
    assert report(fleet) == {"items": [{
        "hid": H(1), "external_id": str(one.id), "observed_status": status,
        "observed_at": seen(newest)}]}  # fmt: skip


@pytest.mark.parametrize(
    ("east", "west", "status"),
    [(UP, UP, "online"), (UP, LOSS, "degraded"), (UP, DOWN, "degraded"), (LOSS, DOWN, "degraded"),
     (DOWN, DOWN, "unreachable")],
)  # fmt: skip
def test_cfg023_two_positions(east: IcmpState, west: IcmpState, status: str) -> None:
    """Down counts only where every position says so; the newest reading gives the time.

    Args:
        east: What one position sees.
        west: What the other sees.
        status: hirdir's word.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    one = joined(fleet)
    fleet.poll(one, icmp=east, snmp=None, ago=40, position="east")
    fleet.poll(one, icmp=west, snmp=None, ago=20, position="west")
    assert said(report(fleet)) == [(status, seen(20))]


def test_cfg023_a_stale_position_counts_for_nothing() -> None:
    """One position says down, and the other stopped polling an hour ago: only the first counts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    one = joined(fleet)
    fleet.poll(one, icmp=UP, snmp=None, ago=3600, position="west")
    fleet.poll(one, icmp=DOWN, snmp=None, ago=100, position="east")
    assert said(report(fleet)) == [("unreachable", seen(100))]
    # Nor does the time of a newer reading, where its collector is in trouble itself.
    fleet.poll(one, icmp=UP, snmp=None, ago=10, position="west")
    fleet.health(position="west", state=CollectorState.DEGRADED)
    assert said(report(fleet)) == [("unreachable", seen(100))]


def _never(fleet: Fleet) -> None:
    """Add a device that was never polled.

    Args:
        fleet: The stores.

    Returns:
        None

    Raises:
        None
    """
    joined(fleet)


def _stale(fleet: Fleet) -> None:
    """Add a device that was down an hour ago, and not polled since.

    Args:
        fleet: The stores.

    Returns:
        None

    Raises:
        None
    """
    fleet.poll(joined(fleet), icmp=DOWN, snmp=None, ago=3600)


def _not_attempted(fleet: Fleet) -> None:
    """Add a device whose last poll was not attempted.

    Args:
        fleet: The stores.

    Returns:
        None

    Raises:
        None
    """
    one = joined(fleet)
    fleet.poll(one, icmp=DOWN, snmp=None, ago=60)
    fleet.poll(one, icmp=None, snmp=None, ago=1, execution=PollExecution.NOT_ATTEMPTED)


def _changed(**change: Any) -> Any:
    """Return a step that polls a device, and then gives it a new address or a new key.

    Args:
        **change: The fields that change.

    Returns:
        Any: The step.

    Raises:
        None
    """

    def step(fleet: Fleet) -> None:
        """Poll the device as it was, then change it.

        Args:
            fleet: The stores.

        Returns:
            None

        Raises:
            None
        """
        was = joined(fleet)
        fleet.poll(was, icmp=DOWN, snmp=None, ago=10)
        with fleet.uow() as uow:
            uow.devices.update(replace(was, updated_at=NOW - timedelta(seconds=5), **change),
                               writer=was.managed_by)  # fmt: skip
            uow.commit()

    return step


def _sick_collector(fleet: Fleet) -> None:
    """Add a device that looks down to a collector that is in trouble itself.

    Args:
        fleet: The stores.

    Returns:
        None

    Raises:
        None
    """
    fleet.poll(joined(fleet), icmp=DOWN, snmp=None)
    fleet.health(state=CollectorState.DEGRADED)


def _stopped(state: AdminState) -> Any:
    """Return a step that adds a stopped device, which still looks down.

    Args:
        state: Its state.

    Returns:
        Any: The step.

    Raises:
        None
    """
    return lambda fleet: fleet.poll(joined(fleet, own_admin_state=state), icmp=DOWN, snmp=None)


@pytest.mark.parametrize(
    "happens",
    [_never, _stale, _not_attempted, _sick_collector, _stopped(AdminState.MAINTENANCE),
     _stopped(AdminState.DISABLED), _changed(poll_address="192.0.2.77"), _changed(name="new")],
)  # fmt: skip
def test_meta023_missing_data_is_never_sent_as_down(happens: Any) -> None:
    """META-023: without a fresh reading, or while a person stopped it, the row has no status.

    Args:
        happens: What is in the stores.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    happens(fleet)
    (row,) = report(fleet)["items"]
    assert set(row) == {"hid", "external_id"}


def test_meta023_unreadable_telemetry_only_confirms() -> None:
    """Storage trouble is no reason to call a device down: the row has no status.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.poll(joined(fleet), icmp=DOWN, snmp=None)
    assert said(report(fleet, telemetry=False)) == [(None, None)]
    assert fleet.queries(telemetry=False).sights().problem == "no telemetry database yet"
    assert fleet.queries().sights().problem is None


@pytest.mark.parametrize(("ago", "counts"), [(121, False), (119, True)])
def test_e43_a_reading_counts_two_minutes_after_a_change(ago: int, *, counts: bool) -> None:
    """E.43 #31: what was seen of the old hardware or address says nothing of the new one.

    A peer hears of a change up to a minute later, so its next reading may still be of the old.

    Args:
        ago: Seconds since the reading; the device changed four minutes ago.
        counts: Whether vakr may report it.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = joined(fleet, created_at=NOW - timedelta(hours=1), updated_at=NOW - timedelta(minutes=4))
    fleet.poll(one, icmp=DOWN, snmp=None, ago=ago)
    assert said(report(fleet)) == [("unreachable", seen(ago)) if counts else (None, None)]


def test_e43_a_stack_goes_in_the_file_of_device_groups() -> None:
    """E.43 #30: by the bundle's form, else by vakr's; a file without a row is not there.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    ids = {n: str(joined(fleet, n, from_source=FromSource(form=form)).id)
           for n, form in enumerate((None, DeviceForm.SINGLE, None, DeviceForm.STACK,
                                     DeviceForm.STACK), 1)}  # fmt: skip
    old = device(4, "r4")
    del old["form"]
    rows = [device(1, "r1", form="cluster_member"), device(2, "r2", form="stack"),
            device(3, "r3", form="cluster"), old, device(5, "r5", form="no such form")]  # fmt: skip
    found = report(fleet, *rows)
    assert [r["external_id"] for r in found["items"]] == [ids[1]]
    assert [r["external_id"] for r in found["device_groups"]] == [ids[2], ids[3], ids[4], ids[5]]
    assert set(report(fleet, rows[1])) == {"device_groups"}


def test_e43_only_what_hirdir_asks_about_has_a_row() -> None:
    """E.43 #31: a row would register again what a person took away in hirdir.

    So there is none for a device whose box was cleared, that is retired on either side, that
    the bundle leaves out, or that vakr doesn't have under this key.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    for n in (1, 2, 4, 5):
        joined(fleet, n)
    joined(fleet, 3, own_admin_state=AdminState.RETIRED)
    fleet.device("vakr's own", poll_address="192.0.2.99")
    assert report(fleet, device(1, "r1", status="suspended")) == {}  # a word of a later hirdir
    found = report(
        fleet, device(1, "r1", status="pending"), device(2, "r2", status="removed"),
        device(3, "r3"), device(4, "r4", status=None), device(6, "r6"),
        device(5, "r5", status="not_reported"),
    )  # fmt: skip
    assert [r["hid"] for r in found["items"]] == [H(1), H(5)]
    assert report(fleet, device(1, "r1", record_status="retired")) == {}


def test_e43_new_hardware_is_confirmed_before_the_apply() -> None:
    """E.43 #31: hirdir moved vakr's ID to the new hardware, and nobody applied that yet.

    The row has the new key, so that hirdir marks nothing, and no status: vakr hasn't taken it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    old = joined(fleet)
    fleet.poll(old)
    known = [{"system": "vakr", "status": "registered", "id": str(old.id).upper()}]
    new = device(2, "r1", replaces=[1], registrations=known)
    assert report(fleet, new) == {"items": [{"hid": H(2), "external_id": str(old.id)}]}
    # Where hirdir asks about the old one too, its own row stands, and there is no second one.
    assert [r["hid"] for r in report(fleet, device(1, "r1"), new)["items"]] == [H(1)]


def test_e43_an_open_match_is_not_reported() -> None:
    """A device that hirdir knows by vakr's ID, and that nobody has matched: a person decides.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = fleet.device("r1", poll_address="192.0.2.1")
    known = [{"system": "vakr", "status": "registered", "id": str(one.id)}]
    assert report(fleet, device(1, "r1", registrations=known)) == {}


def test_meta023_a_report_never_leaves_some_out_unseen() -> None:
    """More devices than one list reads: an error, because hirdir would mark the rest as gone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    for n in (1, 2, 3):
        joined(fleet, n)
    assert len(fleet.queries(limits=QueryLimits(max_devices=3)).sights().devices) == 3
    with pytest.raises(TooManyDevicesError, match="more than 2 devices"):
        fleet.queries(limits=QueryLimits(max_devices=2)).sights()


@pytest.mark.parametrize(
    ("version", "takes"), [("1.0.0", False), ("1.0.9", False), ("1.1.0", True), ("1.10.0", True)]
)
def test_e45_vakrs_own_state_goes_to_a_hirdir_that_takes_it(version: str, takes: bool) -> None:
    """META-023, E.45 #13: a row gives vakr's own state once hirdir's bundle is 1.1.0 or later.

    hirdir 0.9.27 and earlier refuse a whole file with a column that they don't know. A Ping
    device that nobody polled yet has no status, and its state goes all the same.

    Args:
        version: The version of the format that hirdir's bundle has.
        takes: Whether the row gives the state.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = joined(fleet, own_admin_state=AdminState.PING)
    bundle = pulled(doc(devices=[device(1, "r1", "192.0.2.1")]) | {"contract_version": version})
    files = report_files(bundle, "vakr", fleet.queries().sights().devices)
    row = {"hid": H(1), "external_id": str(one.id)}
    assert [r.record for f in files for r in f.rows] == [
        row | {"own_admin_state": "ping"} if takes else row]  # fmt: skip


def test_e45_the_report_gives_vakrs_own_layer_not_the_state_that_counts() -> None:
    """META-023, META-026, E.45 #1, #13: hirdir's Ping counts; the row says vakr's own state.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = joined(fleet, own_admin_state=AdminState.MAINTENANCE,
                 from_source=FromSource(admin_state=AdminState.PING))  # fmt: skip
    assert (one.admin_state, one.in_maintenance) == (AdminState.PING, True)
    bundle = pulled(doc(devices=[device(1, "r1", "192.0.2.1")]) | {"contract_version": "1.1.0"})
    files = report_files(bundle, "vakr", fleet.queries().sights().devices)
    assert [r.record.get("own_admin_state") for f in files for r in f.rows] == ["maintenance"]


def test_e45_a_dry_run_shows_the_state_or_says_why_not() -> None:
    """E.45 #13: ``--dry-run`` gives each device's own state, or one line on why there is none.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    bare = Row("r1", H(1), "k1")
    assert row_lines((ReportFile("items", (bare,)),), None, str) == [
        "the report would have 1 device(s); nothing was sent",
        "  r1: no status",
        NO_OWN_STATE,
    ]
    stated = replace(bare, own=AdminState.MAINTENANCE)
    assert row_lines((ReportFile("items", (stated,)),), None, str)[1:] == [
        "  r1: no status; state maintenance"
    ]
