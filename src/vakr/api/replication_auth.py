"""Who may pull from this node, and what a peer refuses (MPOS-003, MPOS-006, ADR-024).

``require_scope`` admits a partner node by ``Authorization: Bearer vkr_...``
alone: no cookie, socket account, session, or kiosk token can stand in for
it, and the token reaches nothing else (``vakr.api.principals`` answers 403
``replication_only`` for it everywhere outside ``/api/v1/replication``).

``peer_guard`` runs for every ``/api/v1`` route, beside ``csrf_guard``. On
a peer it refuses every state-changing request with 409 ``peer_read_only``,
naming the primary, except sign-in, sign-out, kiosk display setup, kiosk
tokens, and checks, which are this node's own. A new write endpoint is refused on a peer
until it is added to ``PEER_WRITES``, which is the safe default.

Dependencies:
    fastapi: Dependencies.
    vakr.api.context: The services and node settings.

Safety:
    The token is wrapped in ``Secret`` at once and never logged or echoed.

Example:
    >>> "/api/v1/devices/check" in PEER_WRITES, "/api/v1/devices" in PEER_WRITES
    (True, False)
"""

from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from vakr.api.context import ApiContext, call, get_context
from vakr.api.errors import ApiError
from vakr.auth.collector_tokens import RETIRED_CODE, retired_holder
from vakr.auth.replication_tokens import Replicator
from vakr.auth.tokens import MAX_TOKEN_LENGTH, REPLICATION_PREFIX
from vakr.credentials.secret import Secret
from vakr.domain.ids import CollectorId
from vakr.domain.replication import CALLER_HEADER, SCOPES, Scope

PEER_WRITES = frozenset({"/api/v1/auth/", "/api/v1/kiosk-tokens", "/api/v1/keywords/try",
                         "/api/v1/devices/check", "/api/v1/replication/operations"})  # fmt: skip
"""Path prefixes a peer still accepts a POST on: sessions, kiosk tokens and operations are
node-local, and the keyword try box stores nothing (E.48). A check changes no metadata (E.85)."""
_SAFE = frozenset({"GET", "HEAD", "OPTIONS"})
_CHALLENGE = {"WWW-Authenticate": 'Bearer realm="vakr-replication"'}


def require_scope(scope: Scope) -> Callable[..., Awaitable[Replicator]]:
    """Build a dependency that admits only a live replication token with ``scope``.

    Args:
        scope: What the endpoint reads.

    Returns:
        Callable: The dependency, returning the ``Replicator``.

    Raises:
        None
    """

    async def dependency(
        request: Request, context: Annotated[ApiContext, Depends(get_context)]
    ) -> Replicator:
        """Admit or refuse the caller.

        Args:
            request: The request.
            context: The services.

        Returns:
            Replicator: The partner node.

        Raises:
            ApiError: 401 without a live ``vkr_`` bearer token; 403 ``collector_retired`` for
                a collector that was retired here and presents its ended token (E.90).
        """
        scheme, _, value = (request.headers.get("authorization") or "").strip().partition(" ")
        value = value.strip()
        ok = scheme.lower() == "bearer" and value.startswith(REPLICATION_PREFIX)
        if ok and len(value) <= MAX_TOKEN_LENGTH and scope in SCOPES:
            found = await call(context.auth.replication.validate, Secret(value))
            if found is not None:
                return found
            gone = await call(retired_holder, context.metadata, Secret(value), _caller(request))
            if gone is not None:
                raise ApiError(403, RETIRED_CODE, f"the collector {gone} is retired here, so its "
                               "node gets nothing more")  # fmt: skip
        raise ApiError(401, "unauthenticated", "this needs a live replication token (vkr_...) "
                       "issued by this node: sudo vakr replication token create",
                       headers=_CHALLENGE)  # fmt: skip

    return dependency


def _caller(request: Request) -> CollectorId | None:
    """Return the collector that a caller says it is.

    Args:
        request: The request.

    Returns:
        CollectorId | None: ``None`` without the header, or where it holds no UUID.

    Raises:
        None
    """
    try:
        return CollectorId(UUID(request.headers.get(CALLER_HEADER, "")))
    except ValueError:
        return None


MetadataReader = Annotated[Replicator, Depends(require_scope(Scope.METADATA_READ))]
ObservationReader = Annotated[Replicator, Depends(require_scope(Scope.REPLICATION_READ))]


async def peer_guard(request: Request) -> None:
    """Refuse metadata changes on a peer (MPOS-003, MPOS-T03).

    Args:
        request: The request.

    Returns:
        None

    Raises:
        ApiError: 409 ``peer_read_only`` for a state-changing request on a peer.
    """
    if request.method in _SAFE:
        return
    refusal = get_context(request).node.refusal()
    if refusal is None or any(request.url.path.startswith(p) for p in PEER_WRITES):
        return
    raise ApiError(409, "peer_read_only", refusal)
