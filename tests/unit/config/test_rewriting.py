"""An upgrade changes only the lines it must (CFGM-002, CFGM-007, CFGM-T13).

The generated files mix tables of every kind in any order, as an inventory
grouped by site does, with comments, odd spacing, inline tables, dotted
keys, and strings that look like headers. Each generated line knows what it
becomes, so the test compares whole texts, byte for byte. It writes each kind
of header in one way only: where a file spells one in two ways, such as
``[[sites]]`` and ``[[ sites ]]``, ``tomlkit`` gives them all the first
spelling. The file means the same, and the upgrade shows the change.

Dependencies:
    hypothesis: The generated files.
    vakr.config.project: The packaged migrations.

Example:
    $ uv run pytest tests/unit/config/test_rewriting.py
"""

import tomllib
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vakr.config import project
from vakr.lifecycle.configmerge import (
    Issue,
    Layer,
    MigrationError,
    parse_migrations,
    read_document,
    rewritten,
)

BY_SITE = """\
# Inventory, grouped by site

# ---- Dallas: ticket 101 ----
[[sites]]
name = "dal1"
timezone = "America/Chicago"

# Dallas WAN edge, do not disable
[[devices]]
name = "edge1.example.net"
address = "192.0.2.1"
site = "dal1"

# Dallas uplink, contract ends 2027
[[interface_annotations]]
device = "edge1.example.net"
ifname = "Gi0/0/0"
provider = "Example ISP"

# ---- Austin: ticket 202 ----
[[sites]]
name = "aus1"
timezone = "America/Chicago"

# Austin WAN edge, shares power with the lab
[[devices]]
name = "edge2.example.net"
address = "192.0.2.2"
site = "aus1"
"""

type Line = tuple[str, str | None]
"""A line before and after the migration; ``None`` when it goes."""


def upgraded(text: str) -> str:
    """Rewrite a file for the current version, as ``vakr config upgrade`` does.

    Args:
        text: The old file.

    Returns:
        str: The new text.

    Raises:
        MigrationError: If it cannot be kept in order.
    """
    current, chain = project.catalog().config_version, project.migrations()
    found = read_document(Layer(Path("x.toml"), text.encode()), chain, current)
    assert found.issues == ()
    after = rewritten(text, chain, current)
    data = tomllib.loads(after)
    assert data.pop("config_version") == current
    assert data == found.data  # what is read before the upgrade is what it writes
    return after


def test_cfgm_t13_an_inventory_grouped_by_site_keeps_its_order() -> None:
    """CFGM-T13: each comment stays with its record when kinds of tables alternate.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    expected = BY_SITE.replace("timezone", "time_zone").replace("provider", "carrier")
    assert upgraded(BY_SITE) == f"config_version = 5\n\n{expected}"
    assert upgraded(expected) == f"config_version = 5\n\n{expected}"


def same(text: str) -> st.SearchStrategy[Line]:
    """Make a line that no migration changes.

    Args:
        text: The line, without its end.

    Returns:
        st.SearchStrategy[Line]: The line and itself.

    Raises:
        None
    """
    return st.just((text, text))


INDENT = st.sampled_from(["", "  ", "\t"])
TAIL = st.sampled_from(["", "  # why é", "\t#x", " # [[sites]]"])
NOISE = st.lists(
    st.sampled_from(["", "   ", "# provider = old", "\t# [[devices]]", "#"]).flatmap(same),
    max_size=2,
)
TEXTS = st.sampled_from([
    '"x"', "'y'", '"a \\"quote\\" [b]"', '"""one line"""', "'''[[sites]] \"\"\" '''",
    '"""one\n# two"""', '"""\n[[sites]]\ntimezone = 1\n"""', "'''\n# not a comment\n[devices]\n'''",
])  # fmt: skip
LISTS = st.sampled_from(['["a"]', '[ "a", "b", ]', '[\n  "a", # one\n  # [[x]]\n  "b",\n]', "[]"])


@st.composite
def key(draw: st.DrawFn, old: str, new: str, values: st.SearchStrategy[str]) -> list[Line]:
    """Make one key and its value, with comments above it.

    Args:
        draw: Hypothesis's draw.
        old: Its name before the migration.
        new: Its name after it.
        values: Its values.

    Returns:
        list[Line]: The lines.

    Raises:
        None
    """
    space, value, tail = draw(INDENT), draw(values), draw(TAIL)
    equals = draw(st.sampled_from([" = ", "=", "   =  "])) if old == new else " = "
    return [
        *draw(NOISE),
        (f"{space}{old}{equals}{value}{tail}", f"{space}{new}{equals}{value}{tail}"),
    ]


def table(header: str, *keys: st.SearchStrategy[list[Line]]) -> st.SearchStrategy[list[Line]]:
    """Make one table: its header, then some of its keys in any order.

    Args:
        header: The header, without spaces around the name.
        *keys: Its possible keys.

    Returns:
        st.SearchStrategy[list[Line]]: The lines.

    Raises:
        None
    """
    body = st.permutations([st.one_of(st.just([]), k) for k in keys]).flatmap(
        lambda picked: st.tuples(*picked)
    )
    return st.tuples(NOISE, TAIL, body).map(
        lambda t: [*t[0], (header + t[1], header + t[1]), *(line for k in t[2] for line in k)]
    )


CIRCUIT = (("provider", "carrier"), ("circuit_id", "carrier_circuit_id"))
REGIONS = st.sampled_from(['"US-South"', "'us-south'", '" EMEA "', '"EMEA"', '"\\u00c9vry"', '""'])
NAMES = st.sampled_from(['"dfw"', "'DFW'", '" a1 "', '"b2"', '"lab"', '"""one line"""'])
CODES = st.sampled_from(
    ['"A1"', "'a1'", '"B2"', '" b2 "', '"C3"', '"D4"', '"E5"', '"F6"', '"Dfw"', '"LAB"']
)
SITE = table(
    "[[sites]]", key("timezone", "time_zone", TEXTS), key("name", "name", NAMES),
    key("description", "description", TEXTS), key("region", "region", REGIONS),
    key("code", "code", CODES),
)  # fmt: skip
DEVICE = table("[[ devices ]]", key("tags", "tags", LISTS), key("name", "name", TEXTS))
NOTE = table(
    "[[interface_annotations]]", *(key(o, n, TEXTS) for o, n in CIRCUIT), key("tags", "tags", LISTS)
)
RULE = table(
    "[[interface_policy.rules]]",
    *(key(f"match.{o}", f"match.{n}", LISTS) for o, n in CIRCUIT),
    key("match.ifname", "match.ifname", LISTS),
    key("exclude_provider_patterns", "exclude_carrier_patterns", LISTS),
    key("name", "name", TEXTS),
)
RULE_WITH_TABLES = st.tuples(
    table("[[interface_policy.rules]]", key("name", "name", TEXTS)),
    table("[interface_policy.rules.match]", *(key(o, n, LISTS) for o, n in CIRCUIT)),
    table("[interface_policy.rules.settings]", key("x", "x", LISTS)),
).map(lambda parts: [line for part in parts for line in part])
INLINE = key(
    "places", "places", st.just('[ { name = "a", timezone = "b" },\n  { name = "c" } ]')
)  # fmt: skip


def read(line: str) -> str:
    """Read the value of a generated one-line key, trimmed and without regard to case.

    Args:
        line: The line.

    Returns:
        str: The value.

    Raises:
        tomllib.TOMLDecodeError: If the line is not one key.
    """
    ((_, value),) = tomllib.loads(line).items()
    return value.strip()


def regions_and_codes(lines: list[Line]) -> list[Line]:
    """Work out what the region texts and the repeated codes of the sites become.

    Args:
        lines: The lines of the file, with the renames done.

    Returns:
        list[Line]: The same lines without the codes that repeat, and with the
        new regions above the first site and the comments that belong to it.

    Raises:
        None
    """
    of = {at: line.lstrip().partition("=")[0].strip() for at, (line, _) in enumerate(lines)
          if not line.lstrip().startswith("#")}  # fmt: skip
    site, said = -1, []  # each name and code, with the site that it belongs to
    for at, (line, _) in enumerate(lines):
        if line.startswith("["):
            site = at if line.startswith("[[sites]]") else -1
        elif site >= 0 and of.get(at) in {"name", "code"}:
            said.append((at, of[at], site, read(line).lower()))
    gone = {at for at, key, site, code in said if key == "code" and any(
            code == text and site != other for _, _, other, text in said)}  # fmt: skip
    names: dict[str, str] = {}
    for at, name in of.items():
        if name == "region" and (text := read(lines[at][0])):
            names.setdefault(text.lower(), text)
    made = [(line, None if at in gone else new) for at, (line, new) in enumerate(lines)]
    if not names:
        return made
    place = next(at for at, (line, _) in enumerate(lines) if line.startswith("[[sites]]"))
    while place and lines[place - 1][0].lstrip().startswith("#"):
        place -= 1
    new = [line for name in names.values() for line in ("[[regions]]", f'name = "{name}"', "")]
    if place and lines[place - 1][0].strip():
        new.insert(0, "")
    return [*made[:place], ("", "\n".join(new)), *made[place:]]


@settings(max_examples=400, deadline=None)
@given(
    st.lists(st.one_of(SITE, DEVICE, NOTE, RULE, RULE_WITH_TABLES), max_size=8),
    st.one_of(st.just([]), INLINE),
    st.sampled_from([None, 1, 2]),
    st.sampled_from(["\n", "\r\n"]),
    st.booleans(),
)
def test_cfgm_t13_only_the_lines_of_a_rename_change(
    tables: list[list[Line]], root: list[Line], version: int | None, end: str, final: bool
) -> None:
    """CFGM-T13: every other byte stays, for any order of tables, with headers spelled one way.

    Args:
        tables: The generated tables.
        root: Keys above them.
        version: The version the file states.
        end: Its line end.
        final: Whether its last line has one.

    Returns:
        None

    Raises:
        None
    """
    stated = "config_version = {}  # kept by hand"
    top = [(stated.format(version), stated.format(5))] if version else []
    lines = [*top, *root, *(line for block in tables for line in block)]
    before = "\n".join(old for old, _ in lines) + ("\n" if final and lines else "")
    kept = [new for _, new in regions_and_codes(lines) if new is not None]
    after = "\n".join(kept) + ("\n" if final and lines else "")
    if version is None:
        after = f"config_version = 5\n\n{after}"
        if end == "\r\n" and "\n" not in before:
            return  # no line end to tell the file's style by
    assert upgraded(before.replace("\n", end)) == after.replace("\n", end)


def test_cfg015_the_file_declares_its_regions_and_loses_repeated_codes() -> None:
    """CFG-015, E.41 #10 and #11: the file becomes what the metadata migration made of storage.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    text = BY_SITE.replace(
        'name = "dal1"', 'name = "dal1"\ncode = "X1"  # ours\nregion = "US-South"'
    )
    text = text.replace('name = "aus1"', 'name = "aus1"\ncode = "x1"\nregion = "us-south "')
    expected = text.replace("timezone", "time_zone").replace("provider", "carrier")
    expected = expected.replace('code = "X1"  # ours\n', "").replace('code = "x1"\n', "")
    expected = expected.replace(
        "# ---- Dallas", '[[regions]]\nname = "US-South"\n\n# ---- Dallas', 1
    )
    assert upgraded(text) == f"config_version = 5\n\n{expected}"
    declared = f'[[regions]]\nname = "US-South"\nparent = "Americas"\n\n{expected}'
    for new in (
        declared,
        declared.replace('region = "US-South"', 'region = "Americas > US-South"'),
    ):
        assert upgraded(new) == f"config_version = 5\n\n{new}"  # its own regions are never added to


def test_cfgm_t13_a_string_that_ends_like_a_comment_is_not_cut() -> None:
    """CFGM-T13: the line above the first site may begin with ``#`` and still end a string.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = '[[devices]]\nname = "r1"\ncomment = """rack 4\n# shared"""\n'
    site = '# Dallas\n[[sites]]\nname = "dal1"\nregion = "US"\n'
    regions = '\n[[regions]]\nname = "US"\n\n'
    for above, below in ((device, site.removeprefix("# Dallas\n")), (device, site)):
        assert upgraded(above + below) == f"config_version = 5\n\n{above}{regions}{below}"


def test_cfgm_t13_new_lines_take_the_line_end_and_the_place_of_the_old_one() -> None:
    """CFGM-T13: a key that becomes two adds one line, in a mixed file with CRLF ends.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    chain = parse_migrations(
        '[[migrations]]\nfrom = 1\nto = 2\ndescription = "d"\n'
        'operations = [{ op = "split", from = "a[].r", into = ["a[].down", "a[].up"] }]\n', 2,
    )  # fmt: skip
    before = "# one\n[[a]]\nr = 5  # paid\n\n# two\n[[b]]\nx = 1\n\n# three\n[[a]]\nr = 7"
    after = before.replace("r = 5  # paid", "down = 5  # paid\nup = 5")
    after = after.replace("r = 7", "down = 7\nup = 7")
    for end in ("\n", "\r\n"):
        found = rewritten(before.replace("\n", end), chain, 2)
        assert found == f"config_version = 2\n\n{after}".replace("\n", end)


def test_cfgm_t13_a_file_that_cannot_keep_its_order_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CFGM-T13: the rewritten text must hold what was read, or nothing is written.

    Args:
        monkeypatch: Makes the migrated text lose a table.

    Returns:
        None

    Raises:
        None
    """
    from vakr.lifecycle.configmerge import rewriting

    monkeypatch.setattr(rewriting, "in_order", lambda _after, _before: "[[sites]]\n")
    with pytest.raises(MigrationError, match="cannot be rewritten in its own order"):
        rewritten(BY_SITE, project.migrations(), 3)


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"x = " + b"[" * 600 + b"]" * 600 + b"\n", "nested too deeply"),
        (b"\xff", "not valid UTF-8"),
    ],
)
def test_a_file_that_the_parser_gives_up_on_is_a_problem_not_a_crash(
    raw: bytes, message: str
) -> None:
    """CONF-009: hundreds of nested brackets are refused like any other bad file.

    Args:
        raw: File content.
        message: The refusal.

    Returns:
        None

    Raises:
        None
    """
    (issue,) = read_document(Layer(Path("x.toml"), raw), project.migrations(), 3).issues
    assert isinstance(issue, Issue)
    assert message in issue.message


def test_a_line_end_inside_a_string_reads_the_same_before_and_after() -> None:
    """CFGM-T06: CRLF inside a multi-line string is one line end in both readings.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    text = '[[sites]]\r\nname = "a"\r\ndescription = """one\r\ntwo"""\r\ntimezone = "UTC"\r\n'
    found = read_document(Layer(Path("x.toml"), text.encode()), project.migrations(), 3)
    assert found.data["sites"][0]["description"] == "one\ntwo"
    assert '"""one\r\ntwo"""' in upgraded(text)
