r"""Migration operations that look at every element of an array of tables at once.

The other operations change one element at a time. These two compare the
elements, without regard to the case of A to Z and to outer spaces:

- ``tables_from`` makes one new table of each different text that the elements
  hold under a key, so that a text becomes a record which they name;
- ``clear_repeats`` removes a key from all elements that share its value, so
  that it can become unique; with ``beside`` also where the value is what
  another element has under that key, so that one text never means two.

Dependencies:
    tomlkit: Round-trip TOML editing (through ``tree``).

Safety:
    Operations only mutate the in-memory document. A document that already has
    tables of the new kind is left alone: it is in the new form.

Example:
    >>> doc = {"sites": [{"region": "EMEA"}, {"region": "emea "}, {}]}
    >>> tables_from(doc, {"from": "sites[].region", "to": "regions"})
    >>> doc["regions"]
    [{'name': 'EMEA'}]
"""

from collections import Counter
from collections.abc import Mapping
from string import ascii_lowercase, ascii_uppercase
from typing import Any

import tomlkit
from tomlkit.container import Container

from .migrations import Migration, MigrationError
from .tree import Node, find_node, plain

_NOCASE = str.maketrans(ascii_uppercase, ascii_lowercase)

type NewTables = tuple[str, str]
"""Text of new tables, and the name of the array that they were made from."""


def _elements(root: Node, path: str) -> tuple[str, str, list[Node]]:
    """Find the elements a path such as ``sites[].region`` speaks of.

    Args:
        root: Document.
        path: The array, ``[].``, and a key.

    Returns:
        tuple[str, str, list[Node]]: The array's name, the key, and the
        elements that hold a text under it which is not blank.

    Raises:
        MigrationError: If the path does not name one key of an array's elements.
    """
    array, mark, key = path.partition("[].")
    if not mark or "." in key:
        raise MigrationError(f"{path}: expected one key of an array, such as sites[].region")
    found = find_node(root, array)
    listed = found if isinstance(found, list) else []
    return array, key, [e for e in listed if isinstance(e, Mapping)
                        and isinstance(e.get(key), str) and e[key].strip()]  # fmt: skip


def _same(text: str) -> str:
    """Return the form in which two texts compare.

    Args:
        text: A value.

    Returns:
        str: It without outer spaces, and with A to Z in lower case.

    Raises:
        None
    """
    return text.strip().translate(_NOCASE)


def tables_from(root: Node, params: Mapping[str, Any]) -> None:
    """Make one table of each different text under a key, spelled as it is first.

    Args:
        root: Document.
        params: ``from``, such as ``sites[].region``, and ``to``, the new array's name.
            Each new table holds the text as its ``name``.

    Returns:
        None

    Raises:
        MigrationError: If ``from`` is not one key of an array's elements.
    """
    _, key, elements = _elements(root, params["from"])
    names: dict[str, str] = {}
    for element in elements:
        names.setdefault(_same(element[key]), str(plain(element[key])).strip())
    if not names or params["to"] in root:
        return
    rows = [{"name": name} for name in names.values()]
    root[params["to"]] = tomlkit.item(rows) if isinstance(root, Container) else rows


def clear_repeats(root: Node, params: Mapping[str, Any]) -> None:
    """Remove a key from every element whose value another element has too.

    Args:
        root: Document.
        params: ``key``, such as ``sites[].code``, and perhaps ``beside``, another key
            of the same elements, such as ``sites[].name``.

    Returns:
        None

    Raises:
        MigrationError: If ``key`` is not one key of an array's elements.
    """
    _, key, elements = _elements(root, params["key"])
    used = Counter(_same(e[key]) for e in elements)
    other, named = "", []
    if "beside" in params:
        _, other, named = _elements(root, params["beside"])
    beside = Counter(_same(e[other]) for e in named)
    for element in elements:
        text = _same(element[key])
        own = isinstance(element.get(other), str) and _same(element[other]) == text
        if used[text] > 1 or beside[text] > own:
            del element[key]


def take_new_tables(doc: Node, before: Node, path: tuple[Migration, ...]) -> list[NewTables]:
    """Take the tables that ``tables_from`` made out of a document, to place their text.

    ``tomlkit`` writes a new kind of table at the end of the file, below tables
    that name it. A person looks for it above them.

    Args:
        doc: The migrated ``tomlkit`` document.
        before: The document's data before the migrations.
        path: The migrations that ran.

    Returns:
        list[NewTables]: The text of each new kind of table.

    Raises:
        None
    """
    made = []
    for operation in (o for m in path for o in m.operations if o.op == "tables_from"):
        name = operation.params["to"]
        if name in doc and name not in before:
            rows = plain(doc[name])
            text = "".join(tomlkit.dumps({name: [row]}) + "\n" for row in rows)
            made.append((text, operation.params["from"].partition("[].")[0]))
            del doc[name]
    return made
