"""``vakr inventory sync``, and the question before a large stop (META-022, CFG-022, E.43 #14, #19).

Runs the real commands on a relocated install with a SQLite database; the bundle
is a file that each test writes again.

Dependencies:
    pytest; tests.unit.inventory.source_cli_kit, source_small.

Example:
    $ uv run pytest tests/unit/inventory/test_source_sync.py
"""

import io
import json
from collections.abc import Iterable
from contextlib import closing, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from sqlite3 import connect

import pytest

from tests.unit.inventory.inventory_fixtures import write_inventory
from tests.unit.inventory.source_bundles import raw
from tests.unit.inventory.source_cli_kit import EDITED, FILE, before_hirdir, configure, run
from tests.unit.inventory.source_small import device, doc
from vakr.adapters.sqlite.metadata import METADATA_FILE
from vakr.cli import inventory_sync
from vakr.config.loader import ConfigError
from vakr.domain.errors import StorageError
from vakr.health.model import Status
from vakr.health.replication_check import check_replication
from vakr.health.source_check import OLD_PRIMARY, check_source
from vakr.inventory.source import kept
from vakr.inventory.source.kept import keep_record, read_record
from vakr.lifecycle.configmerge import Issue, Origin
from vakr.replication.role_record import PARTNER_FILE, ROLE_FILE, append_change, write_json

AUTO = """config_version = 4
[security]
allowed_target_cidrs = ["192.0.2.0/24"]
[inventory.source]
kind = "hirdir"
bundle = "{bundle}"
apply = "auto"
"""


class Terminal(io.StringIO):
    """Standard input of a person at a terminal."""

    def isatty(self) -> bool:
        """Say that somebody can be asked.

        Args:
            None

        Returns:
            bool: ``True``.

        Raises:
            None
        """
        return True


def says(root: Path, count: int, removed: Iterable[int] = (), **fields: object) -> None:
    """Write what hirdir's next bundle says.

    Args:
        root: Install root.
        count: How many devices it holds.
        removed: The numbers of those whose box was cleared.
        **fields: Fields of the bundle to replace.

    Returns:
        None

    Raises:
        None
    """
    gone = set(removed)
    rows = [device(n, f"r{n}", f"192.0.2.{n}", status="removed" if n in gone else "registered")
            for n in range(1, count + 1)]  # fmt: skip
    (root / "bundle.json").write_bytes(raw(doc(devices=rows) | fields))


def states(capsys: pytest.CaptureFixture[str]) -> list[str]:
    """List the states of the stored devices by name.

    Args:
        capsys: Captures output.

    Returns:
        list[str]: Such as ``['enabled', 'disabled']``.

    Raises:
        None
    """
    return [d["state"] for d in json.loads(run(capsys, "list", "--json")[1])["devices"]]


@pytest.fixture
def auto(root: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """Join hirdir with ``apply = "auto"`` and six devices that a person applied.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        Path: The install root.

    Raises:
        None
    """
    configure(root, AUTO.format(bundle=root / "bundle.json"))
    says(root, 6)
    assert (run(capsys, "pull")[0], run(capsys, "apply")[0]) == (0, 0)
    return root


def test_cfg022_review_pulls_and_applies_nothing(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """META-022: without a person is off by default.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, out, err = run(capsys, "sync")
    assert (code, err) == (0, "")
    assert "3 devices" in out
    assert out.endswith("a person applies the changes: vakr inventory plan\n")
    assert states(capsys) == []
    keep_record(root / "var/lib/vakr", held="from a time with auto")
    assert check_source().status is Status.OK
    run(capsys, "sync")
    assert read_record(root / "var/lib/vakr").held is None


def test_cfg022_auto_starts_after_a_person_applied_a_plan(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFG-022, E.43 #14: before that the timer only pulls, and the health check warns.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    configure(root, AUTO.format(bundle=root / "bundle.json"))
    says(root, 2)
    code, out, err = run(capsys, "sync", "--unattended")
    assert (code, "2 devices" in out) == (1, True)
    assert "nothing applied: nobody has applied a plan on this node yet; read `vakr inv" in err
    assert states(capsys) == []
    found = check_source()
    assert found.status is Status.WARNING
    assert "the timer applied nothing: nobody has applied a plan on this node yet" in found.summary
    assert run(capsys, "apply")[0] == 0
    assert check_source().status is Status.OK
    says(root, 3)
    write_inventory(root / "etc/vakr", FILE)  # new devices: an apply would refuse this file
    code, out, err = run(capsys, "sync", "--unattended")
    assert (code, err) == (0, "")
    assert "hirdir (bundle of 2026-12-13 07:00:00 EST): 1 add, 2 unchanged\n  add device r3" in out
    assert states(capsys) == ["enabled"] * 3
    assert read_record(root / "var/lib/vakr").applied_by == inventory_sync.TIMER
    with closing(connect(root / "var/lib/vakr" / METADATA_FILE)) as db:
        actors = db.execute("SELECT DISTINCT actor FROM audit_event").fetchall()
    assert (inventory_sync.TIMER,) in actors


def test_cfg022_a_large_stop_waits_for_a_person(
    auto: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFG-022, E.43 #14: the timer leaves it, the health check warns, and ``apply`` asks first.

    Args:
        auto: Install root.
        capsys: Captures output.
        monkeypatch: Puts a person at the terminal.

    Returns:
        None

    Raises:
        None
    """
    says(auto, 6, (1, 2))
    why = "it would stop 2 of the 6 devices from hirdir that vakr polls: r1, r2"
    code, _, err = run(capsys, "sync", "--unattended")
    assert (code, f"nothing applied: {why}; read `vakr inventory plan`" in err) == (1, True)
    assert (check_source().status, why in check_source().summary) == (Status.WARNING, True)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))  # no terminal: nobody can be asked
    code, out, err = run(capsys, "apply", "--json")
    assert (code, why in err, "run `vakr inventory apply --yes`" in err) == (1, True, True)
    assert "nothing of hirdir's was applied" in json.loads(out)["hirdir"]["error"]
    for answer, applied in (("\n", False), ("n\n", False), ("", False), ("y\n", True)):
        assert states(capsys) == ["enabled"] * 6
        monkeypatch.setattr("sys.stdin", Terminal(answer))
        code, out, err = run(capsys, "apply")
        assert f"vakr: hirdir: {why}\nApply it? [y/N]: " in err
        assert (code, "hirdir: applied" in out) == ((0, True) if applied else (1, False))
    assert states(capsys) == ["disabled"] * 2 + ["enabled"] * 4
    assert check_source().status is Status.OK


def test_cfg022_yes_answers_the_question(auto: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """E.43 #14: ``--yes``; and one device alone never asks.

    Args:
        auto: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    says(auto, 6, (1,))
    assert run(capsys, "sync")[0] == 0
    assert (read_record(auto / "var/lib/vakr").applied_by or "").startswith("cli:")
    says(auto, 6, range(1, 7))
    run(capsys, "pull")
    assert run(capsys, "apply", "--yes")[0] == 0
    assert states(capsys) == ["disabled"] * 6


def test_e43_the_share_is_a_setting(auto: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """E.43: ``inventory.source.auto_stop_percent``.

    Args:
        auto: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    configure(auto, AUTO.format(bundle=auto / "bundle.json") + "auto_stop_percent = 34\n")
    says(auto, 6, (1, 2))
    assert run(capsys, "sync", "--unattended")[0] == 0
    assert states(capsys).count("disabled") == 2


def test_cfg022_a_promotion_and_a_return_need_a_person_again(
    auto: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #14: somebody has to look at the first plan after each of them.

    Args:
        auto: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    state, settings = auto / "var/lib/vakr", (auto / "etc/vakr/config.toml").read_text()
    assert run(capsys, "sync", "--unattended")[0] == 0
    for at, code in (
        ("2020-01-01T00:00:00Z", 0),
        ("2999-01-01T00:00:00Z", 1),
        ("soon", 1),
        ("2020-01-01T00:00:00Z", 0),
        ("2020-01-01T00:00:00", 1),
    ):  # no zone
        append_change(state / ROLE_FILE, {"action": "promote", "at": at})
        assert run(capsys, "sync", "--unattended")[0] == code
    assert "since this node became the primary" in (read_record(state).held or "")
    append_change(state / ROLE_FILE, {"action": "promote", "at": "2020-01-01T00:00:00Z"})
    assert run(capsys, "sync", "--unattended")[0] == 0
    configure(auto, "config_version = 4\n")
    keep_record(state, held="something")
    assert run(capsys, "adopt")[0] == 0
    assert read_record(state).held is None
    configure(auto, settings)
    code, _, err = run(capsys, "sync", "--unattended")
    assert (code, "nobody has applied a plan on this node yet" in err) == (1, True)
    assert read_record(state).applied_from is not None  # an older bundle is still refused


def test_e43_the_timer_does_nothing_on_a_peer_or_without_a_source(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #19: the unit may stay enabled there; a person who runs the command is told.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    peer = ('[node]\nposition = "west"\nrole = "peer"\n'
            'primary_url = "https://east.example.net:8443"\n')  # fmt: skip
    for settings, why in ((AUTO.format(bundle=root / "bundle.json") + peer, "east.example.net"),
                          ("config_version = 4\n", "no inventory source")):  # fmt: skip
        configure(root, settings)
        code, out, err = run(capsys, "sync", "--unattended")
        assert (code, out.startswith("nothing to do: "), err) == (0, True, "")
        assert why in out
        code, _, err = run(capsys, "sync")
        assert (code, why in err) == (1, True)
    assert not (root / "var/lib/vakr/inventory").exists()


def partner(root: Path, ago: timedelta, promoted: timedelta | None, role: str = "primary") -> None:
    """Write what west said last, as the observation puller does.

    Args:
        root: Install root of east.
        ago: How long ago it answered.
        promoted: How long ago it was promoted; ``None`` if it never was.
        role: What it said it is.

    Returns:
        None

    Raises:
        None
    """
    now = datetime.now(UTC)
    write_json(root / "var/lib/vakr" / PARTNER_FILE, {
        "role": role, "position": "west", "seen_at": (now - ago).isoformat(),
        "promoted_at": promoted and (now - promoted).isoformat()})  # fmt: skip


PAIR = '[node]\nposition = "east"\npeer_url = "https://west.example.net:8443"\n'
JUST, HOUR, DAY = timedelta(seconds=20), timedelta(hours=1), timedelta(days=1)


@pytest.mark.parametrize(
    ("ago", "advice"),
    [(JUST, "this node looks like the old primary; run `sudo vakr node demote` here"),
     (30 * DAY, "when it answers again, run `sudo vakr node demote` here; if it is gone for good, "
                "remove node.peer_url here")],
    ids=["west answers", "west is silent"],
)  # fmt: skip
def test_e43_the_timer_does_nothing_on_an_old_primary(
    ago: timedelta, advice: str, auto: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #19: its edits are thrown away, so it adds no device, and both checks say what to do.

    Args:
        ago: When west answered last.
        advice: What a person is to do.
        auto: An install that joined hirdir.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    configure(auto, AUTO.format(bundle=auto / "bundle.json") + PAIR)
    says(auto, 7)
    partner(auto, ago, ago + HOUR)
    code, out, err = run(capsys, "sync", "--unattended")
    assert (code, out.startswith("nothing to do: "), err) == (0, True, "")
    assert advice in out
    assert len(states(capsys)) == 6
    assert (check_source().status, check_source().summary) == (Status.WARNING, OLD_PRIMARY)
    assert advice in check_replication().summary
    # A person may still do it there.
    assert run(capsys, "sync")[0] == 0
    assert len(states(capsys)) == 7


def test_e43_the_timer_goes_on_on_the_new_primary(
    auto: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #19: beside an old primary, a peer, or one that nobody promoted, this node goes on.

    Args:
        auto: An install that joined hirdir.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    configure(auto, AUTO.format(bundle=auto / "bundle.json") + PAIR)
    partner(auto, JUST, HOUR, role="peer")
    says(auto, 7)
    assert (run(capsys, "sync", "--unattended")[0], len(states(capsys))) == (0, 7)
    partner(auto, JUST, None)
    says(auto, 8)
    assert (run(capsys, "sync", "--unattended")[0], len(states(capsys))) == (0, 8)
    partner(auto, JUST, DAY)  # promoted before this node was
    at = (datetime.now(UTC) - HOUR).isoformat()
    append_change(auto / "var/lib/vakr" / ROLE_FILE, {"action": "promote", "at": at})
    says(auto, 9)
    assert run(capsys, "apply")[0] == 0  # a person goes first after a promotion
    says(auto, 10)
    assert (run(capsys, "sync", "--unattended")[0], len(states(capsys))) == (0, 10)


@pytest.mark.parametrize(
    ("why", "said"),
    [(PermissionError(13, "Permission denied", "/etc/vakr/conf.d/50-hirdir.toml"),
      "/etc/vakr/conf.d/50-hirdir.toml: Permission denied"),
     (ConfigError([Issue(Origin("config.toml", 8), "inventry", "unknown key")]),
      "invalid configuration (1 problem(s)): config.toml:8: inventry: unknown key")],
    ids=["only root can read it", "it is broken"],
)  # fmt: skip
def test_e43_a_configuration_that_stopped_the_timer_is_remembered(
    why: Exception, said: str, auto: Path, capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """E.43 #14: the check, where root can read it or it is repaired, gives the reason in one line.

    Args:
        why: What the timer met.
        said: The reason in the record.
        auto: An install that joined hirdir.
        capsys: Captures output.
        monkeypatch: Fails for the timer alone.

    Returns:
        None

    Raises:
        None
    """

    def refused(_: Path) -> None:
        """Fail to read the configuration.

        Args:
            _: The configuration directory.

        Returns:
            None

        Raises:
            Exception: Always.
        """
        raise why

    monkeypatch.setenv("INVOCATION_ID", "run-1")
    with monkeypatch.context() as only:
        only.setattr(inventory_sync, "load_effective_config", refused)
        with suppress(PermissionError):  # no expected failure: the journal has all of it
            assert run(capsys, "sync", "--unattended")[0] == 1
    record = read_record(auto / "var/lib/vakr")
    assert (record.run, record.error) == ("run-1", said)
    found = check_source()
    assert found.status is Status.WARNING
    assert said in found.summary
    assert "\n" not in found.summary


def test_cfg022_what_fails_is_remembered(
    auto: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #14: a pull or an apply that fails changes nothing, and the health check says why.

    Args:
        auto: Install root.
        capsys: Captures output.
        monkeypatch: Makes the writer fail.

    Returns:
        None

    Raises:
        None
    """
    good = (auto / "bundle.json").read_bytes()
    (auto / "bundle.json").write_bytes(b"{")
    code, _, err = run(capsys, "sync", "--unattended")
    assert (code, "vakr: the pull failed: " in err) == (1, True)
    assert "the last pull from hirdir failed" in check_source().summary
    (auto / "bundle.json").write_bytes(good)

    def fail(*_: object) -> None:
        """Fail as a locked database does.

        Args:
            *_: Ignored.

        Returns:
            None

        Raises:
            StorageError: Always.
        """
        raise StorageError("the database is locked", retryable=True)

    with monkeypatch.context() as patched:
        patched.setattr(inventory_sync, "apply_kept", fail)
        assert run(capsys, "sync", "--unattended")[0] == 4
    assert "nothing: the apply failed: the database is locked" in check_source().summary
    assert run(capsys, "sync", "--unattended")[0] == 0
    assert check_source().status is Status.OK


def test_e43_apply_says_when_a_pull_came_after_the_plan(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.43 #14: the timer may pull while a person reads; the question and the answer say so.

    Args:
        root: Install root.
        capsys: Captures output.
        monkeypatch: Puts a person at the terminal.

    Returns:
        None

    Raises:
        None
    """
    before_hirdir(root, capsys, FILE)
    write_inventory(root / "etc/vakr", EDITED)
    says(root, 6)
    run(capsys, "pull")
    assert "note:" not in run(capsys, "apply", "--dev")[1]  # nobody planned anything
    run(capsys, "plan", "--dev")
    assert "note:" not in run(capsys, "apply", "--dev")[1]
    says(root, 6, (1, 2), generated_at="2026-12-13T12:30:00Z")
    run(capsys, "pull")
    newer = "this bundle is newer than the one that you planned last, of 2026-12-13 07:00:00 EST"
    monkeypatch.setattr("sys.stdin", Terminal("y\n"))
    code, out, err = run(capsys, "apply", "--dev")
    assert (code, f"note: {newer}" in out, f"vakr: hirdir: {newer}" in err) == (0, True, True)


def test_e43_the_record_takes_only_moments_and_texts(tmp_path: Path) -> None:
    """E.43: a record that was damaged by hand never stops a command.

    Args:
        tmp_path: A state directory.

    Returns:
        None

    Raises:
        None
    """
    (tmp_path / kept.FOLDER).mkdir()
    record = tmp_path / kept.FOLDER / kept.RECORD_FILE
    record.write_text(json.dumps({
        "held": 7, "planned_from": "soon", "applied_at": "2026-12-13", "reported_at": 5,
        "report_error": [], "refused": "two", "refused_first": ["r1: no", 2, *"abcdef"],
    }))  # fmt: skip
    found = read_record(tmp_path)
    assert (found.held, found.planned_from, found.applied_at) == (None, None, None)
    assert (found.reported_at, found.report_error, found.refused) == (None, None, 0)
    assert found.refused_first == ("r1: no", "a", "b", "c", "d")
    assert keep_record(tmp_path, held="x" * 900).held == "x" * 500
    assert keep_record(tmp_path, report_error="x" * 900).report_error == "x" * 500
    record.write_text(json.dumps({"refused": -3, "waiting": -1, "run": 5}))
    found = read_record(tmp_path)
    assert (found.refused, found.waiting, found.run) == (0, 0, None)
