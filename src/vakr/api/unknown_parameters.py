"""Refusing a query parameter that an endpoint does not declare (API-004, API-007, SEC-019).

An ignored parameter is a silent wrong answer: after a filter is renamed,
an old link with the old name would list everything. So every ``/api/v1``
endpoint answers 422 ``invalid_request`` and names the parameters it does
not know, beside the ones it takes.

``create_app`` calls ``refuse_unknown_parameters`` once, when the routes are
complete. For each route it reads the query parameters the route declares
(its own, its dependencies', and the fields of parameter models) and puts
one more dependency at the end of the route's list. FastAPI runs them in
order, so the CSRF and peer guards and the route's own authentication
answer first: a caller who may not use an endpoint learns nothing of its
parameters. The handler never runs for a refused request.

Plain Starlette routes are left alone: the OpenAPI document and the web
pages, which serve the same file whatever the query.

Dependencies:
    fastapi: Routes and their dependency trees.
    vakr.api.errors: The envelope.

Safety:
    The caller chooses the names, so at most ``MAX_FIELDS`` are echoed,
    each cut to ``MAX_NAME_SHOWN`` characters with control and formatting
    characters replaced. A value is never echoed or logged.

Example:
    >>> refusal(["colour"], ["cursor", "limit"]).message
    'this endpoint has no query parameter colour; it takes cursor, limit'
"""

from collections.abc import Awaitable, Callable, Sequence

from fastapi import Depends, FastAPI, Request
from fastapi.dependencies.models import Dependant
from fastapi.dependencies.utils import (
    get_flat_params,
    get_parameterless_sub_dependant,
    get_validation_alias,
)
from fastapi.routing import APIRoute, iter_route_contexts

from vakr.api.errors import MAX_FIELDS, ApiError, FieldProblem

MAX_NAME_SHOWN = 64
"""Characters of an unknown name shown in an answer (E.41)."""


def declared_parameters(dependant: Dependant) -> list[str]:
    """List the query parameters a route takes, in name order.

    Args:
        dependant: The route's dependency tree.

    Returns:
        list[str]: The names as a caller writes them.

    Raises:
        None
    """
    fields, waiting = [], [dependant]
    while waiting:
        current = waiting.pop()
        fields += current.query_params
        waiting += current.dependencies
    flat = get_flat_params(Dependant(query_params=fields))  # a parameter model becomes its fields
    return sorted({get_validation_alias(field) for field in flat})


def refusal(unknown: Sequence[str], declared: Sequence[str]) -> ApiError:
    """Build the answer to a request with unknown parameters.

    Args:
        unknown: The names the endpoint does not know, as sent.
        declared: The names it takes.

    Returns:
        ApiError: 422 ``invalid_request``.

    Raises:
        None
    """
    shown = ["".join(c if c.isprintable() else "?" for c in name[:MAX_NAME_SHOWN])
             for name in unknown[:MAX_FIELDS]]  # fmt: skip
    noun = "parameter" if len(shown) == 1 else "parameters"
    takes = ", ".join(declared) or "none"
    message = f"this endpoint has no query {noun} {', '.join(shown)}; it takes {takes}"
    fields = [FieldProblem(name, "not a parameter of this endpoint") for name in shown]
    return ApiError(422, "invalid_request", message, fields=fields)


def _guard(declared: Sequence[str]) -> Callable[[Request], Awaitable[None]]:
    """Build one route's check.

    Args:
        declared: The query parameters the route takes.

    Returns:
        Callable: The dependency.

    Raises:
        None
    """
    known = frozenset(declared)

    async def check(request: Request) -> None:
        """Refuse a request with a parameter the route does not take.

        Args:
            request: The request.

        Returns:
            None

        Raises:
            ApiError: 422 naming each unknown parameter.
        """
        unknown = [name for name in request.query_params if name not in known]
        if unknown:
            raise refusal(unknown, declared)

    return check


def refuse_unknown_parameters(app: FastAPI) -> None:
    """Make every API route of the app refuse parameters it does not declare.

    Call it once, after the last router is included.

    Args:
        app: The application.

    Returns:
        None

    Raises:
        None
    """
    for route in iter_route_contexts(app.routes):
        if isinstance(route.original_route, APIRoute):
            check = Depends(_guard(declared_parameters(route.dependant)))
            route.dependant.dependencies.append(
                get_parameterless_sub_dependant(depends=check, path=route.path_format or "")
            )
