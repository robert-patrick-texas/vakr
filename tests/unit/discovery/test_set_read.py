"""Tests for the bounded read of an object set (ADR-038, DISC-002, DISC-008, E.46).

Dependencies:
    tests.simulators.snmp.hardware_dataset: The simulator's hardware shapes.
    tests.unit.discovery.objset_session: In-memory sessions, one over vakr's request engine.

Example:
    >>> sorted(SETS)
    ['cisco-stackwise', 'entity-physical']
"""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from tests.contract import contract_samples as s
from tests.simulators.snmp.hardware_dataset import (
    CSW_PORT,
    CSW_SWITCH,
    ENT,
    PID,
    STACK_CODE,
    STACK_SERIALS,
    hardware_records,
)
from tests.simulators.snmp.snmprec import Record
from tests.unit.discovery.objset_session import EngineSession, RecordSession
from vakr.adapters.snmp.pdu import PduKind
from vakr.app.collector.discovery_sets import _stored
from vakr.discovery.set_fetch import render
from vakr.discovery.set_read import SetReading, read_set
from vakr.domain.object_sets import (
    ENTITY_SET,
    MAX_ROWS_PER_OBJECT,
    MAX_VALUE_CHARS,
    STACKWISE_SET,
    ObjectSet,
    RowFilter,
    Syntax,
)
from vakr.domain.set_changes import apply_read
from vakr.domain.set_values import MAX_ROW_INDEX_CHARS, ReadOutcome
from vakr.policy.object_sets_file import packaged_sets
from vakr.ports.snmp import GetResult, Oid, ValueKind, VarBind, WalkResult, parse_oid

SETS = {r.object_set.name: r.object_set for r in packaged_sets()}
_AT = datetime(2026, 12, 1, tzinfo=UTC)
_DEVICE = s.device("rtr-7")


def _rows(values: tuple[tuple[str, str, str], ...], name: str) -> dict[str, str]:
    """Return one object's rows.

    Args:
        values: A reading's values.
        name: The object.

    Returns:
        dict[str, str]: Row index to value.

    Raises:
        None
    """
    return {r: v for o, r, v in values if o == name}


def test_disc002_entity_physical_keeps_chassis_and_stack_rows() -> None:
    """DISC-002, E.46 #15: a stack of three keeps its stack row and three chassis rows.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    reading = asyncio.run(read_set(RecordSession(hardware_records("stack3")), SETS[ENTITY_SET]))
    assert reading.outcome is ReadOutcome.COMPLETE
    assert set(_rows(reading.values, "class").values()) == {"3", "11"}
    assert set(STACK_SERIALS.values()) <= set(_rows(reading.values, "serial_num").values())
    assert len(_rows(reading.values, "class")) == 4  # no power supply, fan or port
    assert PID in _rows(reading.values, "model_name").values()


def test_adr038_stackwise_reads_members_and_ports() -> None:
    """ADR-038 decision 3: the switch table and the stack ports of a stack of three.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    session = RecordSession(hardware_records("stack3"))
    reading = asyncio.run(read_set(session, SETS[STACKWISE_SET]))
    assert reading.outcome is ReadOutcome.COMPLETE
    assert sorted(_rows(reading.values, "switch_number").values()) == ["1", "2", "3"]
    assert all(len(m) == 17 for m in _rows(reading.values, "mac").values())
    assert len(_rows(reading.values, "port_state")) == 6
    # E.46 #22: the switch table's other columns by GET at its rows; the port table walked.
    assert set(_rows(reading.values, "role")) == set(_rows(reading.values, "switch_number"))
    assert (session.walks, session.gets) == (2, 1)


def test_adr038_stack_with_a_member_missing() -> None:
    """ADR-038: switch 3 gone keeps its switch row; its chassis row is absent.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    session = RecordSession(hardware_records("stack_missing"))
    entity = asyncio.run(read_set(session, SETS[ENTITY_SET]))
    stack = asyncio.run(read_set(session, SETS[STACKWISE_SET]))
    assert STACK_SERIALS[3] not in _rows(entity.values, "serial_num").values()
    assert sorted(_rows(stack.values, "switch_number").values()) == ["1", "2", "3"]


def test_e46_requires_unanswered_is_unsupported() -> None:
    """E.46 #15: a router has no switch table, so nothing else is asked.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    session = RecordSession(hardware_records("router"))
    reading = asyncio.run(read_set(session, SETS[STACKWISE_SET]))
    assert reading.outcome is ReadOutcome.UNSUPPORTED
    assert set(reading.unsupported) == {o.name for o in SETS[STACKWISE_SET].objects}
    assert reading.values == ()
    assert session.walks == 1


def test_disc008_no_entity_mib_is_unsupported_never_blank() -> None:
    """DISC-008: a device without ENTITY-MIB gives no value, with the reason unsupported.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    reading = asyncio.run(read_set(RecordSession(hardware_records("none")), SETS[ENTITY_SET]))
    assert reading.outcome is ReadOutcome.UNSUPPORTED
    assert reading.values == ()


def test_e46_a_long_value_is_cut_and_the_read_partial() -> None:
    """E.46: a value over MAX_VALUE_CHARS is cut there, and the read is partial.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    records = [r if r.oid[: len(ENT) + 1] != (*ENT, 2) else replace(r, value="x" * 2000)
               for r in hardware_records("router")]  # fmt: skip
    reading = asyncio.run(read_set(RecordSession(records), SETS[ENTITY_SET]))
    assert reading.outcome is ReadOutcome.PARTIAL
    assert {len(v) for v in _rows(reading.values, "descr").values()} == {MAX_VALUE_CHARS}


def test_e46_a_value_of_another_type_fails_its_object() -> None:
    """E.46 #4: an integer object that answers text is never guessed at.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    records = [r if r.oid[: len(ENT) + 1] != (*ENT, 4) else Record(r.oid, "4", "seven")
               for r in hardware_records("router")]  # fmt: skip
    reading = asyncio.run(read_set(RecordSession(records), SETS[ENTITY_SET]))
    assert reading.outcome is ReadOutcome.PARTIAL
    assert reading.failed == ("contained_in",)


def test_e46_the_row_filter_picks_from_the_whole_column_in_one_get() -> None:
    """DISC-002, E.46 #22: a large table keeps its chassis rows; their columns come in one GET.

    300 port(10) rows of switch 1 come before the chassis rows of switches 2 and 3. The
    row limit counts the kept rows only, so no chassis row is lost.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    records = hardware_records("stack3") + [Record((*ENT, 5, 1100 + n), "2", "10")
                                            for n in range(300)]  # fmt: skip
    session = RecordSession(records)
    reading = asyncio.run(read_set(session, SETS[ENTITY_SET]))
    assert reading.outcome is ReadOutcome.COMPLETE
    assert sorted(_rows(reading.values, "class"), key=int) == ["1", "1000", "2000", "3000"]
    assert set(STACK_SERIALS.values()) <= set(_rows(reading.values, "serial_num").values())
    assert (session.walks, session.gets) == (1, 1)


def test_e46_a_row_index_too_long_fails_its_object_not_the_discovery() -> None:
    """DISC-008, E.46 #22: a row the store can't key is left out, and its object fails.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    long_row = (*ENT, 5, *([65] * 100))  # a text index of 100 letters: 299 characters
    session = RecordSession([*hardware_records("router"), Record(long_row, "2", "3")])
    reading = asyncio.run(read_set(session, SETS[ENTITY_SET]))
    assert reading.outcome is ReadOutcome.PARTIAL
    assert reading.failed == ("class",)
    assert max(len(r) for _, r, _ in reading.values) <= MAX_ROW_INDEX_CHARS
    assert _stored(_DEVICE, ENTITY_SET, reading, _AT).values  # the store takes it


class _StopsEarly(RecordSession):
    """A session whose walks stop before the end, as at ``snmp.max_walk_rows`` or a timeout."""

    def __init__(self, records: list[Record], root: Oid | None = None) -> None:
        """Serve the records; stop one walk early, or every walk.

        Args:
            records: The device's records.
            root: The object whose walk stops early; ``None`` stops every walk.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(records)
        self._root = root

    async def walk(self, root: Oid) -> WalkResult:
        """Return the walk, marked as stopped early for the chosen object.

        Args:
            root: The subtree.

        Returns:
            WalkResult: The varbinds; not complete for the chosen object.

        Raises:
            None
        """
        complete = self._root is not None and root != self._root
        return replace(await super().walk(root), complete=complete)


def _store_keeps(name: str, earlier: SetReading, later: SetReading) -> bool:
    """Tell whether a later read leaves every value of an earlier one in the store (DISC-008).

    Args:
        name: The set.
        earlier: A complete read, stored first.
        later: The read to apply.

    Returns:
        bool: True when the values stay as they were, and no change is written.

    Raises:
        None
    """
    old = _stored(_DEVICE, name, earlier, _AT)
    new = _stored(_DEVICE, name, later, _AT + timedelta(days=1))
    after, found = apply_read(False, old.values, new.read, new.values, "discovery")
    return set(after) == set(old.values) and not found


def test_disc008_a_row_filter_walk_cut_short_keeps_every_stored_row() -> None:
    """DISC-008, E.46 #7, #23: the class column's walk stops at ``snmp.max_walk_rows``.

    vakr's request engine stops it after 10 of 13 rows. Those rows are part of
    the table, so nothing else is asked, the read fails, and the store keeps
    every value of the earlier read.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    records = hardware_records("stack3")
    earlier = asyncio.run(read_set(RecordSession(records), SETS[ENTITY_SET]))
    session = EngineSession(records, max_walk_rows=10)
    reading = asyncio.run(read_set(session, SETS[ENTITY_SET]))
    assert reading.outcome is ReadOutcome.FAILED
    assert reading.failed == tuple(o.name for o in SETS[ENTITY_SET].objects)
    assert [p.kind.value for p in session.transport.sent] == ["getbulk"]
    assert _store_keeps(ENTITY_SET, earlier, reading)


def test_disc008_a_requires_walk_cut_short_keeps_every_stored_row() -> None:
    """DISC-008, E.46 #7, #23: the switch table's walk times out part way.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    records = hardware_records("stack3")
    earlier = asyncio.run(read_set(RecordSession(records), SETS[STACKWISE_SET]))
    session = _StopsEarly(records, (*CSW_SWITCH, 1))
    reading = asyncio.run(read_set(session, SETS[STACKWISE_SET]))
    assert reading.outcome is ReadOutcome.FAILED
    assert set(reading.failed) == {o.name for o in SETS[STACKWISE_SET].objects}
    assert (session.walks, session.gets) == (1, 0)
    assert _store_keeps(STACKWISE_SET, earlier, reading)


def test_disc008_a_walk_of_another_table_cut_short_fails_that_object_alone() -> None:
    """DISC-008, E.46 #7: the stack ports' walk stops early; the switch rows are read.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    session = _StopsEarly(hardware_records("stack3"), (*CSW_PORT, 1))
    reading = asyncio.run(read_set(session, SETS[STACKWISE_SET]))
    assert reading.outcome is ReadOutcome.PARTIAL
    assert reading.failed == ("port_state",)
    assert sorted(_rows(reading.values, "role").values()) == ["1", "2", "4"]


def test_e46_a_value_of_another_type_in_requires_fails_it_alone() -> None:
    """E.46 #24: switch 2's number answers as text; the other switches' rows are read.

    The read is partial with a failed object, so the report leaves it out (E.46 #39).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    bad = (*CSW_SWITCH, 1, 2000)
    records = [Record(r.oid, "4", "two") if r.oid == bad else r
               for r in hardware_records("stack3")]  # fmt: skip
    earlier = asyncio.run(read_set(RecordSession(hardware_records("stack3")), SETS[STACKWISE_SET]))
    reading = asyncio.run(read_set(RecordSession(records), SETS[STACKWISE_SET]))
    assert reading.outcome is ReadOutcome.PARTIAL
    assert reading.failed == ("switch_number",)
    assert sorted(_rows(reading.values, "role")) == ["1000", "2000", "3000"]  # still read there
    assert _store_keeps(STACKWISE_SET, earlier, reading)  # nothing erased, no false history


def test_disc008_a_get_with_no_answer_fails_the_read() -> None:
    """DISC-008, E.46 #7, #62: the GET that holds the model names times out after a swap.

    Every member has a new serial number and model. The GET of the serial numbers
    answers and the one of the models does not. Keeping the old models beside the
    new serial numbers would mix two reads, so the read fails and the store keeps
    every value.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    records = hardware_records("stack3")
    earlier = asyncio.run(read_set(RecordSession(records), SETS[ENTITY_SET]))
    swapped = [Record(r.oid, r.tag, f"{r.value}X") if r.oid[: len(ENT) + 1] in (
        (*ENT, 11), (*ENT, 13)) and r.value else r for r in records]  # fmt: skip
    session = EngineSession(swapped)
    answer = session.transport.script
    session.transport.script = lambda pdu: None if pdu.kind is PduKind.GET and any(
        o[: len(ENT) + 1] == (*ENT, 13) for o in pdu.oids) else answer(pdu)  # fmt: skip
    reading = asyncio.run(read_set(session, SETS[ENTITY_SET]))
    assert reading.outcome is ReadOutcome.FAILED
    assert reading.failed == tuple(o.name for o in SETS[ENTITY_SET].objects)
    assert _store_keeps(ENTITY_SET, earlier, reading)


def test_disc008_a_column_walk_cut_short_in_a_table_of_two_fails_the_read() -> None:
    """DISC-008, E.46 #62: a set with two columns of one table and no anchor walks each.

    When one walk stops early, the other column's new rows would sit beside the
    stopped one's old rows, so the read fails.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    objects = tuple(o for o in SETS[STACKWISE_SET].objects if o.name in ("role", "state"))
    two = ObjectSet("two-columns", objects)
    role = next(o for o in objects if o.name == "role")
    session = _StopsEarly(hardware_records("stack3"), parse_oid(role.oid))
    reading = asyncio.run(read_set(session, two))
    assert reading.outcome is ReadOutcome.FAILED
    assert set(reading.failed) == {"role", "state"}


def test_e46_an_unanswered_second_anchor_is_unsupported() -> None:
    """E.46 #23: ``requires`` answers and the row filter's column does not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    names = ("switch_number", "role", "class", "serial_num")
    objects = tuple(o for n in (STACKWISE_SET, ENTITY_SET) for o in SETS[n].objects
                    if o.name in names)  # fmt: skip
    both = ObjectSet("both", objects, requires="switch_number", rows=RowFilter("class", ("3",)))
    no_entity = [r for r in hardware_records("stack3") if r.oid[: len(ENT)] != ENT]
    reading = asyncio.run(read_set(RecordSession(no_entity), both))
    assert reading.outcome is ReadOutcome.UNSUPPORTED
    assert set(reading.unsupported) == set(names)
    assert reading.values == ()


async def _read_both(session: EngineSession) -> list[SetReading]:
    """Read both packaged sets in one session, as one discovery does.

    Args:
        session: The session.

    Returns:
        list[SetReading]: The two readings.

    Raises:
        None
    """
    return [await read_set(session, SETS[name]) for name in (ENTITY_SET, STACKWISE_SET)]


def test_e46_a_stack_of_three_takes_nine_requests() -> None:
    """E.46 #22: a stack of three takes 9 SNMP requests for both sets, each in one packet (E.74).

    ``entity-physical``: two GETBULKs of the class column, then 40 values in
    four GETs, since 13 texts fit in one packet (36 values in three GETs before the
    maker's code, E.76). ``cisco-stackwise``: a GETBULK of the switch numbers, one
    of the stack ports, then one GET of 9 values. Before, each of the switch
    table's four columns took its own GETBULK.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    session = EngineSession(hardware_records("stack3"))
    readings = asyncio.run(_read_both(session))
    assert [r.outcome for r in readings] == [ReadOutcome.COMPLETE] * 2
    kinds = [p.kind.value for p in session.transport.sent]
    assert kinds == ["getbulk", "getbulk", *["get"] * 4, "getbulk", "getbulk", "get"]


def test_e46_a_column_of_another_table_is_walked_whole() -> None:
    """E.46 #15, #22: a row filter keeps rows of its own table alone; the stack ports are walked.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    objects = tuple(o for name in (ENTITY_SET, STACKWISE_SET) for o in SETS[name].objects
                    if o.name in ("class", "serial_num", "port_state"))  # fmt: skip
    mixed = ObjectSet("mixed", objects, rows=RowFilter("class", ("3",)))
    session = RecordSession(hardware_records("stack3"))
    reading = asyncio.run(read_set(session, mixed))
    assert sorted(_rows(reading.values, "serial_num").values()) == sorted(STACK_SERIALS.values())
    assert len(_rows(reading.values, "port_state")) == 6
    assert (session.walks, session.gets) == (2, 1)


def test_e46_requires_in_the_filters_table_keeps_the_kept_rows_alone() -> None:
    """E.46 #15: the row filter holds for every column of its table, ``requires`` too.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    chassis = ObjectSet("chassis", SETS[ENTITY_SET].objects, requires="descr",
                        rows=RowFilter("class", ("3",)))  # fmt: skip
    reading = asyncio.run(read_set(RecordSession(hardware_records("stack3")), chassis))
    assert reading.outcome is ReadOutcome.COMPLETE
    assert set(_rows(reading.values, "descr")) == {"1000", "2000", "3000"}
    assert set(_rows(reading.values, "model_name")) == {"1000", "2000", "3000"}


def test_e46_requires_of_another_table_keeps_its_own_rows() -> None:
    """E.46 #22: each anchor serves its own table; the filter does not cut the switch rows.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    wanted = ("switch_number", "role", "class", "serial_num")
    objects = tuple(o for name in (STACKWISE_SET, ENTITY_SET) for o in SETS[name].objects
                    if o.name in wanted)  # fmt: skip
    both = ObjectSet("both", objects, requires="switch_number", rows=RowFilter("class", ("11",)))
    session = RecordSession(hardware_records("stack3"))
    reading = asyncio.run(read_set(session, both))
    assert reading.outcome is ReadOutcome.COMPLETE
    assert set(_rows(reading.values, "switch_number")) == {"1000", "2000", "3000"}
    assert set(_rows(reading.values, "role")) == {"1000", "2000", "3000"}
    assert set(_rows(reading.values, "serial_num")) == {"1"}  # the stack(11) row
    assert (session.walks, session.gets) == (2, 1)


def test_e46_a_large_switch_table_is_read_at_256_rows() -> None:
    """E.46 limits: 300 switch rows keep 256, and the GET asks those rows alone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    extra = [Record((*CSW_SWITCH, col, 10_000 + n), "2", "2")
             for n in range(300) for col in (1, 3)]  # fmt: skip
    reading = asyncio.run(read_set(RecordSession(extra), SETS[STACKWISE_SET]))
    assert reading.outcome is ReadOutcome.PARTIAL
    assert reading.failed == ()
    assert len(_rows(reading.values, "switch_number")) == MAX_ROWS_PER_OBJECT
    assert set(_rows(reading.values, "role")) == set(_rows(reading.values, "switch_number"))


def test_e46_a_row_filter_keeps_256_rows_and_marks_the_read_partial() -> None:
    """E.46 limits, #22: 300 chassis rows keep the first 256, and the read is partial.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    records = [Record((*ENT, 5, 5000 + n), "2", "3") for n in range(300)]
    reading = asyncio.run(read_set(RecordSession(records), SETS[ENTITY_SET]))
    assert reading.outcome is ReadOutcome.PARTIAL
    assert reading.failed == ()
    assert list(_rows(reading.values, "class")) == [str(5000 + n) for n in range(256)]


def test_disc008_nothing_read_is_a_failed_read() -> None:
    """DISC-008, E.46 #23: a set with no anchor whose every walk stops with no row fails.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ports = ObjectSet("ports", (SETS[STACKWISE_SET].object_named("port_state"),))
    reading = asyncio.run(read_set(_StopsEarly([]), ports))
    assert reading.outcome is ReadOutcome.FAILED
    assert reading.failed == ("port_state",)


def test_e46_render_by_syntax() -> None:
    """E.46 #4: hex is lower-case colon-separated; numbers are decimal text.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    mac = VarBind((1, 3, 6, 1), ValueKind.OCTET_STRING, bytes.fromhex("00AB12"))
    assert render(mac, Syntax.HEX) == ("00:ab:12", False)
    assert render(VarBind((1, 3, 6, 1), ValueKind.GAUGE32, 7), Syntax.GAUGE) == ("7", False)
    assert render(mac, Syntax.INTEGER) == (None, False)


def test_e76_an_oid_is_kept_in_dotted_decimal() -> None:
    """E.76, E.46 #4, #24: the maker's code of each kept row; another type fails its object.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    reading = asyncio.run(read_set(RecordSession(hardware_records("stack3")), SETS[ENTITY_SET]))
    codes = _rows(reading.values, "vendor_type")
    assert codes == {"1": "1.3.6.1.4.1.9.12.3.1.11.22"} | dict.fromkeys(
        ("1000", "2000", "3000"), STACK_CODE
    )
    code = VarBind((1, 3, 6, 1), ValueKind.OBJECT_ID, parse_oid(STACK_CODE))
    assert render(code, Syntax.OID) == (STACK_CODE, False)
    assert render(code, Syntax.TEXT) == (None, False)
    text = VarBind((1, 3, 6, 1), ValueKind.OCTET_STRING, STACK_CODE.encode())
    assert render(text, Syntax.OID) == (None, False)


@pytest.mark.parametrize(("name", "long"), [("vendor_type", True), ("descr", True),
                                            ("contained_in", False)])  # fmt: skip
def test_e76_a_get_of_oids_asks_for_room(
    monkeypatch: pytest.MonkeyPatch, name: str, *, long: bool
) -> None:
    """E.74, E.76: an OID may be longer than a number, so its GET holds fewer rows.

    Args:
        monkeypatch: Records what each GET says of its values.
        name: The object read beside the class.
        long: Whether its GET must ask for the room of a text.

    Returns:
        None

    Raises:
        None
    """
    said: list[bool] = []
    real = RecordSession.get

    async def noted(self: RecordSession, oids: Sequence[Oid], *, text: bool = False) -> GetResult:
        """Note the size hint, then answer.

        Args:
            self: The session.
            oids: The OIDs.
            text: The hint.

        Returns:
            GetResult: The answers.

        Raises:
            None
        """
        said.append(text)
        return await real(self, oids, text=text)

    monkeypatch.setattr(RecordSession, "get", noted)
    objects = tuple(o for o in SETS[ENTITY_SET].objects if o.name in ("class", name))
    one = ObjectSet("one", objects, rows=RowFilter("class", ("3",)))
    asyncio.run(read_set(RecordSession(hardware_records("stack3")), one))
    assert said == [long]
