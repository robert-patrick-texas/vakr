"""Who is asking, and what they may do (SEC-005, SEC-006, AUTH-001, ADR-040).

Each request resolves to at most one principal, from exactly one source:

1. on the Unix socket, the connecting account (``vakr.api.peer``); cookies
   and tokens are ignored there;
2. over TCP, ``Authorization: Bearer vkk_...``: a kiosk display, always
   viewer (E.12, ADR-040). Any other bearer value is refused;
3. otherwise a valid session cookie named for the client's scheme
   (``vakr.api.cookies``): a person;
4. otherwise a valid kiosk cookie, set by ``POST /api/v1/auth/kiosk``: a
   display, always operator. A browser with both is the person's: someone
   signed in on that browser outranks the display it is (E.30 #17);
5. otherwise anonymous.

Handlers declare what they need with ``Viewer`` (``Permission.VIEW``),
``Operator`` (``Permission.SET_STATE``, a device's state), ``Orderer``
(``Permission.SET_ORDER``, the number that orders an interface, E.49 #11),
``Annotator`` (``Permission.ANNOTATE``, comments and tags, E.56 #15) or
``Admin`` (``Permission.ADMINISTER``); the decision is ``vakr.auth.allows``
on the principal's role, in the application, never by hiding a control
(3.1). Anonymous callers get 401, a role without the permission 403.

The CSRF guard for browsers is in ``vakr.api.csrf``.

Dependencies:
    fastapi: Dependencies.
    vakr.auth: Principals, permissions, CSRF tokens.

Safety:
    Tokens are wrapped in ``Secret`` as soon as they are read and are never
    logged or echoed. Over-long values are refused before any lookup.

Example:
    >>> _ROLE_FOR[Permission.SET_STATE]
    'operator'
"""

from collections.abc import Awaitable, Callable, Iterable
from typing import Annotated

from fastapi import Depends, Request

from vakr.api.context import ApiContext, call, get_context
from vakr.api.cookies import MAX_TOKEN_LENGTH, cookie_name, kiosk_cookie_name
from vakr.api.errors import ApiError, FieldProblem
from vakr.api.keys import CLIENT_KEY, PEER_KEY
from vakr.api.middleware import LOCAL_CLIENT
from vakr.api.proxy import ClientView
from vakr.auth import Permission, Principal, PrincipalKind, allows
from vakr.credentials.secret import Secret

NOTE_FIELDS = frozenset({"comment", "tags"})
"""What ``Permission.ANNOTATE`` lets an operator change on a device or an interface (E.56 #15)."""
UNAUTHENTICATED = {"WWW-Authenticate": 'Bearer realm="vakr"'}


def client_view(request: Request) -> ClientView:
    """Return the client as the middleware resolved it.

    Args:
        request: The request.

    Returns:
        ClientView: The client; the local view on the socket.

    Raises:
        None
    """
    view = request.scope.get(CLIENT_KEY)
    return view if isinstance(view, ClientView) else LOCAL_CLIENT


def on_socket(request: Request) -> bool:
    """Tell whether the request came over the local Unix socket.

    Args:
        request: The request.

    Returns:
        bool: True for socket requests.

    Raises:
        None
    """
    return PEER_KEY in request.scope


def session_token(request: Request) -> Secret | None:
    """Return the session cookie for the client's scheme, if one was sent.

    Args:
        request: The request.

    Returns:
        Secret | None: The cookie value, or ``None`` (also for an oversized value).

    Raises:
        None
    """
    value = request.cookies.get(cookie_name(client_view(request)), "")
    return Secret(value) if 0 < len(value) <= MAX_TOKEN_LENGTH else None


def kiosk_token(request: Request) -> Secret | None:
    """Return the kiosk cookie for the client's scheme, if one was sent.

    Args:
        request: The request.

    Returns:
        Secret | None: The cookie value, or ``None`` (also for an oversized value).

    Raises:
        None
    """
    value = request.cookies.get(kiosk_cookie_name(client_view(request)), "")
    return Secret(value) if 0 < len(value) <= MAX_TOKEN_LENGTH else None


async def _cookie(
    context: ApiContext, token: Secret | None, kind: PrincipalKind
) -> Principal | None:
    """Resolve a cookie to its principal, if it is valid and of the expected kind.

    Args:
        context: The services.
        token: The cookie value, or ``None``.
        kind: ``USER`` for the session cookie, ``KIOSK`` for the kiosk cookie.

    Returns:
        Principal | None: The caller, or ``None``.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    if token is None:
        return None
    principal = await call(context.auth.authenticate, token)
    return principal if principal is not None and principal.kind is kind else None


async def _bearer(context: ApiContext, header: str) -> Principal:
    """Resolve ``Authorization: Bearer`` to a kiosk principal.

    Args:
        context: The services.
        header: The header value.

    Returns:
        Principal: The kiosk display.

    Raises:
        ApiError: 401 for any other scheme, an unknown, expired, or revoked
            token, or a non-kiosk token.
    """
    scheme, _, value = header.strip().partition(" ")
    value = value.strip()
    if scheme.lower() == "bearer" and value.startswith("vkr_"):  # a partner node, ADR-024
        raise ApiError(
            403, "replication_only", "a replication token reaches only /api/v1/replication/"
        )
    if scheme.lower() == "bearer" and value.startswith("vkk_") and len(value) <= MAX_TOKEN_LENGTH:
        principal = await call(context.auth.authenticate, Secret(value))
        if principal is not None and principal.kind is PrincipalKind.KIOSK:
            return principal
    raise ApiError(401, "unauthenticated", "the token is not a valid kiosk token",
                   headers=UNAUTHENTICATED)  # fmt: skip


async def current_principal(
    request: Request, context: Annotated[ApiContext, Depends(get_context)]
) -> Principal | None:
    """Resolve the caller (cached per request by FastAPI).

    Args:
        request: The request.
        context: The services.

    Returns:
        Principal | None: The caller, or ``None`` for anonymous.

    Raises:
        ApiError: 401 for an invalid bearer token.
        StorageError: If the metadata store cannot be read.
    """
    if on_socket(request):
        return getattr(request.scope[PEER_KEY], "principal", None)
    header = request.headers.get("authorization")
    if header:
        return await _bearer(context, header)
    person = await _cookie(context, session_token(request), PrincipalKind.USER)
    return person or await _cookie(context, kiosk_token(request), PrincipalKind.KIOSK)


def require(permission: Permission) -> Callable[..., Awaitable[Principal]]:
    """Build a dependency that admits only principals whose role grants ``permission``.

    Args:
        permission: What the endpoint needs.

    Returns:
        Callable: The dependency, returning the ``Principal``.

    Raises:
        None
    """

    async def dependency(
        principal: Annotated[Principal | None, Depends(current_principal)],
    ) -> Principal:
        """Admit or refuse the caller.

        Args:
            principal: The caller.

        Returns:
            Principal: The admitted caller.

        Raises:
            ApiError: 401 when anonymous, 403 when the role lacks the permission.
        """
        if principal is None:
            raise ApiError(401, "unauthenticated", "sign in first", headers=UNAUTHENTICATED)
        _refuse(principal, permission)
        return principal

    return dependency


def require_fields(principal: Principal, changes: Iterable[str], own: frozenset[str]) -> None:
    """Refuse a whole change that names a field which the caller may not change (E.56 #16).

    Args:
        principal: The caller, admitted already.
        changes: The fields that the body names.
        own: The fields that this route leaves to an operator.

    Returns:
        None

    Raises:
        ApiError: 403 naming each field that needs the admin role.
    """
    closed = sorted(set(changes) - own)
    if not closed or allows(principal.role, Permission.ADMINISTER):
        return
    why = f"this needs the {_ROLE_FOR[Permission.ADMINISTER]} role"
    raise ApiError(403, "forbidden", f"{why}: {', '.join(closed)}",
                   fields=[FieldProblem(f"body.{name}", why) for name in closed])  # fmt: skip


def _refuse(principal: Principal, permission: Permission) -> None:
    """Refuse a caller whose role lacks a permission, naming the role it needs.

    Args:
        principal: The caller.
        permission: What the request needs.

    Returns:
        None

    Raises:
        ApiError: 403 when the role lacks the permission.
    """
    if not allows(principal.role, permission):
        raise ApiError(403, "forbidden", f"this needs the {_ROLE_FOR[permission]} role")


_ROLE_FOR = {Permission.VIEW: "viewer", Permission.SET_STATE: "operator",
             Permission.SET_ORDER: "operator", Permission.ANNOTATE: "operator",
             Permission.EDIT_PAGES: "operator",
             Permission.ADMINISTER: "admin"}  # fmt: skip
Viewer = Annotated[Principal, Depends(require(Permission.VIEW))]
Operator = Annotated[Principal, Depends(require(Permission.SET_STATE))]
Orderer = Annotated[Principal, Depends(require(Permission.SET_ORDER))]
Annotator = Annotated[Principal, Depends(require(Permission.ANNOTATE))]
PageEditor = Annotated[Principal, Depends(require(Permission.EDIT_PAGES))]
Admin = Annotated[Principal, Depends(require(Permission.ADMINISTER))]
