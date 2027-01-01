"""Read what one node knows, inside its container (MPOS-T01, T02, T04 to T07).

The harness runs this with the package's own interpreter,
``/opt/vakr/venv/bin/python /mpos/probe.py WHAT``, so it needs nothing the
package does not ship. Each command prints tab-separated lines for the
shell to compare:

- ``status``: per device, ``name bucket label positions``, where
  ``positions`` is ``position=label`` pairs joined by ``;``
  (``vakr status --json``);
- ``latency NAME``: per position in the device's last hour of latency
  history, ``position collector median_ms points`` (the API over the
  socket). Medians are of the probe medians, so each position's own
  series is summarised alone (MPOS-008);
- ``figures NAME``: whose figures the page of a device shows, and how many of its
  interfaces have a rate, ``position interfaces`` (MPOS-T07);
- ``rows``: per observation family and collector, ``family collector rows
  distinct``, over every partition and the staging tables of
  ``telemetry.db`` in one read transaction (MPOS-T02's counts and
  duplicate UUIDs);
- ``digest``: the replicated metadata's digest, as the replication state
  answers it (MPOS-T05's convergence), run as the ``vakr`` user;
- ``tiers``: per interest class, ``interest interfaces`` (MPOS-T06),
  ``port NAME``: the first interface of a device, by name,
  ``rates NAME PORT``: that interface's ``down_bps up_bps``, and
  ``state NAME``: a device's admin state, the one that counts, which every release stores.

Dependencies:
    json, sqlite3, statistics, subprocess, uuid: Standard library.
    vakr.client.transport: ``get`` over ``/run/vakr/api.sock``.
    vakr.adapters.sqlite.metadata: The replica's digest.

Safety:
    Read-only: the databases are opened with ``mode=ro``, or only read
    through the metadata store, and the API calls are GETs. Nothing
    printed carries a credential.

Example:
    $ /opt/vakr/venv/bin/python /mpos/probe.py status
"""

import json
import sqlite3
import statistics
import subprocess
import sys
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from vakr.client.transport import get

SOCKET = "/run/vakr/api.sock"
TELEMETRY = "/var/lib/vakr/telemetry.db"
METADATA = "/var/lib/vakr/metadata.db"
FAMILIES = ("obs_icmp", "obs_poll", "obs_snmp", "obs_iface")
QUERIES = {
    "tiers": "SELECT interest, count(*) FROM interface GROUP BY 1 ORDER BY 1",
    "port": "SELECT min(i.if_name) FROM interface i JOIN device d ON d.id = i.device_id "
            "WHERE d.name = ?",
    "rates": "SELECT i.down_bps, i.up_bps FROM interface i JOIN device d ON d.id = i.device_id "
             "WHERE d.name = ? AND i.if_name = ?",
    "state": "SELECT admin_state FROM device WHERE name = ?",  # what counts, in every release
}  # fmt: skip
"""What MPOS-T06 reads of ``metadata.db``: plain SQL, which both releases answer."""


def status_rows() -> list[dict[str, Any]]:
    """Return the device rows of ``vakr status --json``.

    Args:
        None

    Returns:
        list[dict[str, Any]]: One object per device, as JSON parsed it.

    Raises:
        ValueError: If the output is not the status document.
    """
    argv = ["/usr/bin/vakr", "status", "--json", "--limit", "500"]  # 101 devices, 100 a page
    done = subprocess.run(argv, capture_output=True, text=True, check=False)  # noqa: S603
    return json.loads(done.stdout)["devices"]


def print_status() -> int:
    """Print one line per device: name, bucket, label, and each position's label.

    Args:
        None

    Returns:
        int: 0.

    Raises:
        ValueError: As ``status_rows``.
    """
    for row in status_rows():
        status = row["status"]
        positions = ";".join(f"{p['position']}={p['status']['label']}" for p in row["positions"])
        print(f"{row['name']}\t{status['bucket']}\t{status['label']}\t{positions}")
    return 0


def print_latency(name: str) -> int:
    """Print each position's median round-trip time for one device over the last hour.

    Args:
        name: Device display name.

    Returns:
        int: 0, or 1 when the device or its history cannot be read.

    Raises:
        None
    """
    ids = [r["device_id"] for r in status_rows() if r["name"] == name]
    if not ids:
        print(f"probe: no device {name}", file=sys.stderr)
        return 1
    answer = get(SOCKET, f"/api/v1/devices/{ids[0]}/history/reachability?range=1h")
    if answer.status != 200:
        print(f"probe: history answered HTTP {answer.status}", file=sys.stderr)
        return 1
    for position in json.loads(answer.body)["positions"]:
        medians = [p["median_us"] for p in position["probes"] if p["median_us"] is not None]
        ms = f"{statistics.median(medians) / 1000:.1f}" if medians else "none"
        print(f"{position['position']}\t{position['collector_id']}\t{ms}\t{len(medians)}")
    return 0


def print_figures(name: str) -> int:
    """Print whose figures a device's page shows, and how many interfaces have a rate (MPOS-T07).

    Args:
        name: Device display name.

    Returns:
        int: 0, or 1 when the device cannot be read.

    Raises:
        None
    """
    ids = [r["device_id"] for r in status_rows() if r["name"] == name]
    answer = get(SOCKET, f"/api/v1/devices/{ids[0]}") if ids else None
    if answer is None or answer.status != 200:
        print(f"probe: cannot read the device {name}", file=sys.stderr)
        return 1
    page = json.loads(answer.body)
    measured = [i for i in page["interfaces"] if i["in_rate"]["value"] is not None]
    print(f"{page['row']['collector']['text']}\t{len(measured)}")
    return 0


def family_counts(db: sqlite3.Connection, family: str) -> list[tuple[int, int, int]]:
    """Count rows and distinct observation UUIDs per collector in one family.

    Args:
        db: The read-only connection, inside a transaction.
        family: Such as ``obs_poll``.

    Returns:
        list[tuple[int, int, int]]: Collector key, rows, and distinct UUIDs.

    Raises:
        sqlite3.Error: If a table cannot be read.
    """
    found = db.execute("SELECT table_name FROM partition_catalog WHERE family = ?", (family,))
    # Table names come from the database's own catalog and FAMILIES, never from input.
    tables = [t for (t,) in found] + [f"{family}_hot"]
    union = " UNION ALL ".join(f"SELECT collector_key, observation_uuid FROM {t}" for t in tables)  # noqa: S608
    sql = "SELECT collector_key, count(*), count(DISTINCT observation_uuid) FROM ("
    return db.execute(sql + union + ") GROUP BY collector_key").fetchall()


def print_rows() -> int:
    """Print row and distinct-UUID counts per family and collector.

    Args:
        None

    Returns:
        int: 0.

    Raises:
        sqlite3.Error: If the database cannot be read.
    """
    db = sqlite3.connect(f"file:{TELEMETRY}?mode=ro", uri=True)
    try:
        db.execute("BEGIN")
        keys = dict(db.execute("SELECT collector_key, collector_uuid FROM dict_collector"))
        for family in FAMILIES:
            for key, rows, distinct in family_counts(db, family):
                print(f"{family}\t{uuid.UUID(bytes=keys[key])}\t{rows}\t{distinct}")
    finally:
        db.close()
    return 0


def print_digest() -> int:
    """Print the digest of the node's replicated metadata, as a partner would see it (MPOS-T05).

    Run it as the ``vakr`` user (``runuser -u vakr``), so opening the store
    leaves no root-owned journal file behind.

    Args:
        None

    Returns:
        int: 0.

    Raises:
        StorageError: If the database cannot be read.
    """
    from vakr.adapters.sqlite.metadata import SqliteMetadataStore, sqlite_uow_factory

    store = SqliteMetadataStore(Path(METADATA))
    try:
        with sqlite_uow_factory(store)() as uow:
            sqlite_uow: Any = uow  # the SQLite unit of work offers ``replica``
            print(sqlite_uow.replica.state().digest)
    finally:
        store.close()
    return 0


def print_metadata(query: str, *values: str) -> int:
    """Print the rows of one query on ``metadata.db``, whatever release wrote it (MPOS-T06).

    Args:
        query: The query.
        *values: Its bound values.

    Returns:
        int: 0.

    Raises:
        sqlite3.Error: If the database cannot be read.
    """
    db = sqlite3.connect(f"file:{METADATA}?mode=ro", uri=True)
    try:
        for row in db.execute(query, values):
            print("\t".join(str(value) for value in row))
    finally:
        db.close()
    return 0


def main(argv: Sequence[str]) -> int:
    """Run one probe command.

    Args:
        argv: ``status``, ``latency NAME``, ``figures NAME``, ``rows``, ``digest``, ``tiers``,
            ``port NAME``, ``rates NAME PORT``, or ``state NAME``.

    Returns:
        int: The command's status; 2 for a usage error.

    Raises:
        None
    """
    match list(argv):
        case ["status"]:
            return print_status()
        case ["latency" | "figures" as what, name]:
            return print_latency(name) if what == "latency" else print_figures(name)
        case ["rows"]:
            return print_rows()
        case ["digest"]:
            return print_digest()
        case ["tiers" | "port" | "rates" | "state" as what, *values]:
            return print_metadata(QUERIES[what], *values)
    print("usage: probe.py status | latency NAME | figures NAME | rows | digest | tiers"
          " | port NAME | rates NAME PORT | state NAME", file=sys.stderr)  # fmt: skip
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
