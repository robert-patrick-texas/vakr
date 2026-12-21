"""``GET /api/v1/credentials`` (admin): the SNMP credentials a device may name, without secrets.

The device form shows the credential that a device names as SNMPv2c, or as
SNMPv3 with its security level, so an admin sees how vakr polls it (SNMP-016,
E.51). The list comes from the read of the credentials file that each edit
makes (``checks_for``), in a worker thread. An unreadable file gives an
empty list: the edit itself names the problem.

Dependencies:
    fastapi: Routing.
    vakr.api.context: The edit checks.

Safety:
    Names, versions, security levels, ports, and contexts only, never a
    secret (SEC-001). At most ``MAX_LISTED`` credentials.

Example:
    >>> sorted({r.path for r in router.routes})
    ['/credentials']
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.principals import Admin

MAX_LISTED = 1000
"""Credentials in one answer (E.51)."""

router = APIRouter(tags=["devices"])
Context = Annotated[ApiContext, Depends(get_context)]


@dataclass(frozen=True, slots=True)
class CredentialOut:
    """One SNMP credential, without its secrets.

    Attributes:
        name: What a device's ``credential`` names.
        version: ``2c`` or ``3``.
        security_level: SNMPv3's level, such as ``authPriv``; ``None`` for v2c.
        port: The credential's UDP port; ``None`` for ``snmp.port``.
        context: SNMPv3's context name; ``None`` for the default context.
    """

    name: str
    version: str
    security_level: str | None
    port: int | None
    context: str | None


@dataclass(frozen=True, slots=True)
class CredentialList:
    """The SNMP credentials, in name order.

    Attributes:
        items: At most ``MAX_LISTED``.
    """

    items: tuple[CredentialOut, ...]


@router.get("/credentials", response_model=CredentialList,
            summary="SNMP credentials, without secrets (admin)")  # fmt: skip
async def credentials(_: Admin, context: Context) -> JSONResponse:
    """List the SNMP credentials that a device may name.

    Args:
        _: The caller, an admin.
        context: The services.

    Returns:
        JSONResponse: ``CredentialList``.

    Raises:
        None
    """
    checks = await call(context.inventory_checks)
    items = [{"name": s.name, "version": s.version.value if s.version else "2c",
              "security_level": s.security_level.value if s.security_level else None,
              "port": s.port, "context": s.context}
             for s in checks.summaries[:MAX_LISTED]]  # fmt: skip
    return JSONResponse({"items": items})
