"""CSRF for browsers: refuse cross-site and token-less state changes (SEC-011, AUTH-003).

``csrf_guard`` runs for every request under ``/api/v1``. A state-changing
request (anything but GET, HEAD, OPTIONS) over TCP is refused with 403 when
the browser says it is cross-site (``Sec-Fetch-Site``) or names another
``Origin`` than the ``Host`` it was sent to, and, when a session cookie
authenticated it, unless ``X-CSRF-Token`` carries the session's token. The
login itself has no session yet; JSON-only bodies and the origin checks
protect it, as they protect the kiosk exchange and ``forget``. Socket and
bearer callers send no cookie, so CSRF cannot apply; a kiosk cookie is
``SameSite=Strict`` and its viewer role changes nothing.

Dependencies:
    fastapi: The request.
    vakr.api.principals: Where the session cookie is and who sent it.

Safety:
    The token is compared by the auth services; it is never logged or echoed.

Example:
    >>> CSRF_HEADER
    'X-CSRF-Token'
"""

from urllib.parse import urlsplit

from fastapi import Request

from vakr.api.context import call, get_context
from vakr.api.errors import ApiError
from vakr.api.principals import on_socket, session_token
from vakr.auth import PrincipalKind

CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CSRF_EXEMPT = frozenset({"/api/v1/auth/login", "/api/v1/auth/kiosk", "/api/v1/auth/kiosk/forget"})
"""State-changing routes that need no session; the origin checks still apply."""
_SAME_SITE = frozenset({"same-origin", "none"})


def _cross_site(request: Request) -> bool:
    """Tell whether the browser reports a cross-site or cross-origin request.

    Args:
        request: The request.

    Returns:
        bool: True when ``Sec-Fetch-Site`` is cross-site or same-site, or
        ``Origin`` names another host than ``Host``.

    Raises:
        None
    """
    site = request.headers.get("sec-fetch-site")
    if site is not None and site.lower() not in _SAME_SITE:
        return True
    origin = request.headers.get("origin")
    if origin is None:
        return False
    host = request.headers.get("host", "").lower()
    return origin == "null" or urlsplit(origin).netloc.lower() != host


async def csrf_guard(request: Request) -> None:
    """Refuse cross-site and token-less state changes from browsers (SEC-011, AUTH-003).

    Runs for every ``/api/v1`` route. It touches the database only for a
    state-changing request that carries a session cookie, which is the one
    case CSRF is about; reads and socket, kiosk, and anonymous calls pass
    through untouched.

    Args:
        request: The request.

    Returns:
        None

    Raises:
        ApiError: 403 ``cross_site`` or ``csrf_failed``.
    """
    if request.method in SAFE_METHODS or on_socket(request):
        return
    if _cross_site(request):
        raise ApiError(403, "cross_site", "cross-site requests may not change anything")
    token = session_token(request)
    if request.url.path in CSRF_EXEMPT or token is None or request.headers.get("authorization"):
        return  # no cookie authenticates this request, so there is nothing to forge
    principal = await call(get_context(request).auth.authenticate, token)
    if principal is None or principal.kind is not PrincipalKind.USER or not principal.session_id:
        return  # an invalid cookie authenticates nothing; the route answers 401 if it needs a user
    if not get_context(request).auth.csrf.verify(principal.session_id,
                                                 request.headers.get(CSRF_HEADER)):  # fmt: skip
        raise ApiError(403, "csrf_failed",
                       f"the {CSRF_HEADER} header is missing or does not match the session; "
                       "read it from GET /api/v1/auth/session")  # fmt: skip
