"""vakr's map of the long tests is right where a mistake would hide a fault (QG-016, E.93).

``tools/longtests`` is portable, and ``longtests.toml`` says which paths belong to
which long test. A path that belongs to too many tests costs time. One that belongs to
none is the danger, so these tests look at that side: they follow the imports from the
code that the long tests are about, and fail when it reaches a module of an area with
no long test. They also hold each pattern of the map against the files, so a renamed
folder cannot leave its line behind.

An import is followed to the module that defines the name. ``vakr/query/__init__.py``
loads nearly every module of its package, so a collector loads them all, but it runs
only those it takes a name from. A module that is only loaded can only fail while it
loads, and every test of ``make check`` finds that.

Dependencies:
    ast: Reads the imports; nothing of vakr is run.
    longtests_config, longtests_due: The map, on the pytest path (pyproject.toml).

Example:
    $ uv run pytest tests/unit/test_long_tests_map.py
"""

import ast
import tomllib
from functools import cache
from pathlib import Path

import pytest
from longtests_config import load_config
from longtests_due import UNKNOWN
from longtests_model import Area, patterns

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
MAP = ROOT / "tools/longtests/longtests.toml"
CONFIG = load_config(MAP)
EVERY = frozenset(CONFIG.tests)
MODULES = {
    ".".join(p.relative_to(SRC).with_suffix("").parts).removesuffix(".__init__"): p
    for p in SRC.rglob("*.py")
}
ROOTS = {  # the code that runs in the long tests, and the tests that it belongs to
    "vakr.app.collector.entry": EVERY,  # vakr-collector.service
    "vakr.replication": EVERY,
    "vakr.inventory.source": EVERY,
    "vakr.cli.inventory_pull": EVERY,
    "vakr.health": EVERY,  # `vakr check health`, which every long test asks
    "vakr.cli.inventory_sync": frozenset({"hirdir"}),  # vakr-inventory.service: the report too
}
TAKEN_OUT = patterns(  # of a folder with a long test, and read by `make package-test` alone
    [
        "packaging/README.md",
        "packaging/container/github-update-inner.sh",
        "packaging/container/install-test.sh",
        "packaging/container/systemd-*.sh",
        "packaging/github-update-test.sh",
        "packaging/package-test.sh",
        "packaging/tests/**",
    ]
)


def belongs(path: str, areas: tuple[Area, ...] = CONFIG.areas) -> frozenset[str]:
    """Name the long tests of a path, as the tool does.

    Args:
        path: Relative to the repository root.
        areas: The map.

    Returns:
        frozenset[str]: The tests of the first area that holds it, or every test.

    Raises:
        None
    """
    tests = next((a for a in areas if a.holds(path)), UNKNOWN).tests
    return EVERY if tests is None else frozenset(tests)


@cache
def imports(module: str) -> tuple[tuple[str, str, str], ...]:
    """List what a module imports.

    It sees the statements alone, not ``importlib.import_module("vakr...")``. On 2027-01-01
    only ``cli/main.py`` and ``cli/cmd_acceptance.py`` import that way, and no root here.

    Args:
        module: Its dotted name.

    Returns:
        tuple[tuple[str, str, str], ...]: The module, the name taken from it (empty for a
        plain import) and the name it gets here.

    Raises:
        None
    """
    path = MODULES[module]
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [(a.name, "", a.asname or a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")[: len(package.split(".")) - node.level + 1]
                base = ".".join([*parts, *([base] if base else [])])
            found += [(base, a.name, a.asname or a.name) for a in node.names]
    return tuple(found)


def defining(base: str, name: str) -> str:
    """Follow an imported name through packages to the module that defines it.

    Args:
        base: The module named in the import.
        name: The name taken from it, or empty.

    Returns:
        str: A module of vakr, or empty for one outside it.

    Raises:
        None
    """
    while base in MODULES:
        if f"{base}.{name}" in MODULES:
            return f"{base}.{name}"
        again = [(b, n) for b, n, here in imports(base) if here == name and b in MODULES]
        if MODULES[base].name != "__init__.py" or not again:
            return base
        base, name = again[0]
    return ""


def reached(root: str) -> dict[str, str]:
    """Follow the imports from a module or a package.

    Args:
        root: Its dotted name.

    Returns:
        dict[str, str]: Each module that it reaches, and the module that imports it.

    Raises:
        None
    """
    todo = [(m, "") for m in MODULES if m == root or m.startswith(f"{root}.")]
    found: dict[str, str] = {}
    while todo:
        module, by = todo.pop()
        if module and module not in found:
            found[module] = by
            todo += [(defining(base, name), module) for base, name, _ in imports(module)]
    return found


def left_out(root: str, areas: tuple[Area, ...]) -> list[str]:
    """Name the modules that a root reaches and the map gives too few long tests.

    Those are a module with no long test at all, and a module of the pages that has
    fewer tests than the root. Any other module has the tests that it is about: the
    collector reaches ``vakr.ingest``, and resilience is the test of that.

    Args:
        root: The code that a long test runs.
        areas: The map.

    Returns:
        list[str]: Each path, with the module that imports it.

    Raises:
        None
    """
    found = {MODULES[m].relative_to(ROOT).as_posix(): by for m, by in reached(root).items()}
    return [
        f"{path} (from {by})"
        for path, by in sorted(found.items())
        if not (tests := belongs(path, areas))
        or (path.startswith("src/vakr/query/") and not tests >= ROOTS[root])
    ]


@pytest.mark.parametrize("root", ROOTS)
def test_qg016_no_module_that_a_long_test_runs_is_left_out(root: str) -> None:
    """A module of the pages that this code runs belongs to the tests of this code.

    Args:
        root: The code that a long test runs.

    Returns:
        None

    Raises:
        None
    """
    assert len(reached(root)) > 20, f"{root} reaches hardly anything: is its name still right?"
    missing = left_out(root, CONFIG.areas)
    assert not missing, (
        f"{root} runs these, and the map gives them too few long tests. Add each one to the "
        f"first two areas of tools/longtests/longtests.toml: {', '.join(missing)}"
    )


@pytest.mark.parametrize("root", ROOTS)
def test_qg016_the_check_sees_a_module_that_is_missing(root: str) -> None:
    """Without the first two areas of the map, the check above names what they hold.

    Args:
        root: The code that a long test runs.

    Returns:
        None

    Raises:
        None
    """
    assert any("src/vakr/query/text.py" in line for line in left_out(root, CONFIG.areas[2:]))


@pytest.mark.parametrize(
    ("path", "tests"),
    [
        ("src/vakr/domain/quality.py", EVERY),
        ("src/vakr/adapters/sqlite/metadata/sql/0099_new.sql", EVERY),
        ("a-new-folder/file", EVERY),
        ("Makefile", EVERY),
        ("src/vakr/app/collector/checks.py", {"two-positions", "resilience"}),
        ("src/vakr/replication/older_form.py", {"two-positions", "pair-update"}),
        ("src/vakr/replication/promotion.py", {"two-positions"}),
        ("tests/system/mpos/update.sh", {"two-positions", "pair-update", "hirdir"}),
        ("src/vakr/ingest/spool.py", {"resilience"}),
        ("packaging/scripts/deb/postinst", {"resilience"}),
        ("src/vakr/inventory/source/pull.py", {"hirdir"}),
        ("contract/netops/contract/crosswalk.json", {"hirdir"}),
        ("src/vakr/query/rankings.py", set()),
        ("src/vakr/api/routes_dashboards.py", set()),
        ("web/src/routes/+page.svelte", set()),
        ("docs/development/testing.md", set()),
        (".github/workflows/ci.yml", set()),
        ("tests/unit/query/test_query_history.py", set()),
        ("VERSION", set()),
        ("CHANGELOG.md", set()),
    ],
)
def test_qg016_the_map_is_the_one_that_was_agreed(path: str, tests: set[str]) -> None:
    """One path of each part of the map of Appendix E.93.

    Args:
        path: A path; it need not exist.
        tests: The long tests that it belongs to.

    Returns:
        None

    Raises:
        None
    """
    assert belongs(path) == tests


def test_qg016_each_line_of_the_map_names_a_file() -> None:
    """A folder that was renamed must not leave a line that holds nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    areas = tomllib.loads(MAP.read_text(encoding="utf-8"))["areas"]
    dead = [p for area in areas for p in area["paths"] if not any(ROOT.glob(p))]
    assert dead == []


def test_qg016_an_exception_takes_no_long_test_away() -> None:
    """The first area decides, so a path that two areas hold must not lose a test of the second.

    A few paths are taken out of a folder with a long test on purpose. ``TAKEN_OUT`` names
    them a second time: add a path there only after you looked for a long test that reads it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    tops = ("src", "tests", "packaging", "tools", "contract")
    files = [p for top in tops for p in (ROOT / top).rglob("*") if p.is_file()]
    lost = []
    for path in (p.relative_to(ROOT).as_posix() for p in files):
        holds = [EVERY if a.tests is None else {*a.tests} for a in CONFIG.areas if a.holds(path)]
        missing = set().union(*holds) - holds[0] if holds else set()
        if missing and (holds[0] or not TAKEN_OUT.match(path)):
            lost.append(f"{path}: {', '.join(sorted(missing))}")
    assert lost == []


def test_qg016_the_release_before_comes_from_the_resilience_test() -> None:
    """``previous-release.sh`` leans on two things of ``update.sh``; a long test would find it late.

    The package under test comes from ``build-candidate.sh``, which looks for the newest
    release as ``update.sh`` does. ``test_build_candidate.py`` has the rest.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    system = ROOT / "tests/system"
    script = (system / "previous-release.sh").read_text(encoding="utf-8")
    update = (system / "resilience/update.sh").read_text(encoding="utf-8")
    assert 'prepare_update "$1"' in script
    assert "prepare_update() {" in update
    assert '"$WORK/from"' in update
    assert CONFIG.build[0] == "tests/system/build-candidate.sh"
