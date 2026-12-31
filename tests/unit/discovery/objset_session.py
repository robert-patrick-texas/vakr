"""In-memory SNMP sessions over simulator records, for the object-set reader's tests (ADR-038).

``RecordSession`` answers each GET and walk whole and counts the calls.
``EngineSession`` runs vakr's own request engine over the records, so a
test counts the SNMP requests a device gets, as GETBULK and GET PDUs.

Dependencies:
    tests.simulators.snmp.snmprec: ``Record``.
    tests.unit.adapters.snmp.snmp_fakes: The scripted transport.
    vakr.adapters.snmp: The request engine, GET batches and walks.
    vakr.ports.snmp: Results and values.

Example:
    >>> RecordSession([]).walks
    0
"""

import asyncio
from collections.abc import Sequence
from typing import Any

from tests.simulators.snmp.snmprec import Record
from tests.unit.adapters.snmp.snmp_fakes import FakeTransport
from vakr.adapters.snmp import getbatch, walking
from vakr.adapters.snmp.engine import RequestEngine
from vakr.adapters.snmp.pdu import Pdu, PduKind, Reply
from vakr.ports.clock import SystemClock
from vakr.ports.snmp import (
    GetResult,
    Oid,
    SnmpSettings,
    SnmpStats,
    SnmpTarget,
    ValueKind,
    VarBind,
    WalkResult,
    in_subtree,
    parse_oid,
)

_KINDS = {"2": ValueKind.INTEGER, "66": ValueKind.GAUGE32, "4": ValueKind.OCTET_STRING,
          "4x": ValueKind.OCTET_STRING, "6": ValueKind.OBJECT_ID}  # fmt: skip


def varbind(record: Record) -> VarBind:
    """Turn a simulator record into the varbind an agent sends.

    Args:
        record: The record.

    Returns:
        VarBind: Its typed value.

    Raises:
        None
    """
    kind = _KINDS[record.tag]
    if record.tag == "4x":
        return VarBind(record.oid, kind, bytes.fromhex(record.value))
    if kind is ValueKind.OCTET_STRING:
        return VarBind(record.oid, kind, record.value.encode())
    if kind is ValueKind.OBJECT_ID:
        return VarBind(record.oid, kind, parse_oid(record.value))
    return VarBind(record.oid, kind, int(record.value))


class RecordSession:
    """Answers GETs and walks from records; counts the walks it was asked for.

    Attributes:
        walks: Walks asked for.
        gets: GETs asked for.
    """

    def __init__(self, records: Sequence[Record]) -> None:
        """Serve the records.

        Args:
            records: The device's records.

        Returns:
            None

        Raises:
            None
        """
        self._vbs = sorted((varbind(r) for r in records), key=lambda v: v.oid)
        self.walks = self.gets = 0
        self.target = SnmpTarget("192.0.2.10", "test")
        self.max_varbinds = 10
        self.stats = SnmpStats()

    async def walk(self, root: Oid) -> WalkResult:
        """Return every varbind below a root.

        Args:
            root: The subtree.

        Returns:
            WalkResult: The varbinds, complete.

        Raises:
            None
        """
        self.walks += 1
        return WalkResult(root, tuple(v for v in self._vbs if in_subtree(v.oid, root)), True)

    async def get(self, oids: Sequence[Oid], *, text: bool = False) -> GetResult:  # noqa: ARG002
        """Return each OID's varbind, or noSuchInstance.

        Args:
            oids: The OIDs.
            text: Whether values may be texts.

        Returns:
            GetResult: The answers.

        Raises:
            None
        """
        self.gets += 1
        have = {v.oid: v for v in self._vbs}
        answers = tuple(have.get(o, VarBind(o, ValueKind.NO_SUCH_INSTANCE)) for o in oids)
        return GetResult(tuple(oids), answers)


def agent_reply(vbs: Sequence[VarBind], pdu: Pdu) -> Reply:
    """Answer one GET or GETBULK from sorted varbinds, as an agent does.

    Args:
        vbs: The device's varbinds, in OID order.
        pdu: The request.

    Returns:
        Reply: The exact OIDs, or noSuchInstance; for a GETBULK the next
        ``max_repetitions`` varbinds, then endOfMibView past the last one.

    Raises:
        None
    """
    if pdu.kind is PduKind.GETBULK:
        start = pdu.oids[0]
        after = tuple(v for v in vbs if v.oid > start)[: pdu.max_repetitions]
        end = (VarBind(start, ValueKind.END_OF_MIB_VIEW),)
        return Reply(0, 0, after + (end if len(after) < pdu.max_repetitions else ()))
    have = {v.oid: v for v in vbs}
    return Reply(0, 0, tuple(have.get(o, VarBind(o, ValueKind.NO_SUCH_INSTANCE))
                             for o in pdu.oids))  # fmt: skip


class EngineSession:
    """vakr's request engine over records, with the ``snmp`` settings' defaults.

    Attributes:
        transport: The scripted transport; ``transport.sent`` holds each request.
        target: The agent, a documentation address.
    """

    def __init__(self, records: Sequence[Record], **settings: Any) -> None:
        """Serve the records through the engine.

        Args:
            records: The device's records.
            **settings: ``SnmpSettings`` overrides, such as ``max_walk_rows``.

        Returns:
            None

        Raises:
            None
        """
        vbs = sorted((varbind(r) for r in records), key=lambda v: v.oid)
        self.transport = FakeTransport(lambda pdu: agent_reply(vbs, pdu))
        self._engine = RequestEngine(self.transport, SnmpSettings(**settings), asyncio.Lock(),
                                     SystemClock(), "sim")  # fmt: skip
        self.target = SnmpTarget("192.0.2.10", "test")

    @property
    def stats(self) -> SnmpStats:
        """Return the engine's effort so far.

        Args:
            None

        Returns:
            SnmpStats: The counts.

        Raises:
            None
        """
        return self._engine.stats

    @property
    def max_varbinds(self) -> int:
        """Return the engine's current varbinds-per-request limit.

        Args:
            None

        Returns:
            int: The limit.

        Raises:
            None
        """
        return self._engine.max_varbinds

    async def get(self, oids: Sequence[Oid], *, text: bool = False) -> GetResult:
        """GET exact OIDs in batches, as the session does.

        Args:
            oids: The OIDs.
            text: Whether values may be texts.

        Returns:
            GetResult: The answers.

        Raises:
            ValueError: If ``oids`` is empty.
        """
        return await getbatch.get(self._engine, oids, text=text)

    async def walk(self, root: Oid) -> WalkResult:
        """Walk one subtree with GETBULK, as the session does.

        Args:
            root: The subtree.

        Returns:
            WalkResult: The rows.

        Raises:
            None
        """
        return await walking.walk(self._engine, root)
