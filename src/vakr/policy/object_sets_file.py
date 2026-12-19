"""Read object-set files into checked sets, naming every problem (ADR-038, E.46 #15).

A set file is TOML with one ``[[object_sets]]`` table for each set. The
loader checks every key, the match facts against ``DEVICE_FIELDS``, each
pattern as the policies check theirs (POLICY-005), and the limits of E.46. A
file that breaks one is refused with a message that names the set and the
limit. The packaged sets ship inside the Python package
(``vakr/defaults/objects/``), as the other defaults do;
``vakr config defaults --output`` copies them to
``/opt/vakr/share/defaults/objects/`` for operators to read.

Dependencies:
    importlib.resources, tomllib: The packaged files and their parser.
    vakr.domain.object_sets: The set records and their limits.
    vakr.policy: Readers, patterns and the fact fields.

Safety:
    Files are parsed as data; nothing in them runs. A set only reads.

Example:
    >>> sorted(r.object_set.name for r in packaged_sets())
    ['cisco-stackwise', 'entity-physical']
"""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import Any

from vakr.domain.errors import ValidationError
from vakr.domain.object_sets import (
    ENTITY_SET,
    MAX_MATCH_TABLES,
    MAX_OBJECTS_PER_SET,
    ObjectSet,
    RowFilter,
    SetClass,
    SetObject,
    Syntax,
)  # fmt: skip
from vakr.policy.errors import PolicyError, PolicyIssue, raise_if_any
from vakr.policy.facts import DEVICE_FIELDS, MatchField
from vakr.policy.reader import TableReader
from vakr.policy.rules import Condition
from vakr.policy.rules_parse import condition_patterns

OBJECTS_DIR = "objects"
"""The packaged sets' directory, inside ``vakr.defaults`` and ``/opt/vakr/share/defaults``."""

_SET_KEYS = ("name", "class", "match", "requires", "rows", "objects")
_OBJECT_KEYS = ("name", "oid", "table", "syntax", "unit")
_MATCH_FIELDS = tuple(f.value for f in MatchField if f in DEVICE_FIELDS)


@dataclass(frozen=True, slots=True)
class SetRule:
    """An object set with its match compiled.

    Attributes:
        object_set: The set.
        tables: Each match table's conditions, all of which must hold; the set
            matches when any one table does. Empty: every device takes it.
    """

    object_set: ObjectSet
    tables: tuple[tuple[Condition, ...], ...] = ()


def _match(value: object, path: str, issues: list[PolicyIssue]) -> list[tuple[Condition, ...]]:
    """Compile a set's ``match``: one table, or a list of tables.

    Args:
        value: The match as loaded.
        path: Dotted location.
        issues: List that problems are appended to.

    Returns:
        list[tuple[Condition, ...]]: Each table's conditions, in field order.

    Raises:
        None
    """
    tables = value if isinstance(value, list) else [value]
    if not 1 <= len(tables) <= MAX_MATCH_TABLES:
        issues.append(PolicyIssue(path, f"holds 1 to {MAX_MATCH_TABLES} tables (E.46)"))
        return []
    compiled = []
    for index, table in enumerate(tables):
        at = f"{path}[{index}]" if isinstance(value, list) else path
        reader = TableReader(table, at, issues, _MATCH_FIELDS)
        if not reader.data:
            reader.problem("", "name at least one fact")
        compiled.append(tuple(
            Condition(f, condition_patterns(f, reader.data[f.value], reader.at(f.value), issues))
            for f in MatchField if f.value in reader.data
        ))  # fmt: skip
    return compiled


def _object(table: object, path: str, issues: list[PolicyIssue]) -> SetObject | None:
    """Read one object of a set.

    Args:
        table: The object as loaded.
        path: Dotted location.
        issues: List that problems are appended to.

    Returns:
        SetObject | None: The object, or ``None`` when it has problems.

    Raises:
        None
    """
    before = len(issues)
    reader = TableReader(table, path, issues, _OBJECT_KEYS)
    name, oid = reader.text("name", required=True), reader.text("oid", required=True)
    syntax = reader.choice("syntax", [s.value for s in Syntax]) or Syntax.TEXT.value
    table_flag, unit = reader.boolean("table") or False, reader.text("unit")
    if len(issues) > before or name is None or oid is None:
        return None
    try:
        return SetObject(name, oid, table_flag, Syntax(syntax), unit)
    except ValidationError as exc:
        reader.problem(exc.field or "", str(exc))
        return None


def _rows(value: object, path: str, issues: list[PolicyIssue]) -> RowFilter | None:
    """Read a set's row filter.

    Args:
        value: The ``rows`` table as loaded, or ``None``.
        path: Dotted location.
        issues: List that problems are appended to.

    Returns:
        RowFilter | None: The filter, or ``None`` when absent or invalid.

    Raises:
        None
    """
    if value is None:
        return None
    reader = TableReader(value, path, issues, ("column", "values"))
    column, values = reader.text("column", required=True), reader.strings("values")
    if column is None:
        return None
    try:
        return RowFilter(column, values)
    except ValidationError as exc:
        reader.problem(exc.field or "", str(exc))
        return None


def _set(table: object, index: int, issues: list[PolicyIssue]) -> SetRule | None:
    """Read one ``[[object_sets]]`` table.

    Args:
        table: The set as loaded.
        index: Its position in the file.
        issues: List that problems are appended to.

    Returns:
        SetRule | None: The set, or ``None`` when it has problems.

    Raises:
        None
    """
    before = len(issues)
    name = table.get("name") if isinstance(table, Mapping) else None
    path = f"object_sets[{name if isinstance(name, str) else index}]"
    reader = TableReader(table, path, issues, _SET_KEYS)
    reader.text("name", required=True)
    set_class = reader.choice("class", [c.value for c in SetClass]) or SetClass.INVENTORY.value
    raw = reader.data.get("objects")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_OBJECTS_PER_SET:
        reader.problem("objects", f"holds 1 to {MAX_OBJECTS_PER_SET} objects (E.46)")
        raw = []
    objects = [_object(t, reader.at(f"objects[{i}]"), issues) for i, t in enumerate(raw)]
    match = (
        _match(reader.data["match"], reader.at("match"), issues) if "match" in reader.data else []
    )
    rows = _rows(reader.data.get("rows"), reader.at("rows"), issues)
    requires = reader.text("requires")
    if len(issues) > before:
        return None
    texts = tuple({c.field.value: tuple(p.text for p in c.patterns) for c in t} for t in match)
    try:
        found = ObjectSet(str(name), tuple(o for o in objects if o), SetClass(set_class), texts,
                          requires, rows)  # fmt: skip
    except ValidationError as exc:
        reader.problem(exc.field or "", str(exc))
        return None
    return SetRule(found, tuple(match))


def parse_object_sets(data: Mapping[str, Any]) -> tuple[SetRule, ...]:
    """Check one set file's tables.

    Args:
        data: The file as loaded from TOML.

    Returns:
        tuple[SetRule, ...]: Its sets, in file order.

    Raises:
        PolicyError: Listing every problem, each with its dotted path.
    """
    issues: list[PolicyIssue] = []
    top = TableReader(data, "", issues, ("object_sets",))
    tables = top.data.get("object_sets", [])
    if not isinstance(tables, list):
        top.problem("object_sets", "expected a list of set tables")
        tables = []
    rules = [rule for i, t in enumerate(tables) if (rule := _set(t, i, issues))]
    raise_if_any(issues)
    return tuple(rules)


def load_sets(texts: Mapping[str, str]) -> tuple[SetRule, ...]:
    """Check set files, each by its name, and join their sets.

    ``entity-physical`` comes first, because a set that matches on
    ``observed_form`` needs its read; the rest keep the files' order.

    Args:
        texts: File name to its TOML text.

    Returns:
        tuple[SetRule, ...]: Every set.

    Raises:
        PolicyError: If a file is not TOML, a set breaks a rule, or two sets
            share a name; each problem starts with its file's name.
    """
    issues: list[PolicyIssue] = []
    rules: list[SetRule] = []
    for name, text in texts.items():
        try:
            found = parse_object_sets(tomllib.loads(text))
        except tomllib.TOMLDecodeError as exc:
            issues.append(PolicyIssue(name, f"not valid TOML: {exc}"))
            continue
        except PolicyError as exc:
            issues.extend(PolicyIssue(f"{name}: {i.path}", i.reason) for i in exc.issues)
            continue
        taken = {r.object_set.name for r in rules}
        issues.extend(PolicyIssue(name, f"the set {r.object_set.name} is defined twice")
                      for r in found if r.object_set.name in taken)  # fmt: skip
        rules.extend(found)
    raise_if_any(issues)
    return tuple(sorted(rules, key=lambda r: r.object_set.name != ENTITY_SET))


def packaged_set_files() -> dict[str, str]:
    """Return the packaged set files' text by file name.

    Args:
        None

    Returns:
        dict[str, str]: ``entity-physical.toml`` and the others, sorted by name.

    Raises:
        OSError: If the package's data cannot be read.
    """
    root = files("vakr.defaults").joinpath(OBJECTS_DIR)
    found = sorted((p for p in root.iterdir() if p.name.endswith(".toml")), key=lambda p: p.name)
    return {p.name: p.read_text(encoding="utf-8") for p in found}


@cache
def packaged_sets() -> tuple[SetRule, ...]:
    """Return the packaged sets, checked once per process.

    Args:
        None

    Returns:
        tuple[SetRule, ...]: The sets, ``entity-physical`` first.

    Raises:
        PolicyError: If a packaged file is invalid: a build fault.
    """
    return load_sets(packaged_set_files())
