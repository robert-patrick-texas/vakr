"""Read what a vakr node knows, for the system test with hirdir (CFG-025).

The harness runs it in the node with the package's own interpreter,
``/opt/vakr/venv/bin/python /lab/node.py WHAT``:

- ``get NAME FIELD...``: columns of a device in ``metadata.db``, by its name;
  ``site`` is the name of its site;
- ``circuits NAME``: the interfaces of a device that have a circuit, each
  ``ifname ID down up key``, with the rates in Mb/s;
- ``gap ID SINCE``: the longest time since a Unix time, in seconds, that this
  node's own collector did not poll a device;
- ``polled ID SINCE``: what this node's own collector did with a device since a
  Unix time, ``ping marked snmp counters``: its polls that carry ``PING``, those
  of them that also carry ``MAINTENANCE``, the SNMP records that sent a request,
  and the interface records with a counter (E.45 #1).

Dependencies:
    vakr.adapters.sqlite.telemetry.vocab: The code of a poll that ran.
    vakr.domain.quality: The flags of a Ping poll and of the Maintenance mark.

Safety:
    Read-only.

Example:
    $ /opt/vakr/venv/bin/python /lab/node.py get lab-rtr-01 hid
"""

import itertools
import socket
import sqlite3
import sys
import time
import uuid
from collections.abc import Sequence
from contextlib import closing
from typing import Any

from vakr.adapters.sqlite.telemetry.vocab import code_of
from vakr.domain.enums import PollExecution
from vakr.domain.quality import Quality

TELEMETRY = "/var/lib/vakr/telemetry.db"
METADATA = "/var/lib/vakr/metadata.db"
CIRCUITS = """
    SELECT i.if_name, i.carrier_circuit_id, i.down_bps, i.up_bps, i.circuit_hid
    FROM interface i JOIN device d ON d.id = i.device_id
    WHERE d.name = ? AND i.carrier_circuit_id IS NOT NULL ORDER BY i.if_name"""


def rows(path: str, query: str, *values: Any) -> list[sqlite3.Row]:
    """Run one query on a database.

    Args:
        path: The database.
        query: The query.
        *values: Its bound values.

    Returns:
        list[sqlite3.Row]: The rows.

    Raises:
        sqlite3.Error: If it can't be read.
    """
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(query, values).fetchall()


def device(name: str) -> sqlite3.Row | None:
    """Find a device by its name.

    Args:
        name: The name, also of a retired device.

    Returns:
        sqlite3.Row | None: Its row of ``device``, with the name of its site as ``site``.

    Raises:
        sqlite3.Error: If the metadata can't be read.
    """
    found = rows(METADATA, """
        SELECT device.*, site.name AS site FROM device LEFT JOIN site ON site.id = device.site_id
        WHERE device.name = ?""", name)  # fmt: skip
    return found[0] if found else None


def plain(value: Any) -> str:
    """Write a stored value.

    Args:
        value: The value; an ID is stored as 16 bytes.

    Returns:
        str: Its text; ``-`` for no value.

    Raises:
        None
    """
    if value is None:
        return "-"
    return str(uuid.UUID(bytes=value)) if isinstance(value, bytes) else str(value)


def gap(device_id: str, since: float) -> float:
    """Find the longest time that this node's own collector did not poll a device.

    Args:
        device_id: vakr's ID of it.
        since: From when to look, as Unix time. The time up to the first poll counts, and so
            does the time since the last one, so that a collector that stopped is found.

    Returns:
        float: The seconds.

    Raises:
        sqlite3.Error: If a database can't be read.
        IndexError: If this node has no collector.
    """
    own = rows(METADATA, "SELECT id FROM collector WHERE name = ?", socket.gethostname())[0]["id"]
    # A poll that got no answer is stored as failed, but it did run.
    ran = [code_of(x) for x in (PollExecution.COMPLETE, PollExecution.PARTIAL,
                                PollExecution.FAILED)]  # fmt: skip
    catalog = "SELECT table_name FROM partition_catalog WHERE family = 'obs_poll'"
    tables = [row["table_name"] for row in rows(TELEMETRY, catalog)]
    # The names come from the database's own catalog.
    union = " UNION ".join(
        f"SELECT series_key, collector_key, ts_us, execution FROM {table}"  # noqa: S608
        for table in [*tables, "obs_poll_hot"])  # fmt: skip
    found = rows(TELEMETRY, f"""
        SELECT ts_us FROM ({union})
        WHERE series_key = (SELECT device_key FROM dict_device WHERE device_uuid = ?)
          AND collector_key = (SELECT collector_key FROM dict_collector WHERE collector_uuid = ?)
          AND execution IN (?, ?, ?) AND ts_us >= ? ORDER BY ts_us""",  # noqa: S608
        uuid.UUID(device_id).bytes, own, *ran, int(since * 1_000_000))  # fmt: skip
    moments = [since, *(row["ts_us"] / 1_000_000 for row in found), time.time()]
    return max(two - one for one, two in itertools.pairwise(moments))


def union(family: str, columns: str) -> str:
    """Write a query of every table of one family, the partitions and the hot table.

    Args:
        family: A native family, such as ``obs_poll``.
        columns: The columns to select.

    Returns:
        str: The query.

    Raises:
        sqlite3.Error: If the catalog can't be read.
    """
    catalog = "SELECT table_name FROM partition_catalog WHERE family = ?"
    tables = [row["table_name"] for row in rows(TELEMETRY, catalog, family)]
    # The names come from the database's own catalog.
    return " UNION ALL ".join(f"SELECT {columns} FROM {table}"  # noqa: S608
                              for table in [*tables, f"{family}_hot"])  # fmt: skip


def polled(device_id: str, since: float) -> tuple[int, int, int, int]:
    """Count what this node's own collector did with a device since a time (E.45 #1).

    Args:
        device_id: vakr's ID of it.
        since: From when to count, as Unix time.

    Returns:
        tuple[int, int, int, int]: Its polls that carry ``PING``, those of them that also
        carry ``MAINTENANCE``, the SNMP records that sent a request, and the interface
        records with a counter.

    Raises:
        sqlite3.Error: If a database can't be read.
        IndexError: If this node has no collector, or the device has no key yet.
    """
    own = rows(METADATA, "SELECT id FROM collector WHERE name = ?", socket.gethostname())[0]["id"]
    keys = rows(TELEMETRY, """
        SELECT (SELECT device_key FROM dict_device WHERE device_uuid = ?) AS device,
               (SELECT collector_key FROM dict_collector WHERE collector_uuid = ?) AS collector""",
        uuid.UUID(device_id).bytes, own)[0]  # fmt: skip
    where = "collector_key = ? AND ts_us >= ?"
    found = (keys["device"], keys["collector"], int(since * 1_000_000))
    polls = union("obs_poll", "series_key, collector_key, ts_us, quality_flags")
    requests = union("obs_snmp", "series_key, collector_key, ts_us, request_count")
    samples = union("obs_iface", "device_key, collector_key, ts_us, in_octets")
    flags = [row[0] for row in rows(TELEMETRY, f"""
        SELECT quality_flags FROM ({polls}) WHERE series_key = ? AND {where}""", *found)]  # noqa: S608  # fmt: skip
    snmp = rows(TELEMETRY, f"""
        SELECT count(*) FROM ({requests})
        WHERE series_key = ? AND {where} AND request_count > 0""", *found)  # noqa: S608  # fmt: skip
    counters = rows(TELEMETRY, f"""
        SELECT count(*) FROM ({samples})
        WHERE device_key = ? AND {where} AND in_octets IS NOT NULL""", *found)  # noqa: S608  # fmt: skip
    ping = [flag for flag in flags if flag & Quality.PING]
    marked = [flag for flag in ping if flag & Quality.MAINTENANCE]
    return len(ping), len(marked), snmp[0][0], counters[0][0]


def main(argv: Sequence[str]) -> int:
    """Run one command.

    Args:
        argv: The command and its values, as the module says.

    Returns:
        int: 0; 1 if there is no such device; 2 for a usage error.

    Raises:
        sqlite3.Error: If a database can't be read.
    """
    match list(argv):
        case ["get", name, *fields] if fields:
            if (found := device(name)) is None:
                print(f"node: no device {name}", file=sys.stderr)
                return 1
            print(" ".join(plain(found[field]) for field in fields))
        case ["circuits", name]:
            for row in rows(METADATA, CIRCUITS, name):
                rates = [rate and rate // 1_000_000 for rate in (row["down_bps"], row["up_bps"])]
                print(row["if_name"], row["carrier_circuit_id"], *rates, plain(row["circuit_hid"]))
        case ["gap", device_id, since]:
            print(f"{gap(device_id, float(since)):.0f}")
        case ["polled", device_id, since]:
            print(*polled(device_id, float(since)))
        case _:
            print(__doc__, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
