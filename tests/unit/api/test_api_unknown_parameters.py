"""API-004, API-007, API-T03: an endpoint refuses a query parameter it does not declare.

Every route of the checked-in OpenAPI document gets one unknown parameter
from a caller who may use it: the answer is 422 ``invalid_request``, names
the parameter and the names the endpoint takes, and never shows the value.
Authorization, CSRF, and the peer guard answer first, so a refused caller
learns nothing of an endpoint's parameters. What the API echoes is bounded.

Dependencies:
    tests.unit.api.api_testkit: The app over memory stores.
    docs/api/openapi.json: The routes and their parameters (API-008 keeps it current).

Example:
    $ uv run pytest tests/unit/api/test_api_unknown_parameters.py
"""

import json
import uuid
from pathlib import Path
from typing import Annotated, Any

import pytest
from fastapi import APIRouter, Depends, FastAPI, Header, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel

from tests.unit.api.api_testkit import ApiKit
from tests.unit.api.web_testkit import fake_build
from vakr.api.app import create_app
from vakr.api.error_handlers import install_handlers
from vakr.api.openapi import ANONYMOUS_PATHS
from vakr.api.unknown_parameters import MAX_NAME_SHOWN, refuse_unknown_parameters
from vakr.api.web import mount_web
from vakr.client.status import DEVICES, LOOKUP, list_query
from vakr.config.node import NodeSettings
from vakr.domain.enums import StatusBucket
from vakr.domain.ids import CollectorId
from vakr.domain.users import Role
from vakr.query import DeviceListRequest, FreshnessFilter

DOCUMENT = Path(__file__).parents[3] / "docs/api/openapi.json"
OPERATIONS: dict[tuple[str, str], dict[str, Any]] = {
    (method.upper(), path): operation
    for path, operations in json.loads(DOCUMENT.read_text(encoding="utf-8"))["paths"].items()
    for method, operation in operations.items()
}
PARTNER_SENDS = {
    "/api/v1/replication/metadata": {"kind", "cursor", "limit"},
    "/api/v1/replication/observations": {"collector", "after", "limit"},
}
"""What a partner node of an earlier release sends: the two nodes are updated one by one."""
TOKENLESS = ANONYMOUS_PATHS | {"/api/v1/auth/logout"}
"""Routes a plain web client may call; the local socket refuses the sign-in ones."""
VALUE = "do-not-echo-me"


@pytest.fixture(scope="module")
def kit() -> ApiKit:
    """Build one app with an operator and an admin.

    Args:
        None

    Returns:
        ApiKit: The kit.

    Raises:
        None
    """
    built = ApiKit.create()
    built.add_user("olivia", Role.OPERATOR)
    built.add_user("adam", Role.ADMIN)
    return built


def concrete(path: str) -> str:
    """Fill a route template with values its path parameters accept.

    Args:
        path: The template.

    Returns:
        str: A callable URL path.

    Raises:
        None
    """
    filled = [("errors" if part == "{kind}" else str(uuid.uuid4())) if part[:1] == "{" else part
              for part in path.split("/")]  # fmt: skip
    return "/".join(filled)


def declared(operation: dict[str, Any]) -> list[str]:
    """Return the query parameters an operation documents, in name order.

    Args:
        operation: An OpenAPI operation.

    Returns:
        list[str]: The names.

    Raises:
        None
    """
    return sorted(p["name"] for p in operation.get("parameters", ()) if p["in"] == "query")


def admitted(kit: ApiKit, path: str) -> tuple[TestClient, dict[str, str]]:
    """Return a client, and its headers, that may use the route.

    Args:
        kit: The app.
        path: The route's template.

    Returns:
        tuple[TestClient, dict[str, str]]: A partner node for the replication routes, a
        plain web client for the routes without a role, else the local admin.

    Raises:
        None
    """
    if path.startswith("/api/v1/replication/"):
        made = kit.auth.replication.create(f"peer-{uuid.uuid4().hex[:8]}", actor="test")
        return kit.client(), {"Authorization": f"Bearer {made.token.reveal()}"}
    return (kit.client() if path in TOKENLESS else kit.socket_client(Role.ADMIN)), {}


@pytest.mark.parametrize(("method", "path"), OPERATIONS, ids=[" ".join(key) for key in OPERATIONS])
def test_api004_every_endpoint_refuses_an_unknown_parameter(
    kit: ApiKit, method: str, path: str
) -> None:
    """API-004, API-T03: 422 names the parameter and the documented ones, never the value.

    Args:
        kit: The app.
        method: HTTP method.
        path: Route template.

    Returns:
        None

    Raises:
        None
    """
    client, headers = admitted(kit, path)
    body = None if method == "GET" else {}
    answer = client.request(method, concrete(path), params={"colour": VALUE}, json=body,
                            headers=headers)  # fmt: skip
    found = answer.json()
    assert (answer.status_code, found["code"]) == (422, "invalid_request"), found
    assert found["fields"] == [{"field": "colour", "message": "not a parameter of this endpoint"}]
    names = declared(OPERATIONS[method, path])
    takes = f"it takes {', '.join(names)}" if names else "it takes none"
    assert found["message"] == f"this endpoint has no query parameter colour; {takes}"
    assert VALUE not in answer.text


def test_api004_a_refused_write_changes_nothing(kit: ApiKit) -> None:
    """API-004: a write with an unknown parameter is refused before it runs.

    Args:
        kit: The app.

    Returns:
        None

    Raises:
        None
    """
    client = kit.socket_client(Role.ADMIN)
    site = {"name": "sat9"}
    assert client.post("/api/v1/sites", params={"dry_run": "1"}, json=site).status_code == 422
    assert client.get("/api/v1/sites").json()["items"] == []
    assert client.post("/api/v1/sites", json=site).status_code == 201


def test_api004_authorization_comes_before_the_parameters(kit: ApiKit) -> None:
    """API-004, SEC-006: a caller who may not use an endpoint learns nothing of its parameters.

    Args:
        kit: The app.

    Returns:
        None

    Raises:
        None
    """
    kiosk = kit.client(headers={"Authorization": f"Bearer {kit.kiosk_token()}"})
    browser = kit.client()
    assert kit.login(browser, "adam").status_code == 200
    foreign = kit.client(headers={"Sec-Fetch-Site": "cross-site"})
    anyone, operator, body = kit.client(), kit.socket_client(Role.OPERATOR), {"label": "wall"}
    tokens = "/api/v1/kiosk-tokens?colour=x"
    answers = [
        (401, "unauthenticated", anyone.get("/api/v1/devices?colour=x")),
        (401, "unauthenticated", anyone.get("/api/v1/auth/session?colour=x")),
        (401, "unauthenticated", anyone.get("/api/v1/replication/metadata?colour=x")),
        (403, "forbidden", operator.get(tokens)),
        (403, "forbidden", kiosk.post(tokens, json=body)),
        (403, "csrf_failed", browser.post(tokens, json=body)),
        (403, "cross_site", foreign.post("/api/v1/auth/login?colour=x", json=body)),
    ]
    for status, code, answer in answers:
        assert (answer.status_code, answer.json()["code"]) == (status, code), answer.text
        assert "colour" not in answer.text


def test_api004_a_peer_names_its_primary_before_the_parameters(
    kit: ApiKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """API-004, MPOS-003: a write on a peer is 409 ``peer_read_only``, whatever its parameters.

    Args:
        kit: The app.
        monkeypatch: Makes the node a peer.

    Returns:
        None

    Raises:
        None
    """
    peer = NodeSettings(role="peer", position="west", primary_url="https://vakr-east.example.com")
    monkeypatch.setattr(kit.context, "node", peer)
    answer = kit.socket_client(Role.ADMIN).post("/api/v1/sites", params={"colour": "x"}, json={})
    assert (answer.status_code, answer.json()["code"]) == (409, "peer_read_only")
    assert "colour" not in answer.text


@pytest.mark.parametrize("query", ["limit=5&search=core", "search=", "limit=5&limit=6", "",
                                   "bucket=active&bucket=offline"])  # fmt: skip
def test_api004_declared_parameters_still_pass(kit: ApiKit, query: str) -> None:
    """API-004: a known parameter passes, also when it is empty or repeated.

    Args:
        kit: The app.
        query: The query string.

    Returns:
        None

    Raises:
        None
    """
    answer = kit.socket_client(Role.OPERATOR).get(f"/api/v1/devices?{query}")
    assert answer.status_code == 200, answer.text


def test_api004_vakrs_own_clients_send_only_declared_parameters() -> None:
    """API-004, MPOS-003, MPOS-004: ``vakr status``, the TUI, and an older partner stay served.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    every = DeviceListRequest("core", frozenset(StatusBucket), offset=100, include_retired=True,
                              freshness=frozenset(FreshnessFilter),
                              collector=CollectorId(uuid.uuid4()))  # fmt: skip
    sent = {DEVICES: {name for name, _ in list_query(every)}, LOOKUP: {"key"}} | PARTNER_SENDS
    for path, names in sent.items():
        assert names <= set(declared(OPERATIONS["GET", path])), path
    assert len(sent[DEVICES]) == 8  # each option of the request sends its parameter


def test_api004_echoed_names_are_bounded_and_printable(kit: ApiKit) -> None:
    """API-004, SEC-019: 20 names of 64 characters at most, without control characters.

    Args:
        kit: The app.

    Returns:
        None

    Raises:
        None
    """
    client = kit.socket_client(Role.OPERATOR)
    many = client.get("/api/v1/tags", params={f"{n:03}" + "x" * 500: VALUE for n in range(50)})
    shown = [f["field"] for f in many.json()["fields"]]
    assert shown == [f"{n:03}" + "x" * (MAX_NAME_SHOWN - 3) for n in range(20)]
    assert len(many.text) < 4096
    assert VALUE not in many.text
    escape = client.get("/api/v1/tags?a%1B%5B2J%E2%80%AEb=1&c=2&limit=0").json()
    assert [f["field"] for f in escape["fields"]] == ["a?[2J?b", "c"]
    assert escape["message"].startswith("this endpoint has no query parameters a?[2J?b, c; ")


def test_api004_names_come_from_nested_dependencies_models_and_aliases() -> None:
    """API-004: all that a route declares is accepted; a header's name is not a parameter.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    class Page(BaseModel):
        """A parameter model."""

        size: int = 1

    def inner(deep: str = "") -> str:
        """Declare a parameter two levels down.

        Args:
            deep: Any text.

        Returns:
            str: The text.

        Raises:
            None
        """
        return deep

    def outer(
        _: Annotated[str, Depends(inner)], range_: Annotated[str, Query(alias="range")] = ""
    ) -> str:
        """Declare an aliased parameter beside a dependency of its own.

        Args:
            _: The inner dependency.
            range_: Any text.

        Returns:
            str: The text.

        Raises:
            None
        """
        return range_

    router = APIRouter()

    @router.get("/things/{item}")
    def things(
        item: str,
        page: Annotated[Page, Query()],
        _: Annotated[str, Depends(outer)],
        trace: Annotated[str, Header()] = "",
    ) -> str:
        """Answer the path parameter.

        Args:
            item: Any text.
            page: The parameter model.
            _: The outer dependency.
            trace: A header.

        Returns:
            str: The path parameter and the page size.

        Raises:
            None
        """
        return f"{item}{page.size}{trace}"

    app = FastAPI()
    install_handlers(app)
    app.include_router(router)
    refuse_unknown_parameters(app)
    client = TestClient(app)
    assert client.get("/things/a?size=2&deep=x&range=7d").json() == "a2"
    for name in ("range_", "trace", "item", "page", "Size"):
        answer = client.get("/things/a", params={name: "1"})
        assert answer.status_code == 422, name
        assert answer.json()["message"].endswith("; it takes deep, range, size")


def test_api004_other_paths_ignore_the_query_as_before(tmp_path: Path) -> None:
    """API-004: web pages, the OpenAPI document, and unknown paths keep their answers.

    Args:
        tmp_path: Temporary directory.

    Returns:
        None

    Raises:
        None
    """
    client = TestClient(create_app(web=mount_web(fake_build(tmp_path))))
    assert client.get("/kiosk/rotate?pages=overview&colour=x").status_code == 200
    assert client.get("/api/v1/openapi.json?colour=x").status_code == 200
    assert client.get("/api/v1/nowhere?colour=x").status_code == 404
    assert client.delete("/api/v1/devices?colour=x").status_code == 405
