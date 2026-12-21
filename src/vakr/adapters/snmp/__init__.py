"""The PySNMP adapter behind the SNMP port: SNMPv2c and SNMPv3 sessions over asyncio UDP.

``PysnmpSessionFactory`` implements ``vakr.ports.snmp.SnmpSessionFactory``.
SNMPv2c uses PySNMP's asyncio ``v1arch`` API; SNMPv3 uses a ``v3arch`` engine
with USM, one per credential (E.51). Both are transports behind the same
request engine: ``engine``, ``getbatch``, and ``walking`` hold the
version-neutral logic (ADR-034).

Modules:
    pdu: The PDU/reply seam between the engine and a transport.
    engine: Complete-attempt retries, size halving, and accounting.
    getbatch, walking: GET batching and GETBULK subtree walks.
    codec: PySNMP values to port varbinds.
    transport: Single SNMPv2c PDU attempts through PySNMP.
    usm, usm_registry, usm_transport: SNMPv3 engines per credential and attempts.
    guards: PySNMP's secret leaks, closed.
    session, factory: The port implementation and the per-device locks.
    messages: Operator-language errors.

Dependencies:
    pysnmp, pyasn1: The SNMP library.
    vakr.credentials: Credentials by reference.

Safety:
    Communities are resolved per session and dropped when it closes. An
    SNMPv3 engine keeps master and localized keys, never a passphrase. No
    log message, exception, or ``repr`` in this package contains a secret.

Example:
    >>> from vakr.adapters.snmp import PysnmpSessionFactory
    >>> PysnmpSessionFactory(resolver=None)
    PysnmpSessionFactory(open_sessions=0)
"""

from vakr.adapters.snmp.factory import PysnmpSessionFactory

__all__ = ["PysnmpSessionFactory"]
