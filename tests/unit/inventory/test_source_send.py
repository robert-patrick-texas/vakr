"""How a report goes to hirdir, and what can go wrong on the way (CFG-023, META-023, E.43 #30, #32).

The server is ``FakeHirdir``, which holds each request to hirdir's own OpenAPI
document. Its answers come over a local HTTPS connection with a test CA.

Dependencies:
    pytest; tests.unit.inventory.source_hirdir.

Example:
    $ uv run pytest tests/unit/inventory/test_source_send.py
"""

import json
from datetime import UTC, datetime
from typing import Any

import pytest

from tests.unit.inventory.source_hirdir import FakeHirdir
from tests.unit.inventory.source_small import H
from tests.unit.inventory.test_source_pull import TOKEN, egress
from tests.unit.lifecycle.helpers import FakeClock, HttpsServer, Route
from vakr.credentials.secret import Secret
from vakr.inventory.source.exchange import FILE_S, POLL_S, Exchange, ReportError
from vakr.inventory.source.report import GROUPS, ITEMS, ReportFile, Row
from vakr.inventory.source.send import Delivered, Taken, send_report
from vakr.lifecycle.egress.client import EgressSettings

__all__ = ["egress"]
SEEN = datetime(2026, 12, 13, 12, 0, 1, 234567, tzinfo=UTC)
ONE = ReportFile(ITEMS, (Row("r1", H(1), H(101), "online", SEEN), Row("r2", H(2), H(102))))
STACKS = ReportFile(GROUPS, (Row("s1", H(3), H(103), "unreachable", SEEN),))


@pytest.fixture
def hirdir(https_server: HttpsServer) -> FakeHirdir:
    """Answer the import routes.

    Args:
        https_server: The server.

    Returns:
        FakeHirdir: hirdir.

    Raises:
        None
    """
    return FakeHirdir(https_server)


@pytest.fixture
def clock() -> FakeClock:
    """Return a clock that moves only when somebody waits.

    Args:
        None

    Returns:
        FakeClock: The clock.

    Raises:
        None
    """
    return FakeClock()


@pytest.fixture
def exchange(https_server: HttpsServer, egress: EgressSettings, clock: FakeClock) -> Exchange:
    """Bind to the server.

    Args:
        https_server: The server.
        egress: Trusts it.
        clock: Waits without waiting.

    Returns:
        Exchange: The requests of a report.

    Raises:
        None
    """
    return Exchange(https_server.base + "/", Secret(TOKEN), egress, clock.sleep, clock)


def sent(exchange: Exchange, hirdir: FakeHirdir, *files: ReportFile) -> Delivered:
    """Send files, and prove that each request fitted hirdir's document.

    Args:
        exchange: The requests.
        hirdir: The server.
        *files: The files; the items alone when left out.

    Returns:
        Delivered: How it went.

    Raises:
        None
    """
    done = send_report(exchange, files or (ONE,), "vakr")
    assert hirdir.wrong == []
    return done


def problem(status: int, detail: str, *errors: str) -> Route:
    """Make an error of hirdir's.

    Args:
        status: HTTP status.
        detail: What is wrong.
        *errors: What is wrong with each field.

    Returns:
        Route: The answer.

    Raises:
        None
    """
    said = {"title": "Invalid input", "status": status, "detail": detail,
            "errors": [{"field": "system", "message": text} for text in errors]}  # fmt: skip
    return Route(status, json.dumps(said).encode())


def test_cfg023_both_files_are_taken(
    exchange: Exchange, hirdir: FakeHirdir, https_server: HttpsServer
) -> None:
    """E.43 #30: one import for each file, of everything that vakr reports, in the mode update.

    Args:
        exchange: The requests.
        hirdir: The server.
        https_server: Its log.

    Returns:
        None

    Raises:
        None
    """
    done = sent(exchange, hirdir, ONE, STACKS)
    assert done == Delivered((ONE, STACKS), (Taken(2), Taken(1)))
    assert hirdir.queries == [{"system": "vakr", "complete": "true"}] * 2
    assert hirdir.files == [
        {"schema": "hirdir/1", "entity": "items", "mode": "update", "records": [
            {"hid": H(1), "external_id": H(101), "observed_status": "online",
             "observed_at": "2026-12-13T12:00:01.234567+00:00"},
            {"hid": H(2), "external_id": H(102)}]},
        {"schema": "hirdir/1", "entity": "device_groups", "mode": "update", "records": [
            {"hid": H(3), "external_id": H(103), "observed_status": "unreachable",
             "observed_at": "2026-12-13T12:00:01.234567+00:00"}]},
    ]  # fmt: skip
    assert set(https_server.tokens) == {f"Bearer {TOKEN}"}


def test_cfg023_vakr_waits_for_hirdirs_work(
    exchange: Exchange, hirdir: FakeHirdir, clock: FakeClock
) -> None:
    """A file of more than a hundred rows is previewed in the background, and every apply is.

    Args:
        exchange: The requests.
        hirdir: The server.
        clock: The time.

    Returns:
        None

    Raises:
        None
    """
    hirdir.looks = 3
    start = clock()
    assert sent(exchange, hirdir).error is None
    assert (hirdir.applied, clock() - start) == (1, 6 * POLL_S)


def test_e43_a_refused_row_holds_no_other_back(exchange: Exchange, hirdir: FakeHirdir) -> None:
    """E.43 #32: the number of refused rows, and the first five with hirdir's reason.

    A row that finds no record counts too. Else a report that goes to the wrong hirdir
    would look as if all was well.

    Args:
        exchange: The requests.
        hirdir: The server.

    Returns:
        None

    Raises:
        None
    """
    rows = tuple(Row(f"r{n}", H(n), H(100 + n)) for n in range(1, 10))
    hirdir.refused = {H(n): f"no. {n}\x1b[31m is retired" for n in (2, 3, 4)}
    hirdir.unknown = {H(6): "", H(7): "it is a stack", H(8): "x"}
    hirdir.fields = {"stale": 1}
    done = sent(exchange, hirdir, ReportFile(ITEMS, rows), STACKS)
    assert (done.refused, done.error) == (7, None)  # the stack's key is refused too
    assert done.first == (
        "r2: no. 2?[31m is retired", "r3: no. 3?[31m is retired", "r4: no. 4?[31m is retired",
        "r6: hirdir has no such record", "r7: it is a stack")  # fmt: skip
    assert done.taken[0].later == 1
    hirdir.refused, hirdir.unknown = {H(1): "long " * 100}, {}
    assert len(sent(exchange, hirdir).first[0]) == 200


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        (Route(401), "hirdir refused the token of the report (401)"),
        (Route(403), "it needs the Inventory role"),
        (Route(404, b"<html>"), "check inventory.source.address"),
        (Route(405), "check inventory.source.address"),
        (Route(302, headers={"Location": "https://other.example.net/"}), "HTTP 302: the server "
         "names another address"),
        (problem(422, "a system", "there is no system vakr", "ask an admin"),
         "hirdir answered 422: there is no system vakr; ask an admin"),
        (problem(413, "the file is too large"), "hirdir answered 413: the file is too large"),
        (Route(500, b"[1]"), "hirdir answered 500"),
        (Route(201, b"<html>"), "not one of hirdir's imports"),
        (Route(201, b"[]"), "not one of hirdir's imports"),
        (Route(201, b'{"job": {"hid": "../../users", "status": "previewed", "stale": 0, '
         b'"not_reported": 0}}'), "not one of hirdir's imports"),
        (Route(201, b"[" * 100_000), "not one of hirdir's imports"),
    ],
)  # fmt: skip
def test_cfg023_a_refused_file_says_why(
    answer: Route, why: str, exchange: Exchange, hirdir: FakeHirdir, https_server: HttpsServer
) -> None:
    """Each answer has its reason in plain words, and nothing more is asked.

    Args:
        answer: hirdir's answer to the file.
        why: Part of the reason.
        exchange: The requests.
        hirdir: The server.
        https_server: Its log.

    Returns:
        None

    Raises:
        None
    """
    hirdir.instead = {"preview": [answer]}
    done = sent(exchange, hirdir)
    assert why in (done.error or "")
    assert (len(https_server.requests), done.taken) == (1, ())


@pytest.mark.parametrize("step", ["job", "rows"])
def test_sec003_no_step_follows_a_redirect(
    step: str, exchange: Exchange, hirdir: FakeHirdir, https_server: HttpsServer
) -> None:
    """E.43 #5: the token stays with one host, also where vakr only looks.

    Args:
        step: The request that is sent elsewhere.
        exchange: The requests.
        hirdir: The server.
        https_server: Its log.

    Returns:
        None

    Raises:
        None
    """
    away = f"{https_server.base}/elsewhere"
    hirdir.instead = {step: [Route(302, headers={"Location": away})]}
    assert "the server names another address" in (sent(exchange, hirdir).error or "")
    assert "/elsewhere" not in https_server.requests


def test_cfg023_the_report_names_vakr_as_hirdir_does(
    exchange: Exchange, hirdir: FakeHirdir
) -> None:
    """E.43 #30: ``system`` is the audience, which a team can choose.

    Args:
        exchange: The requests.
        hirdir: The server.

    Returns:
        None

    Raises:
        None
    """
    hirdir.system = "vakr-east"
    assert send_report(exchange, (ONE,), "vakr-east").error is None
    assert (hirdir.wrong, hirdir.queries[0]["system"]) == ([], "vakr-east")


def test_e43_one_file_does_not_hold_the_other_back(exchange: Exchange, hirdir: FakeHirdir) -> None:
    """The second file is sent although the first failed, and one reason is said once.

    Args:
        exchange: The requests.
        hirdir: The server.

    Returns:
        None

    Raises:
        None
    """
    hirdir.instead = {"preview": [Route(500)]}
    done = sent(exchange, hirdir, ONE, STACKS)
    assert (done.error, done.taken) == ("items: hirdir answered 500", (Taken(1),))
    hirdir.instead = {"preview": [Route(403), Route(403)]}
    assert (sent(exchange, hirdir, ONE, STACKS).error or "").startswith("hirdir does not let")


@pytest.mark.parametrize("step", ["preview", "apply", "job", "rows"])
def test_cfg023_a_busy_hirdir_is_asked_again(
    step: str, exchange: Exchange, hirdir: FakeHirdir, clock: FakeClock
) -> None:
    """A 503 did nothing in hirdir, so the same request is sent again after the wait it names.

    Args:
        step: The request that finds hirdir busy.
        exchange: The requests.
        hirdir: The server.
        clock: The time.

    Returns:
        None

    Raises:
        None
    """
    hirdir.instead = {step: [Route(503, headers={"Retry-After": "7"}),
                             Route(503, headers={"Retry-After": "0"})]}  # fmt: skip
    start = clock()
    assert sent(exchange, hirdir).error is None
    assert (len(hirdir.files), hirdir.applied) == (1, 1)
    assert clock() - start == 7 + POLL_S + POLL_S  # never at once; and one look at the apply


@pytest.mark.parametrize("never", ["busy", "working"])
def test_cfg023_a_file_has_ten_minutes(
    never: str, exchange: Exchange, hirdir: FakeHirdir, clock: FakeClock
) -> None:
    """E.43: hirdir that stays busy, or never ends its work, stops the file, and only that one.

    Args:
        never: What hirdir does.
        exchange: The requests.
        hirdir: The server.
        clock: The time.

    Returns:
        None

    Raises:
        None
    """
    start = clock()
    if never == "busy":
        hirdir.instead = {"preview": [Route(503)] * 1_000}
    hirdir.looks = 10_000
    done = sent(exchange, hirdir, ONE, STACKS)
    why = "was busy (503) for" if never == "busy" else "took longer than"
    assert f"hirdir {why} 10 minutes" in (done.error or "")
    assert 2 * FILE_S <= clock() - start <= 2 * (FILE_S + POLL_S)


def test_cfg023_a_wait_ends_with_the_time(
    exchange: Exchange, hirdir: FakeHirdir, clock: FakeClock
) -> None:
    """A wait that hirdir names doesn't go past the 10 minutes.

    Args:
        exchange: The requests.
        hirdir: The server.
        clock: The time.

    Returns:
        None

    Raises:
        None
    """
    hirdir.instead = {"preview": [Route(503, headers={"Retry-After": "59"})] * 20}
    sent(exchange, hirdir)
    assert clock() == FILE_S


@pytest.mark.parametrize("status", ["failed", "stopped"])
def test_cfg023_hirdir_gives_up(status: str, exchange: Exchange, hirdir: FakeHirdir) -> None:
    """Work that ended badly is no report, and hirdir's reason is kept.

    Args:
        status: How it ended.
        exchange: The requests.
        hirdir: The server.

    Returns:
        None

    Raises:
        None
    """
    hirdir.fields = {"status": status, "failure": "the worker stopped"}
    assert sent(exchange, hirdir).error == "hirdir gave up on the report: the worker stopped"


def test_sec003_the_token_is_in_no_message(
    exchange: Exchange, hirdir: FakeHirdir, egress: EgressSettings
) -> None:  # fmt: skip
    """SEC-003: not where an answer repeats it, and not where it is no token at all.

    Args:
        exchange: The requests.
        hirdir: The server.
        egress: The HTTPS settings.

    Returns:
        None

    Raises:
        None
    """
    hirdir.instead = {"preview": [problem(422, f"what is Bearer {TOKEN}?")]}
    assert sent(exchange, hirdir).error == "hirdir answered 422: what is Bearer ***?"
    hirdir.refused = {H(1): f"no such token: {TOKEN}"}
    assert sent(exchange, hirdir).first == ("r1: no such token: ***",)
    with pytest.raises(ReportError) as caught:
        Exchange("https://hirdir.example.net", Secret(f"{TOKEN}\nX: y"), egress)
    assert TOKEN not in str(caught.value)


def test_cfg023_a_strange_page_of_rows(exchange: Exchange, hirdir: FakeHirdir) -> None:
    """An answer that vakr can't read is an error and no crash, also at the last step.

    Args:
        exchange: The requests.
        hirdir: The server.

    Returns:
        None

    Raises:
        None
    """
    strange: list[Any] = [{}, {"total": "many"}, {"total": 1, "items": [{"row": 99}]},
                          {"total": 1, "items": None}, [], None, {"total": -3, "items": []},
                          {"total": float("inf"), "items": []}]  # fmt: skip
    for page in strange:
        hirdir.instead = {"rows": [Route(200, json.dumps(page).encode())]}
        assert "not one of hirdir's imports" in (sent(exchange, hirdir).error or ""), page
    assert hirdir.applied == len(strange)
