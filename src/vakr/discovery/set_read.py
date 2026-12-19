r"""Read one object set from a device over SNMP, bounded (ADR-038, DISC-002, DISC-008, E.46).

``read_set`` walks the set's anchors first: the ``requires`` object, then the
row filter's column. The other columns of an anchor's table (the same entry
OID, the OID without its last arc) are read by GET at the anchor's rows, or the
kept rows for the filter's table. A column of a table with no anchor is walked,
inside the session's ``snmp.max_walk_rows``. The scalars and those columns go
in one GET list, which the session splits by its size limit. Each value is
stored as text by its syntax (``set_fetch.render``), and cut at
``MAX_VALUE_CHARS``.

The outcome follows E.46 #7 and #23:

- ``unsupported``, every object listed, when an anchor does not answer, or
  no object answers at all;
- ``failed``, every object listed, when nothing could be read, or when a
  read stopped early in a table of two or more of the set's objects (an
  anchor's walk, a GET at its rows, or a column's walk): the store keeps
  every value, so one table never holds values of two reads;
- ``partial`` when an object failed (the walk of a lone column or a scalar's
  GET stopped early, a value was of another type, or a row index too long to
  store), a value was cut, or an object had more than
  ``MAX_ROWS_PER_OBJECT`` rows to keep;
- ``complete`` otherwise, with the objects that gave nothing listed as
  unsupported. A complete read with no value means "no row kept".

Dependencies:
    vakr.discovery.set_fetch: The walks and GETs.
    vakr.domain.object_sets: The set and its limits.
    vakr.ports.snmp: The session.

Safety:
    GETs and walks only, inside the session's budget. Values are what the
    device says of itself; they are cut to a bound and never logged here.

Example:
    >>> _entry(SetObject("class", "1.3.6.1.2.1.47.1.1.1.1.5", table=True))
    '1.3.6.1.2.1.47.1.1.1.1'
"""

from collections import Counter
from dataclasses import dataclass

from vakr.discovery.set_fetch import ObjectRead, get_rows, read_object, walk_object
from vakr.domain.object_sets import MAX_ROWS_PER_OBJECT, SCALAR_INDEX, ObjectSet, SetObject
from vakr.domain.set_values import ReadOutcome
from vakr.ports.snmp import SnmpSession

__all__ = ["SetReading", "read_set"]


@dataclass(frozen=True, slots=True)
class SetReading:
    """What one read of a set got.

    Attributes:
        outcome: How the read went.
        unsupported: Objects the device does not answer.
        failed: Objects whose read failed.
        values: ``(object, row index, value)`` for each value read.
    """

    outcome: ReadOutcome
    unsupported: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    values: tuple[tuple[str, str, str], ...] = ()


def _entry(obj: SetObject) -> str:
    """Return the entry OID of a table object's table: its OID without the last arc.

    SMI puts each column of a table right under the table's entry, and every
    column of one entry shares its INDEX: the same entry OID is the same rows.

    Args:
        obj: A table object.

    Returns:
        str: The entry OID.

    Raises:
        None
    """
    return obj.oid.rpartition(".")[0]


def _table_rows(object_set: ObjectSet, got: dict[str, ObjectRead]) -> dict[str, list[str]]:
    """Return the rows at which the other columns of each anchor's table are read.

    The ``requires`` object's rows serve its table, a row whose value was of
    another type included, so its other columns keep their values (E.46 #24).
    The row filter keeps the rows
    whose value is listed, in the device's order, and those serve the filter's
    table; every anchor of that table keeps those rows alone. Rows past
    ``MAX_ROWS_PER_OBJECT`` are dropped, and the filter's column is marked over.

    Args:
        object_set: The set.
        got: The anchors' reads, which all answered and none stopped early.

    Returns:
        dict[str, list[str]]: Entry OID to row indexes, at most ``MAX_ROWS_PER_OBJECT``.

    Raises:
        None
    """
    tables: dict[str, list[str]] = {}
    if object_set.requires and (needed := object_set.object_named(object_set.requires)).table:
        tables[_entry(needed)] = got[needed.name].seen[:MAX_ROWS_PER_OBJECT]
    if object_set.rows:
        # The filter comes before the row limit, so that a large table keeps its wanted rows.
        column = object_set.object_named(object_set.rows.column)
        wanted = [r for r, v in got[column.name].rows.items() if v in object_set.rows.values]
        kept = wanted[:MAX_ROWS_PER_OBJECT]
        got[column.name].over |= len(wanted) > len(kept)
        tables[_entry(column)] = kept
        for name, one in got.items():
            if (anchor := object_set.object_named(name)).table and _entry(anchor) == _entry(column):
                one.rows = {r: one.rows[r] for r in kept if r in one.rows}
    return tables


def _failed(object_set: ObjectSet) -> SetReading:
    """Return a failed reading: the store keeps every value of the set (E.46 #7).

    Args:
        object_set: The set.

    Returns:
        SetReading: ``failed``, with every object listed and no value.

    Raises:
        None
    """
    return SetReading(ReadOutcome.FAILED, failed=tuple(o.name for o in object_set.objects))


def _torn(object_set: ObjectSet, got: dict[str, ObjectRead]) -> bool:
    """Tell whether a read stopped early in a table of two or more of the set's objects.

    That table would keep the stopped columns' values and take the others' new
    ones: two reads mixed in the store until the next read (E.46 #62).

    Args:
        object_set: The set.
        got: Each object's read.

    Returns:
        bool: True when such a table has a column whose read stopped early.

    Raises:
        None
    """
    columns = Counter(_entry(o) for o in object_set.objects if o.table)
    return any(one.cut and (obj := object_set.object_named(name)).table
               and columns[_entry(obj)] > 1 for name, one in got.items())  # fmt: skip


def _outcome(object_set: ObjectSet, got: dict[str, ObjectRead]) -> SetReading:
    """Sum up the objects' reads as the set's reading.

    Args:
        object_set: The set.
        got: Each object's read; an object not asked is absent.

    Returns:
        SetReading: The outcome and the values.

    Raises:
        None
    """
    names = tuple(o.name for o in object_set.objects)
    failed = tuple(n for n in names if n in got and got[n].failed and not got[n].rows)
    if failed and len(failed) == len(got):
        return SetReading(ReadOutcome.FAILED, failed=names)
    if not any(g.answered or g.failed for g in got.values()):
        return SetReading(ReadOutcome.UNSUPPORTED, unsupported=names)
    failed = tuple(n for n in names if n in got and got[n].failed)
    empty = tuple(n for n in names if n in got and not got[n].answered and not got[n].failed)
    over = any(g.over for g in got.values())
    outcome = ReadOutcome.PARTIAL if failed or over else ReadOutcome.COMPLETE
    values = tuple((n, r, v) for n in names if n in got for r, v in got[n].rows.items())
    return SetReading(outcome, empty, failed, values)


async def read_set(session: SnmpSession, object_set: ObjectSet) -> SetReading:
    """Read one set from the device behind a session.

    Args:
        session: The open session.
        object_set: The set.

    Returns:
        SetReading: What it got, and how the read went.

    Raises:
        None
    """
    got: dict[str, ObjectRead] = {}
    anchors = [object_set.requires] if object_set.requires else []
    if object_set.rows and object_set.rows.column not in anchors:
        anchors.append(object_set.rows.column)
    for name in anchors:
        got[name] = await read_object(session, object_set.object_named(name))
        if got[name].cut:
            # Part of a table: reading the rest at its rows would mix two reads in the store.
            return _failed(object_set)
        if not got[name].answered:
            return _outcome(object_set, {name: got[name]})  # unsupported, or failed
    rows = _table_rows(object_set, got)
    rest = [obj for obj in object_set.objects if obj.name not in got]
    for obj in rest:
        if obj.table and _entry(obj) not in rows:
            got[obj.name] = await walk_object(session, obj)  # another table: no rows to ask at
    # A table with no row kept has nothing to ask, and stays out of the reading.
    got |= await get_rows(session, [(obj, rows[_entry(obj)] if obj.table else [SCALAR_INDEX])
                                    for obj in rest if obj.name not in got])  # fmt: skip
    if _torn(object_set, got):
        return _failed(object_set)
    for one in got.values():
        if len(one.rows) > MAX_ROWS_PER_OBJECT:
            one.rows, one.over = dict(list(one.rows.items())[:MAX_ROWS_PER_OBJECT]), True
    return _outcome(object_set, got)
