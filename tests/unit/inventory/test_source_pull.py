"""Getting a bundle, and what the node keeps of it (CFG-021, META-017, SEC-003, E.43).

A bundle comes from a file or from a local HTTPS server with a certificate of
a test CA. Whatever goes wrong, the last good bundle stays, the record says
why, and no message, log or file holds the token.

Dependencies:
    pytest; tests.unit.lifecycle.helpers: The HTTPS server and its certificates.

Example:
    $ uv run pytest tests/unit/inventory/test_source_pull.py
"""

import fcntl
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from tests.unit.inventory.source_bundles import changed, raw, replacement
from tests.unit.inventory.source_worlds import NOW
from tests.unit.lifecycle.helpers import HttpsServer, Pki, Route, start_https_server
from vakr.credentials.secret import Secret
from vakr.health.model import Status
from vakr.health.source_check import judge
from vakr.inventory.source import fetch as fetching
from vakr.inventory.source.bundle import MAX_BUNDLE_BYTES
from vakr.inventory.source.fetch import FetchError, fetch
from vakr.inventory.source.kept import (
    keep_bundle,
    keep_record,
    kept_bundle,
    read_record,
    stamp,
)
from vakr.inventory.source.pull import MAX_LOGGED, PullError, last_bundle, pull
from vakr.inventory.source.settings import SourceSettings
from vakr.lifecycle.egress.client import EgressSettings, HttpsClient
from vakr.lifecycle.egress.errors import EgressError
from vakr.lifecycle.egress.proxy import ProxyPolicy
from vakr.lifecycle.egress.truststore import build_context
from vakr.ports.clock import ManualClock

TOKEN = "hir_MARK-TOKEN-0123456789"  # noqa: S105  # a marker, to be looked for
PATH = "/api/v1/exports/netops?audience=vakr"


@pytest.fixture
def egress(pki: Pki, tmp_path: Path) -> EgressSettings:
    """Trust the CA of the test server.

    Args:
        pki: The test certificates.
        tmp_path: Directory for the trust store.

    Returns:
        EgressSettings: Settings with no proxy.

    Raises:
        None
    """
    store = tmp_path / "ca.d"
    store.mkdir()
    (store / "test.pem").write_bytes(pki.ca.cert_path.read_bytes())
    return EgressSettings(build_context(store, (pki.other_ca.cert_path,)), ProxyPolicy(None))


def over(server: HttpsServer) -> SourceSettings:
    """Name the bundle on the test server.

    Args:
        server: The server.

    Returns:
        SourceSettings: The settings.

    Raises:
        None
    """
    return SourceSettings(server.base + PATH, token="hirdir")  # noqa: S106  # its name


def test_cfg021_a_bundle_over_https_is_kept(
    https_server: HttpsServer, egress: EgressSettings, tmp_path: Path
) -> None:
    """CFG-021, META-017: the token goes in a header, and the node keeps what it got.

    Args:
        https_server: The server.
        egress: Trusts it.
        tmp_path: The state directory.

    Returns:
        None

    Raises:
        None
    """
    https_server.routes[PATH] = Route(200, raw(replacement()))
    found = pull(over(https_server), Secret(TOKEN), egress, tmp_path, ManualClock(NOW))
    assert https_server.tokens == [f"Bearer {TOKEN}"]
    assert kept_bundle(tmp_path) == raw(replacement())
    assert last_bundle(over(https_server), tmp_path, ManualClock(NOW)) == found
    record = read_record(tmp_path)
    assert (record.pulled_at, record.error) == (stamp(NOW), None)
    assert judge(record).status is Status.OK
    kept = tmp_path / "inventory/hirdir.json"
    assert (kept.stat().st_mode & 0o777, kept.parent.stat().st_mode & 0o777) == (0o640, 0o750)


@pytest.mark.parametrize(
    ("status", "why"),
    [
        (401, "hirdir refused the token (401)"),
        (403, "it needs View-only"),
        (404, "there is no bundle at this address"),
        (422, "check vakr's short name there"),
        (500, "hirdir answered 500"),
        (302, "HTTP 302: the server names another address"),
    ],
)
def test_cfg021_a_refusal_leaves_everything_as_it_was(
    status: int, why: str, https_server: HttpsServer, egress: EgressSettings, tmp_path: Path,
    caplog: pytest.LogCaptureFixture, pki: Pki,
) -> None:  # fmt: skip
    """CFG-021, SEC-003: each answer has its reason; another host gets no token.

    Args:
        status: The server's answer.
        why: Part of the reason.
        https_server: The server.
        egress: Trusts it.
        tmp_path: The state directory.
        caplog: The log.
        pki: The certificates of the other host.

    Returns:
        None

    Raises:
        None
    """
    caplog.set_level(logging.DEBUG)
    other, stop = start_https_server(pki.server)
    settings, clock = over(https_server), ManualClock(NOW)
    https_server.routes[PATH] = Route(200, raw(replacement()))
    pull(settings, Secret(TOKEN), egress, tmp_path, clock)
    https_server.routes[PATH] = Route(status, TOKEN.encode(), {"Location": other.base + PATH})
    with pytest.raises(PullError) as info:
        pull(settings, Secret(TOKEN), egress, tmp_path, clock)
    stop()
    assert why in str(info.value)
    assert other.requests == []
    assert kept_bundle(tmp_path) == raw(replacement())
    record = read_record(tmp_path)
    assert (record.pulled_at, record.error) == (stamp(NOW), str(info.value))
    said = judge(record)
    assert said.status is Status.WARNING
    assert why in said.summary
    files = "".join(p.read_text() for p in (tmp_path / "inventory").iterdir())
    for text in (str(info.value), repr(info.value), caplog.text, said.summary, files):
        assert TOKEN not in text


def test_cfg021_a_busy_hirdir_is_asked_three_times(
    https_server: HttpsServer, egress: EgressSettings
) -> None:
    """CFG-021: vakr waits as long as hirdir says, and never more than a minute.

    Args:
        https_server: The server.
        egress: Trusts it.

    Returns:
        None

    Raises:
        None
    """
    waits: list[float] = []
    https_server.routes[PATH] = Route(503, b"", {"Retry-After": "7"})

    def sleep(seconds: float) -> None:
        """Note the wait; after the second one hirdir asks for an hour.

        Args:
            seconds: How long.

        Returns:
            None

        Raises:
            None
        """
        waits.append(seconds)
        https_server.routes[PATH] = Route(503, b"", {"Retry-After": "3600"})

    with pytest.raises(FetchError, match=r"busy \(503\), also after 3 tries"):
        fetch(over(https_server), Secret(TOKEN), egress, sleep)
    assert (waits, len(https_server.requests)) == ([7.0, 60.0], 3)


def test_cfg021_an_answer_that_drips_ends(
    https_server: HttpsServer, egress: EgressSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFG-021, E.43: one answer has a time limit as a whole, beside the one for each read.

    Args:
        https_server: The server.
        egress: Trusts it.
        monkeypatch: Sets a limit that has passed already.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(fetching, "TOTAL_S", 0.0)
    https_server.routes[PATH] = Route(200, raw(replacement()))
    with pytest.raises(FetchError, match="took longer than 0 s"):
        fetch(over(https_server), Secret(TOKEN), egress)


def test_cfg021_a_file_is_read_with_its_bounds(tmp_path: Path) -> None:
    """META-017: a missing file, a folder and a file that is too large each have a reason.

    Args:
        tmp_path: Directory for the files.

    Returns:
        None

    Raises:
        None
    """
    here, state, clock = tmp_path / "bundle.json", tmp_path / "state", ManualClock(NOW)
    settings = SourceSettings(str(here))
    for make, why in (
        (lambda: None, "No such file or directory; the vakr user must be able to read it"),
        (here.mkdir, "Is a directory"),
    ):
        make()
        with pytest.raises(PullError, match=why):
            pull(settings, None, None, state, clock)
    big = tmp_path / "big.json"
    with big.open("wb") as handle:
        handle.truncate(MAX_BUNDLE_BYTES + 100)
    with pytest.raises(PullError, match="larger than 32 MiB"):
        pull(replace(settings, bundle=str(big)), None, None, state, clock)
    assert last_bundle(settings, state, clock) is None
    assert judge(read_record(tmp_path / "other")).status is Status.WARNING  # nothing pulled yet


def test_e43_an_older_bundle_than_the_applied_one_is_refused(tmp_path: Path) -> None:
    """E.43 #2: it would undo changes; the same bundle again is fine, and so is a newer one.

    Args:
        tmp_path: Directory for the files.

    Returns:
        None

    Raises:
        None
    """
    here, clock = tmp_path / "bundle.json", ManualClock(NOW)
    settings, state = SourceSettings(str(here)), tmp_path / "state"
    here.write_bytes(raw(replacement()))
    found = pull(settings, None, None, state, clock)
    keep_record(state, applied_from=stamp(found.generated_at))
    pull(settings, None, None, state, clock)
    here.write_bytes(changed("generated_at", "2026-12-11T00:00:00Z"))
    with pytest.raises(PullError, match="is before the bundle that was applied last"):
        pull(settings, None, None, state, clock)
    assert last_bundle(settings, state, clock) == found
    with pytest.raises(PullError, match="audience: is vakr, not vakr-lab"):
        last_bundle(replace(settings, audience="vakr-lab"), state, clock)


def test_e43_unknown_fields_are_logged_by_name(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """E.43 #3: the name of a field that vakr doesn't know is logged, and never its value.

    Args:
        tmp_path: Directory for the files.
        caplog: The log.

    Returns:
        None

    Raises:
        None
    """
    here = tmp_path / "bundle.json"
    here.write_bytes(changed("devices.0.model", "MARK-VALUE"))  # platform is known since 1.4.0
    pull(SourceSettings(str(here)), None, None, tmp_path / "state", ManualClock(NOW))
    assert "'devices.model'" in caplog.text
    assert "MARK-VALUE" not in caplog.text


def test_e43_the_log_names_a_few_unknown_fields_then_counts_the_rest(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """E.43 #3, E.51: one log line names at most ``MAX_LOGGED`` fields, quoted, then a count.

    Args:
        tmp_path: Directory for the files.
        caplog: The log.

    Returns:
        None

    Raises:
        None
    """
    given = replacement()
    given |= {f"extra{n}\x1b[2J{'n' * 80}": "MARK-VALUE" for n in range(30)}
    here = tmp_path / "bundle.json"
    here.write_bytes(raw(given))
    pull(SourceSettings(str(here)), None, None, tmp_path / "state", ManualClock(NOW))
    (said,) = [r.getMessage() for r in caplog.records if "doesn't know" in r.getMessage()]
    assert said.endswith(f" and at least {20 - MAX_LOGGED} more")  # a reading keeps 20 (E.43 #3)
    assert said.count("'extra") == MAX_LOGGED
    assert "'extra0?[2J" in said  # printable, quoted
    assert "\x1b" not in said
    assert "MARK-VALUE" not in said
    assert len(said) < 100 + MAX_LOGGED * 70


def test_e43_a_damaged_record_counts_as_none(tmp_path: Path) -> None:
    """E.43: a record that can't be read never stops a pull.

    Args:
        tmp_path: The state directory.

    Returns:
        None

    Raises:
        None
    """
    folder = tmp_path / "inventory"
    folder.mkdir()
    for text in ("", "[]", '{"waiting": "x", "error": 3}', "{",
                 '{"applied_from": "yesterday", "pulled_at": "2026-12-13T12:00:00"}'):  # fmt: skip
        (folder / "source.json").write_text(text)
        assert read_record(tmp_path) == type(read_record(tmp_path))()


@pytest.mark.parametrize("secret", [f"{TOKEN}\n", f"{TOKEN} x", f"{TOKEN}\u2019", ""])
def test_sec003_a_token_that_no_header_can_hold_is_never_shown(
    secret: str, https_server: HttpsServer, egress: EgressSettings, tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:  # fmt: skip
    """SEC-003, CFG-021: a line break in the credentials file, for one. The record says why.

    Args:
        secret: The token as the file has it.
        https_server: The server; it gets no request.
        egress: Trusts it.
        tmp_path: The state directory.
        caplog: The log.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(PullError, match="a character that no token has") as info:
        pull(over(https_server), Secret(secret), egress, tmp_path, ManualClock(NOW))
    assert https_server.requests == []
    assert read_record(tmp_path).error == str(info.value)
    assert TOKEN not in str(info.value) + caplog.text


def test_sec003_the_client_never_shows_a_header(
    https_server: HttpsServer, egress: EgressSettings
) -> None:
    """SEC-003, EGRESS-001: the shared client refuses such a header in words of its own.

    Args:
        https_server: The server.
        egress: Trusts it.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(EgressError, match="a character that HTTP doesn't allow") as info:
        HttpsClient(egress).get(https_server.base, {"Authorization": f"Bearer {TOKEN}\n"})
    assert TOKEN not in str(info.value)


def test_e43_a_pipe_never_blocks_the_pull(tmp_path: Path) -> None:
    """E.43: a named pipe with no writer, a folder and a device are no plain files.

    Args:
        tmp_path: Directory for the pipe.

    Returns:
        None

    Raises:
        None
    """
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    for path in (pipe, Path("/dev/zero")):
        with pytest.raises(FetchError, match="is not a plain file"):
            fetch(SourceSettings(str(path)), None, None)


def test_e43_a_bundle_from_the_future_is_refused(tmp_path: Path) -> None:
    """E.43 #2: once applied, it would shut out every true bundle. Five minutes are allowed.

    Args:
        tmp_path: Directory for the files.

    Returns:
        None

    Raises:
        None
    """
    here, state = tmp_path / "bundle.json", tmp_path / "state"
    settings = SourceSettings(str(here))
    here.write_bytes(changed("generated_at", f"{NOW + timedelta(minutes=5):%Y-%m-%dT%H:%M:%SZ}"))
    pull(settings, None, None, state, ManualClock(NOW))
    with pytest.raises(PullError, match="is in the future; compare the clocks"):
        pull(settings, None, None, state, ManualClock(NOW - timedelta(seconds=1)))


def test_e43_two_commands_at_once_lose_nothing(tmp_path: Path) -> None:
    """E.43: a pull and an apply change the record at one time; the lock lets one wait.

    Args:
        tmp_path: The state directory.

    Returns:
        None

    Raises:
        None
    """
    keep_bundle(tmp_path, b"{}")
    with ThreadPoolExecutor(1) as pool, (tmp_path / "inventory/.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        second = pool.submit(keep_record, tmp_path, waiting=7)
        with pytest.raises(TimeoutError):
            second.result(timeout=0.2)
        fcntl.flock(lock, fcntl.LOCK_UN)
        second.result(timeout=10)
    keep_record(tmp_path, pulled_at=stamp(NOW))
    record = read_record(tmp_path)
    assert (record.waiting, record.pulled_at is not None) == (7, True)
    assert sorted(p.name for p in (tmp_path / "inventory").iterdir()) == [
        ".lock", "hirdir.json", "source.json"]  # fmt: skip
