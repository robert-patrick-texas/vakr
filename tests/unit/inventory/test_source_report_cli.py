"""``vakr inventory report``, the report of ``sync``, and the health check (CFG-023, E.43).

Runs the real commands on a relocated install with SQLite databases, against
``FakeHirdir`` over HTTPS.

Dependencies:
    pytest; tests.unit.inventory.source_cli_kit, source_hirdir.

Example:
    $ uv run pytest tests/unit/inventory/test_source_report_cli.py
"""

import errno
import json
from contextlib import closing
from datetime import UTC, datetime
from functools import partial, partialmethod
from pathlib import Path
from sqlite3 import connect
from uuid import UUID, uuid4

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.source_bundles import raw
from tests.unit.inventory.source_cli_kit import configure, run
from tests.unit.inventory.source_hirdir import FakeHirdir
from tests.unit.inventory.source_small import H, device, doc, tomb
from tests.unit.inventory.test_source_sync import says
from tests.unit.lifecycle.helpers import HttpsServer, Pki, Route
from tests.unit.query import query_testkit
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetryStore,
    sqlite_telemetry_factory,
    telemetry_migrations,
)
from vakr.app.collector.identity import FORMAT
from vakr.cli import inventory_report
from vakr.config.loader import load_effective_config
from vakr.credentials.provider import FileCredentialProvider
from vakr.domain.enums import IcmpState
from vakr.health import source_check
from vakr.health.model import Status
from vakr.health.source_check import check_source, timer_problem
from vakr.inventory.reads import all_devices
from vakr.inventory.source import exchange, kept
from vakr.inventory.source.kept import read_record
from vakr.inventory.source.report import ReportFile
from vakr.inventory.source.report_text import report_lines
from vakr.inventory.source.send import Delivered, Taken
from vakr.lifecycle.update.units import Unit
from vakr.query.settings import QueryLimits, zone_from_config
from vakr.query.text import display_zone, shown
from vakr.replication.role_record import PARTNER_FILE, write_json
from vakr.service.units import INVENTORY_SERVICE, INVENTORY_TIMER

SETTINGS = """config_version = 5
[security]
allowed_target_cidrs = ["192.0.2.0/24"]
[inventory.source]
kind = "hirdir"
bundle = "{bundle}"
address = "{address}"
report_token = "hirdir-report"
"""
TOKEN = "hir_MARK-TOKEN-0123456789"  # noqa: S105  # a marker, to be looked for


@pytest.fixture
def hirdir(root: Path, https_server: HttpsServer, pki: Pki, monkeypatch: pytest.MonkeyPatch,
           capsys: pytest.CaptureFixture[str]) -> FakeHirdir:  # fmt: skip
    """Join three devices from hirdir, poll two of them, and answer the report.

    Args:
        root: Install root.
        https_server: The server.
        pki: Its CA, which the install trusts.
        monkeypatch: Accepts the credentials file of a test, and never waits.
        capsys: Captures output.

    Returns:
        FakeHirdir: hirdir. r1 is up, r2 is down, and r3 was never polled.

    Raises:
        None
    """
    trusted = root / "etc/vakr/tls/ca.d"
    trusted.mkdir(parents=True)
    (trusted / "test.pem").write_bytes(pki.ca.cert_path.read_bytes())
    with (root / "etc/vakr/secrets/credentials.toml").open("a") as handle:
        handle.write(f'[secrets]\nhirdir-report = "{TOKEN}"\n')
    monkeypatch.setattr(inventory_report, "FileCredentialProvider",
                        partial(FileCredentialProvider, development=True))  # fmt: skip
    monkeypatch.setattr(exchange, "POLL_S", 0.0)
    configure(root, SETTINGS.format(bundle=root / "bundle.json", address=https_server.base))
    says(root, 3)
    assert (run(capsys, "pull")[0], run(capsys, "apply")[0]) == (0, 0)
    with closing(connect(root / "var/lib/vakr" / METADATA_FILE)) as db, db:
        db.execute("UPDATE device SET created_at = created_at - 3600000000, "
                   "updated_at = updated_at - 3600000000")  # fmt: skip
    polled(root, monkeypatch, r1=IcmpState.REACHABLE, r2=IcmpState.UNREACHABLE)
    return FakeHirdir(https_server)


def polled(root: Path, monkeypatch: pytest.MonkeyPatch, **states: IcmpState) -> None:
    """Write one poll of each device a few seconds ago.

    Args:
        root: Install root.
        monkeypatch: Sets the time of the kit.
        **states: What a ping says, by the device's name.

    Returns:
        None

    Raises:
        None
    """
    state_dir = root / "var/lib/vakr"
    telemetry_migrations(state_dir / TELEMETRY_FILE).migrate()
    meta = SqliteMetadataStore(state_dir / METADATA_FILE)
    tele = SqliteTelemetryStore(state_dir / TELEMETRY_FILE)
    monkeypatch.setattr(query_testkit, "NOW", datetime.now(UTC))
    fleet = query_testkit.Fleet(())
    fleet.uow, fleet.telemetry = sqlite_uow_factory(meta), sqlite_telemetry_factory(tele)
    fleet.collectors["east"] = fleet.add("collectors", samples.collector("east"))
    with fleet.uow() as uow:
        devices = {device.name: device for device in all_devices(uow)}
    for name, icmp in states.items():
        fleet.poll(devices[name], icmp=icmp, snmp=None, ago=5)
    meta.close()
    tele.close()


def _full_disk(path: Path, _: bytes) -> None:
    """Fail as a write to a full disk does.

    Args:
        path: The file.
        _: What was to be written.

    Returns:
        None

    Raises:
        OSError: Always.
    """
    raise OSError(errno.ENOSPC, "No space left on device", str(path))


def statuses(hirdir: FakeHirdir) -> list[str | None]:
    """Return the statuses of the last file.

    Args:
        hirdir: The server.

    Returns:
        list[str | None]: Row by row.

    Raises:
        None
    """
    assert hirdir.wrong == []
    return [row.get("observed_status") for row in hirdir.files[-1]["records"]]


def test_meta023_the_report_is_sent_and_remembered(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str]
) -> None:
    """META-023: the command, its record, and the health check before and after it.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    found = check_source()
    assert (found.status, "nothing reported to hirdir yet" in found.summary) == (
        Status.WARNING, True)  # fmt: skip
    code, out, err = run(capsys, "report")
    assert (code, err) == (0, "")
    assert out == "reported 3 device(s) to hirdir: 1 online, 1 unreachable, 1 no status\n"
    assert statuses(hirdir) == ["online", "unreachable", None]
    found = check_source()
    assert (found.status, ", reported 3 device(s) 20" in found.summary) == (Status.OK, True)
    for path in (root / "var/lib/vakr/inventory").iterdir():
        assert TOKEN not in path.read_text()
    code, out, _ = run(capsys, "report", "--json")
    assert (code, json.loads(out)) == (0, {
        "sent": True, "error": None, "unread": None,
        "devices": {"online": 1, "unreachable": 1, "no status": 1},
        "refused": 0, "refused_first": [], "changed_meanwhile": 0, "marked_not_reported": 0,
    })  # fmt: skip


def test_meta023_a_dry_run_sends_nothing(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str]
) -> None:
    """The rows as vakr would send them, also before a token for the report is set.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    text = (root / "etc/vakr/config.toml").read_text()
    configure(root, text.replace('report_token = "hirdir-report"\n', ""))
    code, out, err = run(capsys, "report", "--dry-run")
    assert (code, err) == (0, "")
    lines = out.splitlines()
    assert lines[0] == "the report would have 3 device(s); nothing was sent"
    assert lines[1].startswith("  r1: online, seen 20")
    assert lines[1][-3:] in ("EST", "EDT")  # the master time zone (TIME-002)
    assert lines[3] == "  r3: no status"
    code, out, _ = run(capsys, "report", "--dry-run", "--json")
    (file,) = json.loads(out)["files"]
    assert json.loads(out)["differences"] == []  # no catalog, so nothing to compare (E.49 #6)
    assert [row["hid"] for row in file["records"]] == [H(1), H(2), H(3)]
    assert (hirdir.files, read_record(root / "var/lib/vakr").reported_at) == ([], None)
    code, _, err = run(capsys, "report")
    assert (code, "name its token in inventory.source.report_token" in err) == (1, True)


def test_e43_refused_rows_are_named_by_the_health_check(
    hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #32: the report is sent, so the command succeeds, and the health check warns.

    Args:
        hirdir: The server.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    hirdir.refused, hirdir.fields = {H(2): "it is retired here"}, {"stale": 1}
    code, out, _ = run(capsys, "report")
    assert code == 0
    assert out.splitlines()[1:] == [
        "hirdir did not take 1 of them:", "  r2: it is retired here",
        "1 changed in hirdir meanwhile; the next report has them again"]  # fmt: skip
    found = check_source()
    assert found.status is Status.WARNING
    assert found.summary == (
        "hirdir did not take 1 device(s) of the last report: r2: it is retired here; run `vakr "
        "inventory pull` and `report`, or correct them in hirdir")  # fmt: skip
    hirdir.refused, hirdir.fields = {}, {"not_reported": 4}
    out = run(capsys, "report")[1]
    assert out.endswith("hirdir marks 4 device(s) as no longer reported by vakr\n")
    assert check_source().status is Status.OK


def test_meta023_sync_reports_last(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43: also in ``review``, also when a plan waits, and also when the pull or apply failed.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, out, err = run(capsys, "sync", "--unattended")
    assert (code, err, len(hirdir.files)) == (0, "", 1)
    assert out.endswith("reported 3 device(s) to hirdir: 1 online, 1 unreachable, 1 no status\n")
    text = (root / "etc/vakr/config.toml").read_text()
    configure(root, text + 'apply = "auto"\n')
    says(root, 3, (1, 2))  # two of three would stop: the plan waits for a person
    code, out, err = run(capsys, "sync", "--unattended")
    assert (code, "nothing applied: it would stop 2 of the 3" in err) == (1, True)
    assert (len(hirdir.files), [r["hid"] for r in hirdir.files[-1]["records"]]) == (2, [H(3)])
    (root / "bundle.json").write_text("cut off")
    code, out, err = run(capsys, "sync", "--unattended")
    assert (code, out.startswith("reported 1 device(s)"), "the pull failed" in err) == (
        1, True, True)  # fmt: skip
    assert len(hirdir.files) == 3
    hirdir.instead = {"preview": [Route(403)]}
    err = run(capsys, "sync", "--unattended")[2]
    assert err.index("the pull failed") < err.index("the report failed")


def test_e43_new_hardware_is_not_called_down_for_the_old(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #31: one run applies a replacement and reports. Nobody has polled the new one yet.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    text = (root / "etc/vakr/config.toml").read_text()
    configure(root, text + 'apply = "auto"\n')
    rows = [device(1, "r1", "192.0.2.1"), device(9, "r2", "192.0.2.77", replaces=[2])]
    ended = [tomb("device", 2, "replaced", by=9)]
    (root / "bundle.json").write_bytes(raw(doc(devices=rows, tombstones=ended)))
    code, out, _ = run(capsys, "sync", "--unattended")
    assert (code, "hid: " in out) == (0, True)
    assert hirdir.files[-1]["records"][1] == {
        "hid": H(9), "external_id": hirdir.files[-1]["records"][1]["external_id"]}  # fmt: skip
    assert statuses(hirdir) == ["online", None]


def test_e43_beside_a_second_primary_only_this_nodes_readings_count(
    hirdir: FakeHirdir, root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.43 #31: the other one may still poll the old address, so it can't call a device down.

    Args:
        hirdir: hirdir.
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    state = root / "var/lib/vakr"
    with (root / "etc/vakr/config.toml").open("a") as handle:
        handle.write('[node]\nposition = "west"\npeer_url = "https://east.example.net:8443"\n')
    with closing(connect(state / METADATA_FILE)) as db:
        (east,) = db.execute("SELECT id FROM collector WHERE name = 'east'").fetchone()
    mine = state / "collector/identity.json"
    mine.parent.mkdir()

    def own(collector: UUID) -> None:
        """Say which collector is this node's.

        Args:
            collector: Its ID.

        Returns:
            None

        Raises:
            None
        """
        mine.write_text(json.dumps({"format": FORMAT, "version": 1, "name": "x",
                                    "collector_id": str(collector)}))  # fmt: skip

    own(uuid4())
    assert run(capsys, "report")[0] == 0
    assert statuses(hirdir) == ["online", "unreachable", None]  # one primary: every position
    write_json(state / PARTNER_FILE, {"role": "primary", "position": "east",
                                      "seen_at": datetime.now(UTC).isoformat()})  # fmt: skip
    assert run(capsys, "report")[0] == 0
    assert statuses(hirdir) == [None, None, None]  # what east saw doesn't count
    own(UUID(bytes=east))
    assert run(capsys, "report")[0] == 0
    assert statuses(hirdir) == ["online", "unreachable", None]
    mine.unlink()
    assert run(capsys, "report")[0] == 0
    assert statuses(hirdir) == [None, None, None]  # no collector ran here yet
    mine.write_text("{}")
    code, _, err = run(capsys, "report")
    assert (code, "this node's collector is unknown" in err) == (4, True)


def test_meta023_unreadable_telemetry_is_said(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each device is confirmed, and the command says why none has a status.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    (root / "var/lib/vakr" / TELEMETRY_FILE).write_bytes(b"not a database" * 100)
    why = "no device has a status, because of vakr's own storage: telemetry"
    for option in ((), ("--dry-run",)):
        code, out, _ = run(capsys, "report", *option)
        assert (code, out.splitlines()[1].startswith(why)) == (0, True), out
    assert statuses(hirdir) == [None] * 3


def test_meta023_sync_without_a_report(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str], https_server: HttpsServer
) -> None:
    """Without a token for it, nothing is sent and nothing is said.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.
        https_server: Its log.

    Returns:
        None

    Raises:
        None
    """
    hirdir.instead = {"preview": [Route(500)]}
    run(capsys, "report")
    assert check_source().status is Status.WARNING
    text = (root / "etc/vakr/config.toml").read_text()
    configure(root, text.replace('report_token = "hirdir-report"\n', ""))
    asked = len(https_server.requests)
    code, out, _ = run(capsys, "sync")
    assert (code, "report" in out, len(https_server.requests)) == (0, False, asked)
    assert check_source().status is Status.OK  # an old failure of a report doesn't count


def test_meta023_a_failed_report_is_remembered(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The command and the hourly run end with 1, and the health check says why until one works.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.
        monkeypatch: Breaks vakr itself.

    Returns:
        None

    Raises:
        None
    """
    state_dir = root / "var/lib/vakr"
    run(capsys, "report")
    good = read_record(state_dir).reported_at
    hirdir.instead = {"preview": [Route(403), Route(403)]}
    why = "hirdir does not let this account import (403): it needs the Inventory role"
    code, out, err = run(capsys, "report", "--json")
    assert (code, json.loads(out)["error"], err) == (1, why, f"vakr: the report failed: {why}\n")
    code, out, err = run(capsys, "sync", "--unattended")
    assert (code, out.startswith("hirdir 0.9.23"), why in err) == (1, True, True)
    assert (read_record(state_dir).reported_at, read_record(state_dir).report_error) == (good, why)
    since = shown(good, display_zone(zone_from_config(load_effective_config(root / "etc/vakr"))))
    assert f"the last report to hirdir failed: {why} (last good one: {since})" in \
        check_source().summary  # fmt: skip

    def breaks(*_: object) -> None:
        """Fail as a fault in vakr would.

        Args:
            *_: Ignored.

        Returns:
            None

        Raises:
            RuntimeError: Always.
        """
        raise RuntimeError("no such luck")

    monkeypatch.setattr(inventory_report, "report_files", breaks)
    with pytest.raises(RuntimeError):
        run(capsys, "sync", "--unattended")
    assert "an error in vakr (RuntimeError)" in (read_record(state_dir).report_error or "")


def test_meta023_a_report_that_cannot_start(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str], https_server: HttpsServer
) -> None:
    """Each reason is plain, and nothing is sent.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.
        https_server: Its log.

    Returns:
        None

    Raises:
        None
    """
    good = (root / "etc/vakr/config.toml").read_text()
    peer = ('[node]\nposition = "west"\nrole = "peer"\n'
            'primary_url = "https://east.example.net:8443"\n')  # fmt: skip
    address = f'address = "{https_server.base}"\n'
    for text, why in (
        (good + peer, "east.example.net"), ("config_version = 5\n", "no inventory source"),
        (good.replace(address, ""), "inventory.source.address: say where the report goes"),
        (good.replace('"hirdir-report"', '"nope"'), "no entry named 'nope'"),
    ):  # fmt: skip
        configure(root, text)
        code, _, err = run(capsys, "report")
        assert (code, why in err) == (1, True), err
    configure(root, good)
    bundle = root / "var/lib/vakr/inventory/hirdir.json"
    bundle.rename(bundle.with_suffix(".old"))
    assert "no bundle yet" in run(capsys, "report")[2]
    assert "no bundle yet" in run(capsys, "report", "--dry-run")[2]
    bundle.with_suffix(".old").rename(bundle)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(QueryLimits, "__init__", partialmethod(QueryLimits.__init__, max_devices=2))
        code, _, err = run(capsys, "report")
    assert (code, "vakr holds more than 2 devices" in err, "retire those" in err) == (1, True, True)
    (root / "etc/vakr/tls/ca.d/test.pem").write_text("no certificate")
    assert "vakr: the report failed: " in run(capsys, "report")[2]
    (root / "var/lib/vakr" / METADATA_FILE).unlink()
    assert run(capsys, "report")[0] == 4
    code, _, err = run(capsys, "sync", "--unattended")
    assert (code, "the report failed:\nvakr: metadata database unavailable" in err) == (4, True)
    assert (https_server.requests, hirdir.files) == ([], [])


def test_meta023_a_record_that_cannot_be_written(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The report is sent all the same. Where the hourly run fails, the health check tells.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.
        monkeypatch: Answers for systemd.

    Returns:
        None

    Raises:
        None
    """
    run(capsys, "report")
    on = Unit("active", "enabled", "success", "0")
    ended = Unit("failed", "static", "exit-code", "1", run="run-1")
    units = {INVENTORY_TIMER: on, INVENTORY_SERVICE: ended}
    monkeypatch.setattr(source_check, "ask_systemd", lambda _: units)
    monkeypatch.setenv("INVOCATION_ID", "run-1")
    folder = root / "var/lib/vakr/inventory"
    with pytest.MonkeyPatch.context() as full:
        full.setattr(kept, "write_whole", _full_disk)
        assert run(capsys, "report")[0] == 0
        assert run(capsys, "sync", "--unattended")[0] == 1
    assert len(hirdir.files) == 3
    found = check_source()
    assert found.status is Status.WARNING
    assert (f"the hourly run failed (exit code 1), and could not write down why: the vakr user "
            f"must be able to write in {folder}") in found.summary  # fmt: skip
    (root / "bundle.json").write_text("cut off")
    assert run(capsys, "sync", "--unattended")[0] == 1
    assert read_record(root / "var/lib/vakr").run == "run-1"
    says(root, 3)
    run(capsys, "pull")  # by hand: the reason of that run is known, and settled now
    assert check_source().status is Status.OK


def test_meta023_nothing_to_report_is_no_failure(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str]
) -> None:
    """A vakr that has no device of hirdir's yet sends nothing, and the health check is content.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    says(root, 0)
    run(capsys, "pull")
    code, out, _ = run(capsys, "report")
    nothing = "nothing to report: vakr has no device that the last bundle gives it\n"
    assert (code, out) == (0, nothing)
    assert run(capsys, "report", "--dry-run")[1] == nothing
    found = check_source()
    assert (hirdir.files, found.status, "reported 0 device(s)" in found.summary) == (
        [], Status.OK, True)  # fmt: skip


def test_e43_a_hirdir_that_is_down_is_named_once(
    root: Path, hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str]
) -> None:
    """The pull and the report fail for one reason: the health check says it once.

    Args:
        root: Install root.
        hirdir: The server.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    assert hirdir.files == []
    text = SETTINGS.format(bundle="https://127.0.0.1:9/bundle", address="https://127.0.0.1:9")
    configure(root, text + 'token = "hirdir-report"\n')
    record = read_record(root / "var/lib/vakr")
    down = "tcp: cannot connect"
    both = source_check.SourceRecord(pulled_at=record.pulled_at, error=down, report_error=down)
    assert source_check.judge(both, reports=True).summary.count(down) == 1
    other = source_check.SourceRecord(pulled_at=record.pulled_at, error=down, report_error="no")
    assert "; the last report to hirdir failed: no" in source_check.judge(
        other, reports=True).summary  # fmt: skip
    assert run(capsys, "report")[0] == 1


def test_e43_one_file_failed_and_the_other_was_refused_in_part(
    hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str], root: Path
) -> None:
    """Both are kept, and the health check names both.

    Args:
        hirdir: The server.
        capsys: Captures output.
        root: Install root.

    Returns:
        None

    Raises:
        None
    """
    rows = [device(1, "r1", "192.0.2.1"), device(2, "r2", "192.0.2.2", form="stack")]
    (root / "bundle.json").write_bytes(raw(doc(devices=rows)))
    run(capsys, "pull")
    hirdir.instead, hirdir.refused = {"preview": [Route(500)]}, {H(2): "no"}
    code, out, err = run(capsys, "report")
    assert (code, err) == (1, "vakr: the report failed: items: hirdir answered 500\n")
    assert out.splitlines() == ["reported 1 device(s) to hirdir, and not the others",
                                "hirdir did not take 1 of them:", "  r2: no"]  # fmt: skip
    assert "items: hirdir answered 500 (last good one: never); hirdir did not take 1 device(s)" in \
        check_source().summary  # fmt: skip


def test_e43_more_than_five_refused_rows() -> None:
    """The command and the health check name five, and say how many more there are.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    first = tuple(f"r{n}: no" for n in range(5))
    said = report_lines(Delivered((ReportFile("items", ()),), (Taken(9, 7, first),), "x"))
    assert said[-2:] == ["  r4: no", "  and 2 more"]
    at = "2026-12-13T12:00:00Z"
    record = source_check.SourceRecord(pulled_at=at, reported_at=at, refused=7, refused_first=first)
    assert "r4: no; and 2 more; run `vakr" in source_check.judge(record, reports=True).summary


def test_e43_a_report_needs_the_timer(
    hirdir: FakeHirdir, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The health check warns where a report is set up and nothing runs every hour.

    Args:
        hirdir: The server.
        capsys: Captures output.
        monkeypatch: Answers for systemd.

    Returns:
        None

    Raises:
        None
    """
    off = Unit("inactive", "disabled", "success", "0")
    units = {INVENTORY_TIMER: off, INVENTORY_SERVICE: off}
    monkeypatch.setattr(source_check, "ask_systemd", lambda _: units)
    run(capsys, "report")
    said = check_source().summary
    assert (len(hirdir.files), said) == (1, timer_problem(auto=False, reports=True))
    assert said.startswith("inventory.source.report_token is set, but vakr-inventory.timer is off")
    assert timer_problem(auto=False, reports=False) is None
