"""The estimate of an SNMP answer's size against the real encoding (SNMP-017, E.74).

Dependencies:
    pyasn1, pysnmp: Encode the rows that the estimate is for.
    vakr.adapters.snmp.sizing: The estimate under test.

Example:
    $ uv run pytest tests/unit/adapters/snmp/test_snmp_sizing.py
"""

import asyncio
from typing import Any

import pytest
from pyasn1.codec.ber import encoder
from pysnmp.proto import rfc1902
from pysnmp.proto.api import v2c

from tests.unit.adapters.snmp.snmp_fakes import COLUMN, FakeTransport
from vakr.adapters.snmp import getbatch, walking
from vakr.adapters.snmp.engine import RequestEngine
from vakr.adapters.snmp.pdu import Pdu, PduKind, Reply
from vakr.adapters.snmp.sizing import (
    LONG_ROW,
    NUMBER_ROW,
    TEXT_ROW,
    fit,
    message_limit,
    row_bytes,
)
from vakr.domain.errors import ValidationError
from vakr.ports.clock import SystemClock
from vakr.ports.snmp import Oid, SnmpSettings, ValueKind, VarBind

ALIAS = (1, 3, 6, 1, 2, 1, 31, 1, 1, 1, 18, 2**31 - 1)
HC_IN = (1, 3, 6, 1, 2, 1, 31, 1, 1, 1, 6, 2**31 - 1)
IPV6_ROW = (1, 3, 6, 1, 2, 1, 4, 34, 1, 5, 2, 16, *([254] * 16))
PREFIX = (1, 3, 6, 1, 2, 1, 4, 32, 1, 5, 9, 2, 16, *([254] * 16), 64)
ADDRESS = (1, 3, 6, 1, 2, 1, 4, 34, 1, 5)
IPV4_ROW = (*ADDRESS, 1, 4, 192, 0, 2, 1)
IPV4_PREFIX = (1, 3, 6, 1, 2, 1, 4, 32, 1, 5, 9, 1, 4, 192, 0, 2, 0, 24)
ZONED_ROW = (*ADDRESS, 4, 20, *([254] * 20))  # an IPv6 address with a zone
ZONED_PREFIX = (1, 3, 6, 1, 2, 1, 4, 32, 1, 5, 2**31 - 1, 4, 20, *([254] * 20), 128)


def encoded(oid: Oid, value: Any) -> int:
    """Return how many bytes one more row adds to a message.

    Args:
        oid: The row's OID.
        value: Its PySNMP value.

    Returns:
        int: Bytes of the encoded pair.

    Raises:
        None
    """
    pdu = v2c.GetResponsePDU()
    v2c.apiPDU.set_defaults(pdu)
    v2c.apiPDU.set_varbinds(pdu, [(oid, value)] * 9)
    nine = len(encoder.encode(pdu))
    v2c.apiPDU.set_varbinds(pdu, [(oid, value)] * 10)
    return len(encoder.encode(pdu)) - nine


def column_of(oid: Oid) -> Oid:
    """Return the column of a row used here: an address table has its own index.

    Args:
        oid: The row's OID.

    Returns:
        Oid: The column.

    Raises:
        None
    """
    return ADDRESS if oid[: len(ADDRESS)] == ADDRESS else oid[:-1]


@pytest.mark.parametrize(("oid", "kind", "value", "wire"), [
    (HC_IN, ValueKind.COUNTER64, 2**64 - 1, rfc1902.Counter64(2**64 - 1)),
    (HC_IN, ValueKind.COUNTER64, 0, rfc1902.Counter64(0)),
    (IPV6_ROW, ValueKind.INTEGER, 1, rfc1902.Integer32(1)),
    (IPV6_ROW, ValueKind.OBJECT_ID, PREFIX, rfc1902.ObjectIdentifier(PREFIX)),
    (ZONED_ROW, ValueKind.INTEGER, 1, rfc1902.Integer32(1)),
    (ZONED_ROW, ValueKind.OBJECT_ID, ZONED_PREFIX, rfc1902.ObjectIdentifier(ZONED_PREFIX)),
    (ALIAS, ValueKind.OCTET_STRING, b"x" * 64, rfc1902.OctetString("x" * 64)),
    (ALIAS, ValueKind.OCTET_STRING, b"x" * 255, rfc1902.OctetString("x" * 255)),
    (ALIAS, ValueKind.OCTET_STRING, b"x" * 1024, rfc1902.OctetString("x" * 1024)),
])  # fmt: skip
def test_snmp_017_the_estimate_is_never_below_the_encoding(
    oid: Oid, kind: ValueKind, value: Any, wire: Any
) -> None:
    """SNMP-017: a row needs at most its estimate, and the estimate wastes little.

    Args:
        oid: The row's OID.
        kind: Its kind.
        value: Its value as the adapter decodes it.
        wire: Its value as PySNMP encodes it.

    Returns:
        None

    Raises:
        None
    """
    real, estimate = encoded(oid, wire), row_bytes(VarBind(oid, kind, value), column_of(oid))
    assert real <= estimate
    if value != 0 and oid is not IPV6_ROW:  # a number, or an address, counts at its largest
        assert estimate - real <= 12


def test_snmp_017_an_ipv4_row_counts_as_the_longest_address_of_its_table() -> None:
    """SNMP-017, E.75: IPv4 rows come first and are short; the IPv6 rows behind them must fit.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    number = row_bytes(VarBind(IPV4_ROW, ValueKind.INTEGER, 1), ADDRESS)
    pointer = row_bytes(VarBind(IPV4_ROW, ValueKind.OBJECT_ID, IPV4_PREFIX), ADDRESS)
    assert number >= encoded(ZONED_ROW, rfc1902.Integer32(2**31 - 1))
    assert pointer >= encoded(ZONED_ROW, rfc1902.ObjectIdentifier(ZONED_PREFIX))
    assert (fit(1372, number), fit(1372, pointer)) == (16, 9)
    alone = row_bytes(VarBind(HC_IN, ValueKind.COUNTER64, 1), HC_IN[:-1])
    assert alone < NUMBER_ROW + 5  # a table with one arc of index is no table of addresses


def test_snmp_017_the_assumed_rows_hold_what_they_say() -> None:
    """E.74: a counter, a text of 64 octets and one of 255 fit in the three assumed sizes.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert encoded(HC_IN, rfc1902.Counter64(2**64 - 1)) <= NUMBER_ROW
    assert encoded(ALIAS, rfc1902.OctetString("x" * 64)) <= TEXT_ROW
    assert encoded(ALIAS, rfc1902.OctetString("x" * 255)) <= LONG_ROW


@pytest.mark.parametrize(("mtu", "address", "limit"), [
    (1400, "192.0.2.1", 1372), (1400, "2001:db8::1", 1352), (1280, "2001:db8::1", 1232),
])  # fmt: skip
def test_snmp_017_a_session_starts_with_what_fits(mtu: int, address: str, limit: int) -> None:
    """SNMP-017, E.74: the IP and UDP headers count, and the largest setting is cut to the path.

    Args:
        mtu: ``snmp.mtu``.
        address: The agent's address.
        limit: The largest message expected.

    Returns:
        None

    Raises:
        None
    """
    assert message_limit(mtu, address) == limit
    settings = SnmpSettings(max_varbinds=100, mtu=mtu)
    engine = RequestEngine(FakeTransport(lambda _: None), settings, asyncio.Lock(), SystemClock(),
                           "agent", address)  # fmt: skip
    assert engine.max_varbinds == fit(limit, NUMBER_ROW) < 100
    assert engine.fit(10_000) == 1  # one row is always asked for


@pytest.mark.parametrize("mtu", [1279, 9001])
def test_snmp_017_an_mtu_out_of_range_is_refused(mtu: int) -> None:
    """E.74: the setting is from 1280, IPv6's smallest, to 9000.

    Args:
        mtu: A value outside.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError, match="mtu"):
        SnmpSettings(mtu=mtu)


@pytest.mark.parametrize(("answered", "attempts"), [(True, 4), (False, 2)])
def test_snmp_017_silence_costs_one_smaller_try_at_most(answered: bool, attempts: int) -> None:
    """SNMP-011, E.74: only an agent that answered before gets a walk's smaller request.

    Args:
        answered: Whether the agent has answered in the session.
        attempts: Requests expected, with one retry.

    Returns:
        None

    Raises:
        None
    """
    transport = FakeTransport(lambda _: None)
    engine = RequestEngine(transport, SnmpSettings(), asyncio.Lock(), SystemClock(), "agent")
    engine.answered = answered
    result = asyncio.run(walking.walk(engine, COLUMN))
    assert not result.complete
    assert len(transport.sent) == attempts
    assert [p.max_repetitions for p in transport.sent] == [13, 13, 4, 4][:attempts]
    assert result.stats.size_reductions == int(answered)


def test_snmp_017_a_get_of_texts_asks_for_fewer_than_one_of_numbers() -> None:
    """SNMP-017, E.74: a smaller try is for its own GET; numbers go out as before.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    def script(pdu: Pdu) -> None:
        """Answer nothing.

        Args:
            pdu: The request.

        Returns:
            None

        Raises:
            None
        """

    transport = FakeTransport(script)
    settings = SnmpSettings(retries=0, abandon_after=2)
    engine = RequestEngine(transport, settings, asyncio.Lock(), SystemClock(), "agent")
    engine.answered = True
    oids = [(*COLUMN, i) for i in range(1, 31)]
    asyncio.run(getbatch.get(engine, oids, text=True))
    assert [len(p.oids) for p in transport.sent] == [13, 4]
    assert engine.max_varbinds == 30


def strict_agent(count: int, octets: int, limit: int) -> FakeTransport:
    """Return an agent of texts that answers ``tooBig`` above a byte limit, as SNMPv3 asks.

    Args:
        count: Rows of the column.
        octets: Length of each text.
        limit: The largest answer, without the message around its rows.

    Returns:
        FakeTransport: The agent.

    Raises:
        None
    """

    def script(pdu: Pdu) -> Reply:
        """Answer a GET or a GETBULK of the column.

        Args:
            pdu: The request.

        Returns:
            Reply: The rows, or ``tooBig``.

        Raises:
            None
        """
        if pdu.kind is PduKind.GET:
            wanted = list(pdu.oids)
        else:
            first = pdu.oids[0][len(COLUMN)] + 1 if len(pdu.oids[0]) > len(COLUMN) else 1
            wanted = [(*COLUMN, i) for i in range(first, first + pdu.max_repetitions)]
        rows = tuple(VarBind(o, ValueKind.OCTET_STRING, b"t" * octets) if o[-1] <= count
                     else VarBind(o, ValueKind.END_OF_MIB_VIEW) for o in wanted)  # fmt: skip
        size = sum(encoded(vb.oid, rfc1902.OctetString(vb.value or b"")) for vb in rows)
        return Reply(1, 0, ()) if size > limit else Reply(0, 0, rows)

    return FakeTransport(script)


@pytest.mark.parametrize(("mtu", "octets"), [(1400, 240), (1400, 255), (1280, 255)])
def test_snmp_017_too_big_ends_at_the_rows_that_fit_and_loses_nothing(
    mtu: int, octets: int
) -> None:
    """SNMP-017, E.74: a device that keeps to ``msgMaxSize`` still gives every long text.

    The session keeps its size for the numbers that come next.

    Args:
        mtu: ``snmp.mtu``.
        octets: Length of each text.

    Returns:
        None

    Raises:
        None
    """
    agent = strict_agent(12, octets, message_limit(mtu, "192.0.2.1") - 145)
    engine = RequestEngine(agent, SnmpSettings(mtu=mtu), asyncio.Lock(), SystemClock(), "agent")
    start = engine.max_varbinds
    got = asyncio.run(getbatch.get(engine, [(*COLUMN, i) for i in range(1, 11)], text=True))
    assert (len(got.varbinds), got.failed) == (10, ())
    walked = asyncio.run(walking.walk(engine, COLUMN))
    assert (walked.complete, len(walked.varbinds)) == (True, 12)
    assert engine.max_varbinds == start


@pytest.mark.parametrize(("kind", "value", "after"), [
    (ValueKind.COUNTER64, 7, [25, 25, 25]), (ValueKind.OBJECT_ID, (1, 3, 6, 1), [4] * 19),
])  # fmt: skip
def test_snmp_017_after_a_lost_answer_only_numbers_go_back_to_full_requests(
    kind: ValueKind, value: Any, after: list[int]
) -> None:
    """E.74, E.75: numbers go on in full after the smaller try, and OIDs stay at 4 rows.

    Args:
        kind: The column's kind.
        value: Each row's value.
        after: The rows asked for after the smaller try.

    Returns:
        None

    Raises:
        None
    """
    sent: list[int] = []

    def script(pdu: Pdu) -> Reply | None:
        """Lose the second request and its retry, and answer the others.

        Args:
            pdu: The request.

        Returns:
            Reply | None: The rows, or None for a lost answer.

        Raises:
            None
        """
        sent.append(pdu.max_repetitions)
        if len(sent) in (2, 3):
            return None
        first = pdu.oids[0][len(COLUMN)] + 1 if len(pdu.oids[0]) > len(COLUMN) else 1
        rows = tuple(VarBind((*COLUMN, i), kind, value) if i <= 90
                     else VarBind((*COLUMN, i), ValueKind.END_OF_MIB_VIEW)
                     for i in range(first, first + pdu.max_repetitions))  # fmt: skip
        return Reply(0, 0, rows)

    engine = RequestEngine(FakeTransport(script), SnmpSettings(), asyncio.Lock(), SystemClock(),
                           "agent")  # fmt: skip
    walked = asyncio.run(walking.walk(engine, COLUMN))
    assert (walked.complete, len(walked.varbinds)) == (True, 90)
    assert sent[3:] == [4, *after]


@pytest.mark.parametrize(("lost", "after"), [(None, 15), (Reply(1, 0, ()), 5)])
def test_snmp_017_a_short_batch_lost_by_chance_halves_the_session_once(
    lost: Reply | None, after: int
) -> None:
    """E.4: silence on the last 7 of 37 numbers says little of size; ``tooBig`` says all.

    Args:
        lost: The answer to a batch of 7: none, or ``tooBig``.
        after: The session's size afterwards.

    Returns:
        None

    Raises:
        None
    """

    def script(pdu: Pdu) -> Reply | None:
        """Answer every batch but one of 7.

        Args:
            pdu: The request.

        Returns:
            Reply | None: The numbers, or ``lost``.

        Raises:
            None
        """
        if len(pdu.oids) == 7 and not lost_already:
            lost_already.append(1)
            return lost
        return Reply(0, 0, tuple(VarBind(o, ValueKind.COUNTER64, 1) for o in pdu.oids))

    lost_already: list[int] = []
    agent = FakeTransport(script)
    settings = SnmpSettings(retries=0)
    engine = RequestEngine(agent, settings, asyncio.Lock(), SystemClock(), "agent")
    got = asyncio.run(getbatch.get(engine, [(*COLUMN, i) for i in range(1, 38)]))
    assert (len(got.varbinds), got.failed) == (37, ())
    assert engine.max_varbinds == after


@pytest.mark.parametrize(
    ("text", "sizes"), [(False, [30, 15, 15]), (True, [13, 4] + [4] * 6 + [2])]
)
def test_snmp_017_a_get_has_one_smaller_try(text: bool, sizes: list[int]) -> None:
    """E.23: each GET is made smaller once after a timeout, however long the silence lasts.

    Args:
        text: Whether the values are texts.
        sizes: The batches expected for 30 OIDs.

    Returns:
        None

    Raises:
        None
    """
    agent = FakeTransport(lambda _: None)
    settings = SnmpSettings(retries=0, abandon_after=10)
    engine = RequestEngine(agent, settings, asyncio.Lock(), SystemClock(), "agent")
    engine.answered = True
    asyncio.run(getbatch.get(engine, [(*COLUMN, i) for i in range(1, 31)], text=text))
    assert [len(p.oids) for p in agent.sent] == sizes
