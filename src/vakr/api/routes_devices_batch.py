"""Bulk add: check a list of devices, or add them all at once (E.45).

- ``POST /api/v1/devices/batch`` (admin): 1 to 500 lines of a name and a poll
  address, and the fields every device takes (site, credential, tags,
  groups, comment, state, interval, reachability). With ``check_only`` it
  answers 200 with every problem and writes nothing. Without it, it adds every
  device in one change and answers 201, or adds none and answers 422 naming
  each problem at ``body.devices[n].<field>`` or at a shared field.

The checks are those of ``vakr inventory import`` (E.38): a name or an
address in use, a name twice in the list, an address that is no address or
that the guardrails refuse, a site or a credential that does not exist. Each
device added has its own audit event, and the list one more (SEC-018). With
hirdir as the source, hirdir adds the devices: 409 ``refused``. On a peer
it is 409 ``peer_read_only`` (MPOS-003).

Dependencies:
    fastapi: Routing.
    vakr.inventory.edits.device_batch: ``DeviceBatch``.

Safety:
    Answers name the credential reference, never a secret (SEC-001). The list
    is bounded by its length and by ``api.max_body_bytes``.

Example:
    >>> sorted(r.path for r in router.routes)
    ['/devices/batch']
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, get_context
from vakr.api.edit_calls import edit_call
from vakr.api.errors import ErrorEnvelope, Responses, request_id_of
from vakr.api.principals import Admin
from vakr.api.routes_identity import principal_actor
from vakr.api.schemas_devices_batch import DeviceBatchIn, DeviceBatchOut, batch_json
from vakr.inventory.edits.device_batch import SHARED_KEYS, DeviceBatch

router = APIRouter(tags=["devices"])
Context = Annotated[ApiContext, Depends(get_context)]
REFUSALS: Responses = {409: {"model": ErrorEnvelope, "description": "hirdir adds, or a peer"}}


@router.post("/devices/batch", response_model=DeviceBatchOut, responses=REFUSALS,
             summary="Check or add many devices (admin; all or nothing)")  # fmt: skip
async def add_many(
    request: Request, body: DeviceBatchIn, principal: Admin, context: Context
) -> JSONResponse:
    """Check a list of devices, or add them all in one change (E.45).

    Args:
        request: The request, whose ID each audit event names (AUDIT-001).
        body: The lines, the shared fields, and ``check_only``.
        principal: The administrator.
        context: The services.

    Returns:
        JSONResponse: 200 ``DeviceBatchOut`` for a check; 201 when added.

    Raises:
        ApiError: 422 naming each problem when the add is refused; 409 ``refused``.
    """
    batch = DeviceBatch(context.metadata, context.clock, context.inventory_checks,
                        context.upstream)  # fmt: skip
    lines = [(d.name, d.address) for d in body.devices]
    shared = body.model_dump(mode="json", exclude_none=True, include=set(SHARED_KEYS))
    if body.check_only:
        found = await edit_call(batch.check, lines, shared)
        return JSONResponse(batch_json(body, found))
    done = await edit_call(batch.add, lines, shared, actor=principal_actor(principal),
                           request_id=request_id_of(request))  # fmt: skip
    return JSONResponse(batch_json(body, done), status_code=201)
