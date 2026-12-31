r"""The SNMP steps of one object set's read: walk a column, GET some rows (ADR-038, E.46).

``set_read`` decides what to ask; this module asks it and turns each answer
into stored text. A table object is walked inside the session's
``snmp.max_walk_rows``, and a walk stopped early is marked ``cut``. A GET of
many objects at many rows goes to the session as one list, which it splits by
``snmp.max_varbinds``. A value of another type than the set's syntax, or a row
index longer than the store keeps, fails its object (E.46 #22, #24).

Dependencies:
    vakr.domain.object_sets, set_values: The objects, the syntax and the limits.
    vakr.ports.snmp: The session and its values.

Safety:
    GETs and walks only, inside the session's budget. Values are what the
    device says of itself; they are cut to a bound and never logged here.

Example:
    >>> render(VarBind((1, 3, 6, 1), ValueKind.OCTET_STRING, b"\x00\x1a"), Syntax.HEX)
    ('00:1a', False)
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from vakr.domain.object_sets import MAX_VALUE_CHARS, SCALAR_INDEX, SetObject, Syntax
from vakr.domain.set_values import MAX_ROW_INDEX_CHARS
from vakr.ports.snmp import Oid, SnmpSession, ValueKind, VarBind, format_oid, parse_oid

__all__ = ["ObjectRead", "ValueKind", "get_rows", "read_object", "render", "walk_object"]

_LONG = frozenset({Syntax.TEXT, Syntax.HEX, Syntax.OID})
"""The syntaxes whose values need more room in an answer than a number does (E.74, E.76)."""


@dataclass(slots=True)
class ObjectRead:
    """One object's read.

    Attributes:
        rows: Row index to stored text.
        answered: Whether the device gave any value for it.
        failed: Whether its read stopped early, or gave a value it can't keep.
        over: Whether a value was cut or a limit stopped the read.
        cut: Whether its read stopped early: a walk at a timeout or the row
            limit, or a GET that got no answer.
        seen: The row indexes the device answered, in its order, a value of
            another type included: its table's other columns are read there.
    """

    rows: dict[str, str] = field(default_factory=dict)
    answered: bool = False
    failed: bool = False
    over: bool = False
    cut: bool = False
    seen: list[str] = field(default_factory=list)


def render(vb: VarBind, syntax: Syntax) -> tuple[str | None, bool]:
    """Render a value as stored text by the object's syntax.

    Args:
        vb: The varbind.
        syntax: The object's syntax.

    Returns:
        tuple[str | None, bool]: The text, or ``None`` when the value does
        not fit the syntax; and whether it was cut at ``MAX_VALUE_CHARS``.

    Raises:
        None
    """
    if syntax is Syntax.TEXT:
        text = vb.text()
    elif syntax is Syntax.HEX:
        raw = vb.octets()
        text = None if raw is None else ":".join(f"{b:02x}" for b in raw)
    elif syntax is Syntax.OID:
        oid = vb.object_id()
        text = None if oid is None else format_oid(oid)
    else:
        number = vb.integer()
        text = None if number is None else str(number)
    if text is None or len(text) <= MAX_VALUE_CHARS:
        return text, False
    return text[:MAX_VALUE_CHARS], True


def _take(got: ObjectRead, root: Oid, varbinds: Sequence[VarBind], obj: SetObject) -> None:
    """Add the answered values of one object to its read.

    Args:
        got: The object's read so far.
        root: The object's OID.
        varbinds: What the device sent.
        obj: The object.

    Returns:
        None

    Raises:
        None
    """
    for vb in varbinds:
        if not vb.present:
            continue
        got.answered = True
        text, cut = render(vb, obj.syntax)
        row = format_oid(vb.oid[len(root) :])
        if len(row) <= MAX_ROW_INDEX_CHARS:
            got.seen.append(row)
        if text is None or len(row) > MAX_ROW_INDEX_CHARS:
            # Another type than the set says is never guessed at, and the store refuses a
            # row index that long: the object fails, not the device's whole discovery.
            got.failed = True
            continue
        got.over |= cut
        got.rows[row] = text


async def walk_object(session: SnmpSession, obj: SetObject) -> ObjectRead:
    """Walk one table object, inside the session's ``snmp.max_walk_rows``.

    Args:
        session: The open session.
        obj: The object.

    Returns:
        ObjectRead: Its rows; failed and cut when the walk stopped early, at a
        timeout or the row limit.

    Raises:
        None
    """
    root, got = parse_oid(obj.oid), ObjectRead()
    walk = await session.walk(root)
    _take(got, root, walk.varbinds, obj)
    got.cut = not walk.complete
    got.failed |= got.cut
    return got


async def get_rows(
    session: SnmpSession, wanted: Sequence[tuple[SetObject, Sequence[str]]]
) -> dict[str, ObjectRead]:
    """GET objects at some rows in one request list: a scalar's ``0``, or a table's kept rows.

    Args:
        session: The open session.
        wanted: Each object with its row indexes.

    Returns:
        dict[str, ObjectRead]: The rows of each object that had a row to ask, by name.

    Raises:
        None
    """
    roots = {obj.name: parse_oid(obj.oid) for obj, _ in wanted}
    asked = {(*roots[obj.name], *parse_oid(f"1.{r}")[1:]): obj
             for obj, rows in wanted for r in rows}  # fmt: skip
    got = {obj.name: ObjectRead() for obj in asked.values()}
    if not asked:
        return got
    result = await session.get(list(asked), text=any(o.syntax in _LONG for o in asked.values()))
    answers = result.by_oid()
    for oid, obj in asked.items():
        if oid in answers:
            _take(got[obj.name], roots[obj.name], [answers[oid]], obj)
    for oid in result.failed:
        one = got[asked[oid].name]
        one.failed = one.cut = True
    return got


async def read_object(session: SnmpSession, obj: SetObject) -> ObjectRead:
    """Read one object whole: a scalar, or a whole column.

    Args:
        session: The open session.
        obj: The object.

    Returns:
        ObjectRead: Its rows, not yet cut at ``MAX_ROWS_PER_OBJECT``.

    Raises:
        None
    """
    if obj.table:
        return await walk_object(session, obj)
    return (await get_rows(session, [(obj, [SCALAR_INDEX])]))[obj.name]
