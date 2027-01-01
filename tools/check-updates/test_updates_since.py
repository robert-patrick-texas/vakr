# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of ``--since``: what came out after the release commit stops no release (TOOLS-T12).

Each source is fed a trimmed recording of its real answer of 2027-01-01
(``testdata/since-*.json``), so the tests prove that the tool reads the time
field that exists today. The rules that keep a missed update from passing
have a test each: a release between the pin and the latest, an unknown time,
the day of the commit, and a source that fails.

Dependencies:
    pytest: Fixtures and parametrisation.
    updates_since, updates_upstream, updates_checks, updates_exceptions,
    updates_lock: Code under test.

Safety:
    Offline: every request and command is answered by ``FakeFetcher``.
    Writes only beneath ``tmp_path``.

Example:
    $ uv run pytest tools/check-updates/test_updates_since.py
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import check_updates
import pytest
from updates_checks import Context, attempt, make_row
from updates_exceptions import Hold, apply_exceptions
from updates_fetch import CommandResult, FetchError
from updates_lock import check_lockfile
from updates_node import node_latest
from updates_since import Timing, newest_out, parse_moment, was_out
from updates_sources import Latest
from updates_upstream import (
    GO_RELEASES_URL,
    NODE_RELEASES_URL,
    PYTHON_RELEASES_URL,
    Upstream,
)
from updates_versions import HELD, LATER, UPDATE, Version, parse_version

Loader = Callable[[str], Any]
NPM = "https://registry.npmjs.org/@sveltejs%2Fkit"
GITHUB = "https://api.github.com/repos"
SETUP_UV = f"{GITHUB}/astral-sh/setup-uv/releases?per_page=10"
GO_COMMIT = f"{GITHUB}/golang/go/commits/go1.27"
LOCK = ("uv", "lock", "--upgrade", "--dry-run", "--exclude-newer")
COMMIT = "2026-12-22T12:00:00Z"


def _upstream(fake_fetcher: Any, recorded: Loader, since: str) -> Upstream:
    """Answer every source from the recordings, looking back to ``since``.

    Args:
        fake_fetcher: Offline fetcher class.
        recorded: Fixture loader.
        since: The moment.

    Returns:
        Upstream: Its ``fetcher`` has the requests made.

    Raises:
        None
    """
    answers = {
        PYTHON_RELEASES_URL: recorded("since-python.json"),
        NODE_RELEASES_URL: recorded("since-node.json"),
        GO_RELEASES_URL: recorded("since-go.json"),
        f"{GO_RELEASES_URL}&include=all": recorded("since-go.json"),
        f"{GO_COMMIT}.5": recorded("since-go-commit-5.json"),
        f"{GO_COMMIT}.4": recorded("since-go-commit-4.json"),
        "https://pypi.org/pypi/ruff/json": recorded("since-pypi-ruff.json"),
        f"{NPM}/latest": recorded("since-npm-latest.json"),
        NPM: recorded("since-npm.json"),
        SETUP_UV: recorded("since-github-setup-uv.json"),
    }
    return Upstream(fake_fetcher(answers), since=parse_moment(since))


@pytest.mark.parametrize(
    ("published", "out"),
    [
        ("2026-12-22T12:00:00Z", True),  # the same second
        ("2026-12-22T12:00:00.000001Z", False),
        ("2026-12-22T06:59:59-05:00", True),  # one second before, with an offset
        ("2026-12-22T07:00:01-05:00", False),
        ("2026-12-21", True),
        ("2026-12-22", True),  # only a day: the day of the commit counts as before it
        ("2026-12-23", False),
        ("", True),  # no known time
        ("soon", True),
        ("2026-12-23T00:00:00", True),  # no offset, so nobody knows which moment
    ],
)
def test_was_out_gives_the_doubt_to_the_stop(published: str, out: bool) -> None:
    """Only a release that is known to be later is later (TOOLS-T12).

    Args:
        published: What a source says.
        out: Whether it counts as out.

    Returns:
        None

    Raises:
        AssertionError: If a doubtful time passes.
    """
    assert was_out(published, parse_moment(COMMIT)) is out


@pytest.mark.parametrize(
    ("source", "since", "out", "published"),
    [
        ("python", "2026-12-08T15:34:23Z", "3.15.2", "2026-12-08T15:34:24Z"),
        ("python", "2026-12-08T15:34:24Z", "3.15.3", "2026-12-08T15:34:24Z"),
        ("node", "2026-12-16T23:59:59Z", "v26.15.0", "2026-12-17"),
        ("node", "2026-12-17T00:00:00Z", "v26.15.1", "2026-12-17"),
        ("go", "2026-12-08T16:43:43Z", "1.27.4", "2026-12-08T16:43:44Z"),
        ("go", "2026-12-08T16:43:44Z", "1.27.5", "2026-12-08T16:43:44Z"),
        ("pypi:ruff", "2026-12-17T17:06:41Z", "0.17.7", "2026-12-17T17:06:41.509378Z"),
        # The first file decides, not the last one.
        ("pypi:ruff", "2026-12-17T17:06:42Z", "0.17.8", "2026-12-17T17:06:41.509378Z"),
        ("npm:@sveltejs/kit", "2026-12-31T09:23:32Z", "3.7.0", "2026-12-31T09:23:32.877Z"),
        ("npm-line", "2026-12-31T09:23:33Z", "3.7.1", "2026-12-31T09:23:32.877Z"),
        # Made on 2 December, published on 3 December: the second one counts.
        ("github:astral-sh/setup-uv", "2026-12-02T12:00:00Z", "v10.4.1", "2026-12-03T10:31:26Z"),
    ],
)
def test_each_source_says_what_was_out(
    fake_fetcher: Any, recorded: Loader, source: str, since: str, out: str, published: str
) -> None:
    """Each recorded answer gives the release that was out and the latest one's time (TOOLS-T12).

    Args:
        fake_fetcher: Offline fetcher class.
        recorded: Fixture loader.
        source: Which lookup.
        since: The moment.
        out: The newest release that was out.
        published: When the latest release came out.

    Returns:
        None

    Raises:
        AssertionError: If a time is misread.
    """
    upstream = _upstream(fake_fetcher, recorded, since)
    lookups: dict[str, Callable[[], Latest]] = {
        "python": upstream.python,
        "node": lambda: upstream.node(node_latest, "node:lts"),
        "go": upstream.go,
        "npm-line": lambda: upstream.npm_line("@sveltejs/kit", 3),
    }
    kind, _, name = source.partition(":")
    latest = lookups[kind]() if kind in lookups else upstream.lookup(kind, name)
    assert latest.timing is not None
    timing = latest.timing()
    assert (timing.out, timing.published) == (out, published)


def test_a_release_between_the_pin_and_the_latest_still_stops(
    fake_fetcher: Any, recorded: Loader
) -> None:
    """3.7.0 was out at the commit, so a pin on 3.6.0 was missed although 3.7.1 is later.

    Args:
        fake_fetcher: Offline fetcher class.
        recorded: Fixture loader.

    Returns:
        None

    Raises:
        AssertionError: If the newest release alone decides (TOOLS-005).
    """
    upstream = _upstream(fake_fetcher, recorded, "2026-12-23T00:00:00Z")
    latest = attempt(lambda: upstream.lookup("npm", "@sveltejs/kit"))
    missed = make_row("kit", "npm", ("3.6.0", ""), latest, note="bundled npm package")
    assert (missed.status, missed.out_at_since) == (UPDATE, "3.7.0")
    assert missed.detail == "bundled npm package; 3.7.0 was out before --since"
    later = make_row("kit", "npm", ("3.7.0", ""), latest)
    assert (later.status, later.out_at_since) == (LATER, "3.7.0")
    assert later.detail == "3.7.1 came out at 2026-12-31T09:23:32.877Z, later than --since"


def test_a_pin_is_compared_at_its_own_precision(fake_fetcher: Any, recorded: Loader) -> None:
    """A tag pin ``v9`` was behind v10.4.1 then; ``v10`` is current and asks nothing (TOOLS-T12).

    Args:
        fake_fetcher: Offline fetcher class.
        recorded: Fixture loader.

    Returns:
        None

    Raises:
        AssertionError: If a pin is misjudged.
    """
    upstream = _upstream(fake_fetcher, recorded, "2026-12-02T12:00:00Z")
    latest = attempt(lambda: upstream.lookup("github", "astral-sh/setup-uv"))
    assert make_row("a", "action", ("v9", ""), latest).status == UPDATE
    assert make_row("a", "action", ("v10.4.1", ""), latest).status == LATER
    assert make_row("a", "action", ("v10", ""), latest).out_at_since == ""
    # A floor says which major line is supported: 26.20.0 was out, and the floor was not behind.
    major = Latest(
        Version("27.1.0", (27, 1, 0)), "", timing=lambda: Timing("26.20.0", "2026-12-30")
    )
    floor = make_row("engines", "node", ("26.13.0", ""), (major, ""), precision=1)
    assert floor.status == LATER


def test_the_whole_npm_document_is_read_for_a_pending_update_only(
    fake_fetcher: Any, recorded: Loader
) -> None:
    """A current package costs one small request; a pending one costs one more, once.

    Args:
        fake_fetcher: Offline fetcher class.
        recorded: Fixture loader.

    Returns:
        None

    Raises:
        AssertionError: If the document of several megabytes is fetched too often.
    """
    upstream = _upstream(fake_fetcher, recorded, COMMIT)
    fetcher: Any = upstream.fetcher
    latest = attempt(lambda: upstream.lookup("npm", "@sveltejs/kit"))
    make_row("kit", "npm", ("3.7.1", ""), latest)
    assert fetcher.requests == [f"{NPM}/latest"]
    for _ in range(2):
        make_row("kit", "npm", ("3.6.0", ""), latest)
    assert fetcher.requests == [f"{NPM}/latest", NPM]


def test_what_nobody_can_tell_stops(fake_fetcher: Any, recorded: Loader) -> None:
    """A missing time, a failed request and a listing that is too short all stop (TOOLS-T12).

    Args:
        fake_fetcher: Offline fetcher class.
        recorded: Fixture loader.

    Returns:
        None

    Raises:
        AssertionError: If an unknown passes as later.
    """
    upstream = _upstream(fake_fetcher, recorded, COMMIT)
    fetcher: Any = upstream.fetcher
    del fetcher.responses[NPM]
    latest = attempt(lambda: upstream.lookup("npm", "@sveltejs/kit"))
    row = make_row("kit", "npm", ("3.7.0", ""), latest)
    assert row.status == UPDATE
    assert "counts as out before --since: " in row.detail
    assert "no recorded response" in row.detail
    fetcher.responses[NPM] = recorded("since-npm.json")
    del fetcher.responses[NPM]["time"]["3.7.1"]  # a version with no time
    asked_again = Upstream(fetcher, since=parse_moment(COMMIT))
    latest = attempt(lambda: asked_again.lookup("npm", "@sveltejs/kit"))
    row = make_row("kit", "npm", ("3.7.0", ""), latest)
    assert (row.status, row.out_at_since) == (UPDATE, "3.7.1")
    ruff = recorded("since-pypi-ruff.json")
    del ruff["releases"]["0.17.8"][1]["upload_time_iso_8601"]  # one file with no time
    fetcher.responses["https://pypi.org/pypi/ruff/json"] = ruff
    since_a_week_ago = Upstream(fetcher, since=parse_moment("2026-12-15T00:00:00Z"))
    row = make_row(
        "ruff", "pypi", ("0.17.7", ""), attempt(lambda: since_a_week_ago.lookup("pypi", "ruff"))
    )
    assert (row.status, row.out_at_since) == (UPDATE, "0.17.8")
    assert row.detail == "no publish time, so it counts as out before --since"
    with pytest.raises(FetchError, match="no release before 2026-12-22"):
        newest_out({"v2": "2026-12-30"}, Version("v2", (2,)), parse_moment(COMMIT))


@pytest.mark.parametrize(
    ("pin", "hold", "listed", "status"),
    [
        # v5.1 was out, and nine backports of an old line pushed it off the list.
        ("v5.0", "", [f"v4.9.{n}" for n in range(1, 10)], UPDATE),
        # v6.0.0 was out; the backports are of the pin's own line.
        ("v5", "", [f"v5.3.{n}" for n in range(1, 10)], UPDATE),
        # v5.1 failed its test, and a v5.1.1 that the list lost was never tested.
        ("v5.0", "v5.1", [f"v4.9.{n}" for n in range(1, 10)], UPDATE),
        ("v5.0", "v5.1", [f"v5.0.{n}" for n in range(1, 10)], UPDATE),
        ("v5.0.0", "v5.1", [f"v5.0.{n}" for n in range(1, 10)], UPDATE),
        # The list has the pin, so it has everything that came out after the pin.
        ("v5.0", "", ["v4.9.2", "v5.0.0", "v4.9.1"], LATER),
        ("v5", "", ["v5.3.1", "v4.9.1", "v5.0.0"], LATER),
        ("v5.0", "v5.1", ["v5.1", "v5.0"], LATER),
    ],
)
def test_a_list_that_lost_the_pin_stops(
    fake_fetcher: Any, pin: str, hold: str, listed: list[str], status: str
) -> None:
    """GitHub lists the newest releases only, so a missed one may be gone from it (TOOLS-T12).

    Args:
        fake_fetcher: Offline fetcher class.
        pin: The version in use.
        hold: The release that failed testing, or empty.
        listed: The releases that were out, newest first; v7.0.0 came out later.
        status: Expected status.

    Returns:
        None

    Raises:
        AssertionError: If an update passes that the list cannot vouch for.
    """
    days = {"v7.0.0": "2026-12-23T00:00:00Z"} | dict.fromkeys(listed, "2026-12-19T00:00:00Z")
    answer = [{"tag_name": tag, "published_at": day} for tag, day in days.items()]
    fetcher = fake_fetcher({f"{GITHUB}/o/r/releases?per_page=10": answer})
    upstream = Upstream(fetcher, since=parse_moment(COMMIT))
    row = make_row("o/r", "action", (pin, ""), attempt(lambda: upstream.lookup("github", "o/r")))
    version = parse_version(hold)
    holds = [Hold("o/r", version, "lint", "2026-12-20")] if version else []
    (judged,), problems = apply_exceptions([row], holds)
    assert (judged.status, problems) == (status, [])
    assert (row.out_at_since == "") is (status == UPDATE)
    assert (f"do not reach back to {pin}" in row.detail) is (status == UPDATE and pin != "v5.0.0")


def test_releases_above_the_latest_and_removed_ones_do_not_count(
    fake_fetcher: Any, recorded: Loader
) -> None:
    """A major line that ``latest`` does not name yet, and a version taken back, stop nothing.

    Args:
        fake_fetcher: Offline fetcher class.
        recorded: Fixture loader.

    Returns:
        None

    Raises:
        AssertionError: If either is taken for a missed update.
    """
    upstream = _upstream(fake_fetcher, recorded, COMMIT)
    fetcher: Any = upstream.fetcher
    document = fetcher.responses[NPM]
    document["versions"]["4.0.0"] = {}
    document["time"] |= {"4.0.0": "2026-12-01T00:00:00Z", "3.6.5": "2026-12-01T00:00:00Z"}
    latest = attempt(lambda: upstream.lookup("npm", "@sveltejs/kit"))
    assert make_row("kit", "npm", ("3.6.0", ""), latest).status == LATER
    # A pin that was taken back itself: npm lists every release, so nothing else is missing.
    assert make_row("kit", "npm", ("3.6.5", ""), latest).status == LATER


@pytest.mark.parametrize(
    ("hold", "pinned", "status", "problem"),
    [
        ("3.7.0", "3.6.0", LATER, ""),  # held at the commit; the newer one is for next time
        ("3.7.1", "3.7.0", HELD, ""),  # the latest itself failed
        ("3.6.0", "3.5.3", UPDATE, ""),  # 3.7.0 was out and nobody tested it
        ("3.7.0", "3.7.0", LATER, "no longer applies; remove it"),
    ],
)
def test_a_hold_is_judged_as_it_was_at_the_commit(
    fake_fetcher: Any, recorded: Loader, hold: str, pinned: str, status: str, problem: str
) -> None:
    """A newer release of a held item stops only when it was out (TOOLS-004, TOOLS-T12).

    Args:
        fake_fetcher: Offline fetcher class.
        recorded: Fixture loader.
        hold: The release that failed testing.
        pinned: The version in use.
        status: Expected status.
        problem: Expected end of the exception's problem, or empty.

    Returns:
        None

    Raises:
        AssertionError: If the hold is misjudged.
    """
    upstream = _upstream(fake_fetcher, recorded, "2026-12-23T00:00:00Z")
    latest = attempt(lambda: upstream.lookup("npm", "@sveltejs/kit"))
    version = parse_version(hold)
    assert version is not None
    row = make_row("kit", "npm", (pinned, ""), latest)
    (judged,), problems = apply_exceptions([row], [Hold("kit", version, "lint", "2026-12-22")])
    assert judged.status == status
    assert [p.endswith(problem) for p in problems] == ([True] if problem else [])


@pytest.mark.parametrize(
    ("then", "statuses", "said"),
    [
        ("", [LATER, LATER], "Update cffi 2.1.0 -> 2.1.1"),
        ("Update cffi v2.1.0 -> v2.1.1", [UPDATE, UPDATE], "cffi"),
        ("Add pycparser v3.1", [UPDATE, LATER], "cffi"),  # cffi alone came out later
        ("Remove pycparser v3.0", [UPDATE, LATER], "cffi"),
        ("Update idna v3.22 -> v3.20", [LATER, LATER], "cffi"),  # the way back is no upgrade
        (None, [UPDATE, UPDATE], "what was pending at --since is unknown: uv failed: no network"),
    ],
)
def test_the_resolver_looks_back(
    tmp_path: Path, fake_fetcher: Any, then: str | None, statuses: list[str], said: str
) -> None:
    """The lockfile is judged by what ``uv`` would have changed at the commit (TOOLS-T12).

    Args:
        tmp_path: Repository root.
        fake_fetcher: Offline fetcher class.
        then: What the resolver prints for the commit's time; None fails.
        statuses: Expected statuses of the summary row and of cffi's.
        said: Expected part of the summary row's detail.

    Returns:
        None

    Raises:
        AssertionError: If a change is misjudged.
    """
    (tmp_path / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    back = CommandResult(0, "", then) if then is not None else CommandResult(2, "", "no network")
    fetcher = fake_fetcher(
        commands={
            (*LOCK, "2999-12-31T00:00:00Z"): CommandResult(0, "", "Update cffi v2.1.0 -> v2.1.1"),
            (*LOCK, "2026-12-22T12:00:00Z"): back,
        }
    )
    ctx = Context(tmp_path, fetcher, Upstream(fetcher, since=parse_moment(COMMIT)))
    rows = check_lockfile(ctx, {"command": [*LOCK, "2999-12-31T00:00:00Z"]}, set())
    assert [row.status for row in rows] == statuses
    assert said in rows[0].detail


def _ruff_repo(root: Path, locked: str) -> list[str]:
    """Write a repository that locks one ruff, and return the arguments to check it.

    Args:
        root: Empty directory.
        locked: The locked version.

    Returns:
        list[str]: ``--config``, ``--root`` and ``--gate``.

    Raises:
        OSError: If a file cannot be written.
    """
    (root / "pyproject.toml").write_text('[project]\ndependencies = ["ruff"]\n')
    (root / "uv.lock").write_text(f'[[package]]\nname = "ruff"\nversion = "{locked}"\n')
    (root / "check-updates.toml").write_text("[pypi]\n", encoding="utf-8")
    return ["--config", str(root / "check-updates.toml"), "--root", str(root), "--gate"]


def test_the_gate_names_what_the_next_release_takes(
    tmp_path: Path, fake_fetcher: Any, recorded: Loader, capsys: pytest.CaptureFixture[str]
) -> None:
    """A later update passes and is named last; one second more and it stops (TOOLS-T12).

    Args:
        tmp_path: Repository root.
        fake_fetcher: Offline fetcher class.
        recorded: Fixture loader.
        capsys: Output capture.

    Returns:
        None

    Raises:
        AssertionError: If the exit status or the last line is wrong.
    """
    argv = _ruff_repo(tmp_path, "0.17.7")
    fetcher = fake_fetcher({"https://pypi.org/pypi/ruff/json": recorded("since-pypi-ruff.json")})
    before, after = "2026-12-17T12:06:41-05:00", "2026-12-17T12:06:42-05:00"
    assert check_updates.main([*argv, "--since", before], fetcher) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == "check-updates: gate passed; for the next release: ruff 0.17.8"
    assert "0 update available, 1 published later, 0 unknown" in lines[-2]
    assert "published later: ruff: 0.17.8 came out at 2026-12-17T17:06:41.509378Z" in "\n".join(
        lines
    )
    assert check_updates.main([*argv, "--since", after], fetcher) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == "check-updates: gate failed: 1 update available (ruff)"
    assert check_updates.main(argv, fetcher) == 1  # with no --since, as before
    capsys.readouterr()
    assert check_updates.main([*argv, "--json", "--since", before], fetcher) == 0
    (row,) = json.loads(capsys.readouterr().out)["items"]
    assert (row["status"], row["out_at_since"]) == ("published later", "0.17.7")


@pytest.mark.parametrize("value", ["", "yesterday", "2026-12-17", "2026-12-17T12:00:00"])
def test_a_moment_needs_a_time_and_an_offset(
    tmp_path: Path, fake_fetcher: Any, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    """A moment that nobody can place exits 2 before any request (TOOLS-T05).

    Args:
        tmp_path: Repository root.
        fake_fetcher: Offline fetcher class.
        capsys: Output capture.
        value: The value of ``--since``.

    Returns:
        None

    Raises:
        AssertionError: If the run goes on.
    """
    fetcher = fake_fetcher()
    with pytest.raises(SystemExit) as stop:
        check_updates.main([*_ruff_repo(tmp_path, "0.17.7"), "--since", value], fetcher)
    assert (stop.value.code, fetcher.requests) == (2, [])
    assert "give an ISO 8601 time with its offset" in capsys.readouterr().err
