"""Read what a vakr node knows, for the system test with hirdir (CFG-025).

The harness runs it in the node with the package's own interpreter,
``/opt/vakr/venv/bin/python /lab/node.py WHAT``:

- ``get NAME FIELD...``: columns of a device in ``metadata.db``, by its name;
  ``site`` is the name of its site;
- ``circuits NAME``: the interfaces of a device that have a circuit, each
  ``ifname ID down up key``, with the rates in Mb/s;
- ``gap ID SINCE``: the longest time since a Unix time, in seconds, that this
  node's own collector did not poll a device.

Dependencies:
    vakr.adapters.sqlite.telemetry.vocab: The code of a poll that ran.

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
        case _:
            print(__doc__, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
