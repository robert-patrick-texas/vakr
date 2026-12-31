"""SNMP-001, SNMP-003, blueprint 4.3: SNMPv3 refusals and the kept engines (E.51).

A USM refusal the simulator cannot send (an unknown or unavailable
context) is a credential problem; an unknown library failure is a collector
problem. The registry builds one engine per credential, rebuilds it when the
credential changes, and keeps at most ``MAX_ENGINES`` idle engines.

Dependencies:
    asyncio, pytest: Scenarios and monkeypatching.
    pysnmp: Error indications.

Example:
    $ uv run pytest tests/unit/adapters/snmp/test_snmp_usm.py
"""

import asyncio
from types import SimpleNamespace

import pytest
from pyasn1.type.error import ValueConstraintError
from pysnmp.carrier.error import CarrierError
from pysnmp.proto import errind

from vakr.adapters.snmp import usm, usm_registry
from vakr.adapters.snmp.pdu import Pdu, PduError, PduKind
from vakr.adapters.snmp.usm_registry import UsmEngines, fingerprint
from vakr.adapters.snmp.usm_transport import UsmTransport
from vakr.credentials import Secret
from vakr.credentials.model import SnmpV3Credential
from vakr.credentials.vocabulary import AuthProtocol, PrivProtocol, SecurityLevel
from vakr.ports.snmp import SnmpErrorKind, SnmpSessionError, SnmpTarget


def v3(name: str, auth: str = "placeholder-a1") -> SnmpV3Credential:
    """Return an authPriv credential with made-up passphrases.

    Args:
        name: The credential name.
        auth: The authentication passphrase.

    Returns:
        SnmpV3Credential: The credential.

    Raises:
        None
    """
    level = SecurityLevel.AUTH_PRIV
    return SnmpV3Credential(
        name,
        "user",
        level,
        AuthProtocol.SHA256,
        Secret(auth),
        PrivProtocol.AES128,
        Secret("placeholder-p1"),
    )


@pytest.mark.parametrize(
    ("indication", "kind", "words"),
    [
        (
            errind.ReportPduReceived("1.3.6.1.6.3.12.1.5.0"),
            SnmpErrorKind.CREDENTIAL,
            "context 'ops'",
        ),
        (
            errind.ReportPduReceived("1.3.6.1.6.3.12.1.4.0"),
            SnmpErrorKind.CREDENTIAL,
            "context 'ops'",
        ),
        (errind.notInTimeWindow, SnmpErrorKind.CREDENTIAL, "time window"),
        (errind.unsupportedSecurityLevel, SnmpErrorKind.CREDENTIAL, "security level"),
        (errind.ReportPduReceived("1.3.6.1.6.3.15.1.1.9.0"), SnmpErrorKind.CREDENTIAL, "report"),
        (errind.unsupportedSecurityModel, SnmpErrorKind.TRANSPORT, "library"),
        ("mismatch", SnmpErrorKind.MALFORMED, "does not match"),
    ],
)
def test_snmp_001_refusals_name_the_problem(
    indication: object, kind: SnmpErrorKind, words: str
) -> None:
    """SNMP-016, blueprint 4.3: a refused context or clock is a credential problem.

    Args:
        indication: PySNMP's error indication.
        kind: The expected kind.
        words: Words the message must hold.

    Returns:
        None

    Raises:
        None
    """
    transport = UsmTransport(None, (1,), ("192.0.2.1", 161), "ops", "192.0.2.1:161")  # ty: ignore[invalid-argument-type]
    error = transport._refusal(indication)
    assert error.kind is kind
    assert words in error.message
    assert error.collector_side is (kind is not SnmpErrorKind.MALFORMED)


def test_snmp_001_a_send_the_library_refuses_is_a_collector_problem() -> None:
    """SNMP-001, blueprint 4.3: a socket error while sending is a collector problem.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    def refuse(*_args: object) -> None:
        """Fail as PySNMP does when the socket cannot send.

        Args:
            *_args: PySNMP's ``send_pdu`` arguments.

        Returns:
            None

        Raises:
            CarrierError: Always.
        """
        raise CarrierError("sendto failed") from OSError(101, "Network is unreachable")

    engine = SimpleNamespace(
        transport_dispatcher=SimpleNamespace(get_timer_resolution=lambda: 0.1),
        message_dispatcher=SimpleNamespace(send_pdu=refuse),
    )
    usm = SimpleNamespace(engine=engine, user=b"user", level=3, reports=0,
                          limit_answers=lambda _: None)  # fmt: skip
    transport = UsmTransport(usm, (1,), ("192.0.2.1", 161), "", "192.0.2.1:161")  # ty: ignore[invalid-argument-type]
    with pytest.raises(PduError) as caught:
        asyncio.run(transport.send(Pdu(PduKind.GET, ((1, 3, 6, 1, 2, 1, 1, 3, 0),)), 0.5))
    assert caught.value.error.kind is SnmpErrorKind.TRANSPORT
    assert "Network is unreachable" in caught.value.error.message
    assert caught.value.__context__ is None  # the library's frames are not kept


def test_snmp_001_a_value_pysnmp_refuses_is_a_credential_problem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SNMP-001, blueprint 4.3: a value that PySNMP's ASN.1 types refuse names the credential.

    Args:
        monkeypatch: Makes the build fail as a too-long user name does.

    Returns:
        None

    Raises:
        None
    """

    def build(_credential: SnmpV3Credential) -> object:
        """Fail as PySNMP does for a value its types refuse.

        Args:
            _credential: The credential.

        Returns:
            object: Never.

        Raises:
            ValueConstraintError: Always.
        """
        raise ValueConstraintError("placeholder-a1 is too long")

    monkeypatch.setattr(usm_registry, "_build", build)

    async def scenario() -> None:
        """Open a session on the credential.

        Args:
            None

        Returns:
            None

        Raises:
            SnmpSessionError: Always.
        """
        target = SnmpTarget("192.0.2.1", "a")
        async with usm_registry.open_v3(UsmEngines(), v3("a"), ("192.0.2.1", 161), target):
            pass

    with pytest.raises(SnmpSessionError) as caught:
        asyncio.run(scenario())
    assert caught.value.error.kind is SnmpErrorKind.CREDENTIAL
    assert "'a'" in caught.value.error.message
    assert "placeholder" not in caught.value.error.message
    assert caught.value.__context__ is None  # the library's text is not kept


def test_snmp_001_engines_kept_rebuilt_on_change_and_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.51: one engine per credential, a new one when it changes, idle ones bounded.

    Args:
        monkeypatch: Lowers the bound and counts builds.

    Returns:
        None

    Raises:
        None
    """
    builds: list[str] = []

    def build(credential: SnmpV3Credential) -> object:
        """Count a build instead of making a PySNMP engine.

        Args:
            credential: The credential.

        Returns:
            object: A stand-in engine.

        Raises:
            None
        """
        builds.append(credential.name)
        return object()

    monkeypatch.setattr(usm_registry, "_build", build)
    monkeypatch.setattr(usm_registry, "MAX_ENGINES", 2)

    async def scenario() -> UsmEngines:
        """Acquire and release engines.

        Args:
            None

        Returns:
            UsmEngines: The registry afterwards.

        Raises:
            None
        """
        engines = UsmEngines()
        first = await engines.acquire(v3("a"))
        engines.release(first)
        again = await engines.acquire(v3("a"))
        assert again is first  # kept
        engines.release(again)
        changed = await engines.acquire(v3("a", auth="placeholder-a2"))
        assert changed is not first  # a changed passphrase gets a new engine
        engines.release(changed)
        for name in ("b", "c"):
            engines.release(await engines.acquire(v3(name)))
        return engines

    engines = asyncio.run(scenario())
    assert builds == ["a", "a", "b", "c"]
    assert repr(engines) == "UsmEngines(engines=2)"
    assert fingerprint(v3("a")) != fingerprint(v3("a", auth="placeholder-a2"))
    assert "placeholder" not in repr(engines)


def test_snmp_001_an_engine_is_rebuilt_after_many_engine_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.51: reports count toward the bound, so new engine IDs from one agent do too.

    Args:
        monkeypatch: Lowers the bound and replaces the build.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(usm_registry, "_build", lambda _credential: object())
    monkeypatch.setattr(usm, "MAX_PEERS", 2)

    async def scenario() -> tuple[object, object, object]:
        """Acquire one engine, wear it out with reports from one agent, acquire again.

        Args:
            None

        Returns:
            tuple[object, object, object]: The first, the kept, and the rebuilt engine.

        Raises:
            None
        """
        engines = UsmEngines()
        first = await engines.acquire(v3("a"))
        engines.release(first)
        first.reports = 2  # one agent, two engine IDs: still within the bound
        kept = await engines.acquire(v3("a"))
        engines.release(kept)
        kept.reports = 3  # a third engine ID passes it
        return first, kept, await engines.acquire(v3("a"))

    first, kept, rebuilt = asyncio.run(scenario())
    assert kept is first
    assert rebuilt is not first
