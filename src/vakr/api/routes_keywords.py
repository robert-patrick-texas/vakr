"""Description keywords: list, add, change, remove and try (META-012, E.48).

- ``GET /api/v1/keywords`` (admin): every keyword in force, packaged, from
  the configuration files and from the database, each with how many
  interfaces it matches now.
- ``POST /api/v1/keywords`` (admin): add one; 201.
- ``PATCH /api/v1/keywords/{id}`` (admin): change one; the body carries the
  ``version``, and a stale one is 409 ``conflict`` (DB-003).
- ``DELETE /api/v1/keywords/{id}`` (admin): remove one.
- ``POST /api/v1/keywords/try`` (admin): what a keyword would match in a
  description; nothing is stored.

A change counts at once: the interfaces are worked out again from their stored
descriptions, in batches, off the event loop (``vakr.keywords.apply``). Writes
are audited with the caller (SEC-018) and, over the cookie, need the CSRF token.

Dependencies:
    fastapi: Routing.
    vakr.keywords: ``KeywordService``.

Safety:
    Answers carry keywords and counts only. A bad or unsafe pattern is 422 with
    the field and the reason, and is never compiled without the safety checks.

Example:
    >>> sorted({r.path for r in router.routes})[0]
    '/keywords'
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.errors import ErrorEnvelope, Responses, request_id_of
from vakr.api.principals import Admin
from vakr.api.schemas_keywords import (
    KeywordIn,
    KeywordList,
    KeywordOut,
    KeywordPatch,
    KeywordSaved,
    KeywordTried,
    KeywordTry,
)
from vakr.domain.ids import KeywordId
from vakr.domain.keywords import MAX_STORED_KEYWORDS, StoredKeyword
from vakr.keywords import KeywordService
from vakr.keywords.drafts import try_text

router = APIRouter(tags=["interfaces"])
Context = Annotated[ApiContext, Depends(get_context)]
WRITES: Responses = {
    404: {"model": ErrorEnvelope, "description": "no such keyword"},
    409: {"model": ErrorEnvelope, "description": "the text is taken, or a stale version"},
}


def _service(context: ApiContext) -> KeywordService:
    """Return the keyword service over the process's metadata store.

    Args:
        context: The services.

    Returns:
        KeywordService: A stateless service; cheap to build per request.

    Raises:
        None
    """
    return KeywordService(context.metadata, context.clock, context.keywords)


def _saved(stored: StoredKeyword, changed: int) -> JSONResponse:
    """Answer a stored keyword and the count of interfaces that changed.

    Args:
        stored: The keyword.
        changed: Interfaces moved by the change.

    Returns:
        JSONResponse: ``KeywordSaved``.

    Raises:
        None
    """
    out = KeywordOut.of_stored(stored)
    return JSONResponse(KeywordSaved(keyword=out, changed=changed).model_dump(mode="json"))


@router.get("/keywords", response_model=KeywordList, summary="Keywords in force (admin)")
async def keywords(_: Admin, context: Context) -> JSONResponse:
    """List every keyword in force with how many interfaces each matches now.

    Args:
        _: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``KeywordList``.

    Raises:
        StorageError: If the store cannot be read (503).
    """
    rows = await call(_service(context).rows)
    answer = KeywordList(rows=[KeywordOut.of(r) for r in rows], limit=MAX_STORED_KEYWORDS)
    return JSONResponse(answer.model_dump(mode="json"))


@router.post("/keywords", status_code=201, response_model=KeywordSaved, responses=WRITES,
             summary="Add a keyword (admin)")  # fmt: skip
async def create(request: Request, body: KeywordIn, principal: Admin,
                 context: Context) -> JSONResponse:  # fmt: skip
    """Add a keyword and apply it at once (SEC-018: audited with the administrator).

    Args:
        request: The request.
        body: The keyword.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: 201 ``KeywordSaved``.

    Raises:
        ValidationError: A bad field, an unsafe pattern, or the limit (422).
        DuplicateError: The match kind and text are taken (409).
    """
    stored, changed = await call(_service(context).create, body.draft(), actor=principal.name,
                                 request_id=request_id_of(request))  # fmt: skip
    answer = _saved(stored, changed)
    answer.status_code = 201
    return answer


@router.patch("/keywords/{keyword_uuid}", response_model=KeywordSaved, responses=WRITES,
              summary="Change a keyword (admin; carries its version)")  # fmt: skip
async def change(request: Request, keyword_uuid: UUID, body: KeywordPatch, principal: Admin,
                 context: Context) -> JSONResponse:  # fmt: skip
    """Change a keyword, if nobody changed it since ``body.version`` (DB-003).

    Args:
        request: The request.
        keyword_uuid: The keyword.
        body: The whole keyword and its version.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``KeywordSaved``, one version later.

    Raises:
        NotFoundError: An unknown keyword (404).
        ConflictError: A stale version (409).
        ValidationError, DuplicateError: As for ``POST`` (422, 409).
    """
    stored, changed = await call(_service(context).update, KeywordId(keyword_uuid), body.draft(),
                                 version=body.version, actor=principal.name,
                                 request_id=request_id_of(request))  # fmt: skip
    return _saved(stored, changed)


@router.delete("/keywords/{keyword_uuid}", response_model=KeywordSaved, responses=WRITES,
               summary="Remove a keyword (admin)")  # fmt: skip
async def delete(request: Request, keyword_uuid: UUID, principal: Admin,
                 context: Context) -> JSONResponse:  # fmt: skip
    """Remove a keyword and apply the rest at once.

    Args:
        request: The request.
        keyword_uuid: The keyword.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: ``KeywordSaved`` with what was removed.

    Raises:
        NotFoundError: An unknown keyword (404).
    """
    gone, changed = await call(_service(context).delete, KeywordId(keyword_uuid),
                               actor=principal.name, request_id=request_id_of(request))  # fmt: skip
    return _saved(gone, changed)


@router.post("/keywords/try", response_model=KeywordTried,
             summary="Try a keyword on a description (admin; stores nothing)")  # fmt: skip
async def try_keyword(body: KeywordTry, _: Admin) -> JSONResponse:
    """Tell what a keyword would match in a description; nothing is stored or audited.

    Args:
        body: The keyword and the description.
        _: The administrator.

    Returns:
        JSONResponse: ``KeywordTried``.

    Raises:
        ValidationError: A bad field or an unsafe pattern (422).
    """
    found = await call(try_text, body.keyword.draft(), body.description)
    return JSONResponse(KeywordTried(matched=found is not None, found=found).model_dump())
