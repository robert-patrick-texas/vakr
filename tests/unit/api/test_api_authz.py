"""AUTH-001: the role authorization matrix of every API v1 route (SEC-005, SEC-006, E.12, ADR-040).

Every route is called by every kind of caller: anonymous, a viewer, an
operator and an admin signed in with a cookie, a kiosk display with a bearer
token, and Unix-socket peers mapped to admin, operator, viewer, or refused.
A viewer and a kiosk view; an operator also sets a device's state and edits
custom pages (ADR-040, ADR-041); an admin does everything. The expected
decision comes from ``LEVELS``, which lists every route explicitly, so a
route added without a declared access level fails here. "Allowed" means
the request got past authorization: any answer but 401 and 403 (an unknown
UUID answers 404, which is fine).

Dependencies:
    tests.unit.api.api_testkit: The app over memory stores.

Example:
    $ uv run pytest tests/unit/api/test_api_authz.py
"""

import uuid

import pytest

from tests.unit.api.api_testkit import ApiKit
from tests.unit.auth.auth_testkit import new_password
from vakr.domain.users import Role

ANON, VIEW, STATE, ADMIN = "anonymous", "viewer", "operator", "admin"
REPL = "replication"  # MPOS-006: a vkr_ token only, and nothing else reaches it
LEVELS = {
    ("GET", "/api/v1/version"): VIEW,
    ("GET", "/api/v1/health/live"): ANON,
    ("GET", "/api/v1/health/ready"): ANON,
    ("GET", "/api/v1/health/detail"): VIEW,
    ("GET", "/api/v1/health/checks"): ADMIN,  # E.44 #18
    ("GET", "/api/v1/trouble"): VIEW,  # E.44 #15
    ("GET", "/api/v1/health/performance"): VIEW,  # E.45 #45
    ("GET", "/api/v1/metrics"): VIEW,  # OBS-005, OBS-T02: never anonymous
    ("GET", "/api/v1/replication/metadata/state"): REPL,
    ("GET", "/api/v1/replication/metadata"): REPL,
    ("GET", "/api/v1/replication/observations/state"): REPL,
    ("GET", "/api/v1/replication/observations"): REPL,
    ("GET", "/api/v1/replication/walks/{device_id}"): REPL,
    ("POST", "/api/v1/replication/operations"): REPL,  # E.85
    ("GET", "/api/v1/replication/operations"): REPL,  # E.85
    ("POST", "/api/v1/auth/login"): ANON,
    ("POST", "/api/v1/auth/logout"): ANON,
    ("GET", "/api/v1/auth/session"): VIEW,
    ("POST", "/api/v1/auth/kiosk"): ANON,
    ("POST", "/api/v1/auth/kiosk/forget"): ANON,
    ("GET", "/api/v1/kiosk-tokens"): ADMIN,
    ("POST", "/api/v1/kiosk-tokens"): ADMIN,
    ("DELETE", "/api/v1/kiosk-tokens/{kiosk_uuid}"): ADMIN,
    ("GET", "/api/v1/devices"): VIEW,
    ("GET", "/api/v1/devices/{device_uuid}"): VIEW,
    ("GET", "/api/v1/device-lookup"): VIEW,
    ("GET", "/api/v1/devices/{device_uuid}/interfaces"): VIEW,
    ("GET", "/api/v1/devices/{device_uuid}/history/reachability"): VIEW,
    ("GET", "/api/v1/devices/history/reachability"): VIEW,  # E.60
    ("GET", "/api/v1/latency"): VIEW,  # E.60
    ("GET", "/api/v1/settings/display"): VIEW,  # E.60: everybody reads it
    ("PATCH", "/api/v1/settings/display"): ADMIN,  # E.60
    ("GET", "/api/v1/site-summaries"): VIEW,  # E.60
    ("POST", "/api/v1/sites/{site_uuid}/devices/order"): STATE,  # E.60, SET_ORDER
    ("POST", "/api/v1/devices/{device_uuid}/rediscovery"): STATE,  # E.48
    ("POST", "/api/v1/devices/rediscovery"): STATE,  # E.48
    ("POST", "/api/v1/devices/check"): STATE,  # E.85
    ("GET", "/api/v1/devices/{device_uuid}/record"): VIEW,
    ("GET", "/api/v1/devices/{device_uuid}/hardware"): VIEW,
    ("GET", "/api/v1/devices/{device_uuid}/hardware/history"): VIEW,
    ("POST", "/api/v1/devices"): ADMIN,
    ("PATCH", "/api/v1/devices/{device_uuid}"): STATE,  # a comment: E.56 #15
    ("DELETE", "/api/v1/devices/{device_uuid}"): ADMIN,
    ("POST", "/api/v1/devices/move"): ADMIN,
    ("POST", "/api/v1/devices/retire"): ADMIN,
    ("POST", "/api/v1/devices/state"): STATE,  # ADR-040
    ("POST", "/api/v1/devices/collector"): STATE,  # ADR-042
    ("POST", "/api/v1/devices/batch"): ADMIN,  # E.45 #33
    ("GET", "/api/v1/credentials"): ADMIN,  # E.51: names, never a secret
    ("GET", "/api/v1/operations"): VIEW,
    ("GET", "/api/v1/operations/{operation_uuid}"): VIEW,
    ("POST", "/api/v1/operations/{operation_uuid}/cancel"): STATE,  # E.49
    ("GET", "/api/v1/interfaces"): VIEW,
    ("GET", "/api/v1/interfaces/{interface_uuid}"): VIEW,
    ("GET", "/api/v1/interfaces/{interface_uuid}/history/status"): VIEW,
    ("GET", "/api/v1/interfaces/{interface_uuid}/history/traffic"): VIEW,
    ("GET", "/api/v1/interfaces/{interface_uuid}/history/packets"): VIEW,
    ("GET", "/api/v1/interfaces/{interface_uuid}/history/errors"): VIEW,
    ("GET", "/api/v1/interfaces/{interface_uuid}/history/utilization"): VIEW,
    ("GET", "/api/v1/interfaces/history/traffic"): VIEW,  # DASH-001, E.52
    ("GET", "/api/v1/interfaces/history/packets"): VIEW,
    ("GET", "/api/v1/interfaces/history/errors"): VIEW,
    ("GET", "/api/v1/interfaces/history/volume"): VIEW,  # E.60
    ("GET", "/api/v1/interfaces/{interface_uuid}/identity-history"): VIEW,
    ("POST", "/api/v1/interfaces/{interface_uuid}/identity-resolution"): ADMIN,
    ("GET", "/api/v1/interfaces/{interface_uuid}/annotation"): VIEW,
    ("PATCH", "/api/v1/interfaces/{interface_uuid}/annotation"): STATE,  # E.56 #15
    ("POST", "/api/v1/interfaces/tags"): ADMIN,
    ("POST", "/api/v1/devices/{device_uuid}/interfaces/tier"): ADMIN,
    ("POST", "/api/v1/devices/{device_uuid}/interfaces/order"): STATE,  # E.49 #11
    ("GET", "/api/v1/identity-reviews"): VIEW,
    ("GET", "/api/v1/sites"): VIEW,
    ("GET", "/api/v1/sites/{site_uuid}"): VIEW,
    ("POST", "/api/v1/regions"): ADMIN,
    ("PATCH", "/api/v1/regions/{region_uuid}"): ADMIN,
    ("DELETE", "/api/v1/regions/{region_uuid}"): ADMIN,
    ("POST", "/api/v1/sites"): ADMIN,
    ("PATCH", "/api/v1/sites/{site_uuid}"): ADMIN,
    ("DELETE", "/api/v1/sites/{site_uuid}"): ADMIN,
    ("GET", "/api/v1/regions"): VIEW,
    ("GET", "/api/v1/regions/{region_uuid}"): VIEW,
    ("GET", "/api/v1/tags"): VIEW,
    ("GET", "/api/v1/groups"): VIEW,
    ("GET", "/api/v1/collectors"): VIEW,
    ("GET", "/api/v1/collectors/{collector_uuid}/health"): VIEW,
    ("GET", "/api/v1/collectors/records"): ADMIN,  # MPOS-012, E.89
    ("POST", "/api/v1/collectors/{collector_uuid}/retire"): ADMIN,
    ("POST", "/api/v1/collectors/{collector_uuid}/restore"): ADMIN,
    ("POST", "/api/v1/collectors/{collector_uuid}/start"): ADMIN,  # MPOS-013, E.90
    ("GET", "/api/v1/overview"): VIEW,
    ("GET", "/api/v1/rankings/utilization"): VIEW,
    ("GET", "/api/v1/rankings/errors"): VIEW,
    ("GET", "/api/v1/high-priority"): VIEW,
    ("GET", "/api/v1/wan-circuits"): VIEW,
    ("GET", "/api/v1/search"): VIEW,
    ("GET", "/api/v1/exports/interfaces/{interface_uuid}/history/{kind}"): VIEW,
    ("GET", "/api/v1/exports/devices/{device_uuid}/history/reachability"): VIEW,
    ("GET", "/api/v1/exports/rankings/{kind}"): VIEW,
    ("GET", "/api/v1/dashboards"): VIEW,
    ("POST", "/api/v1/dashboards"): STATE,  # E.61 #17
    ("GET", "/api/v1/dashboards/{dashboard_uuid}"): VIEW,
    ("PATCH", "/api/v1/dashboards/{dashboard_uuid}"): STATE,  # E.61 #17
    ("DELETE", "/api/v1/dashboards/{dashboard_uuid}"): STATE,  # E.61 #17
    ("GET", "/api/v1/dashboards/templates/{page}"): VIEW,
    ("GET", "/api/v1/dashboards/choices"): VIEW,
    ("GET", "/api/v1/dashboards/{dashboard_uuid}/sections/{number}"): VIEW,  # E.61 #13
    ("POST", "/api/v1/dashboards/preview"): VIEW,  # it stores nothing: E.81
    ("GET", "/api/v1/keywords"): ADMIN,
    ("POST", "/api/v1/keywords"): ADMIN,
    ("PATCH", "/api/v1/keywords/{keyword_uuid}"): ADMIN,
    ("DELETE", "/api/v1/keywords/{keyword_uuid}"): ADMIN,
    ("POST", "/api/v1/keywords/try"): ADMIN,
    ("GET", "/api/v1/dashboards/{dashboard_uuid}/view"): VIEW,
}
"""Every route and the least role it needs; the session route needs any caller."""
FILL = {"{kind}": "errors", "{page}": "overview", "{number}": "0",
        "{device_uuid}": str(uuid.uuid4()),
        "{interface_uuid}": str(uuid.uuid4()), "{collector_uuid}": str(uuid.uuid4()),
        "{kiosk_uuid}": str(uuid.uuid4()), "{operation_uuid}": str(uuid.uuid4()),
        "{dashboard_uuid}": str(uuid.uuid4()), "{site_uuid}": str(uuid.uuid4()),
        "{region_uuid}": str(uuid.uuid4()), "{keyword_uuid}": str(uuid.uuid4())}  # fmt: skip
QUERY = {
    "/api/v1/dashboards/{dashboard_uuid}/sections/{number}": {"version": "1"},
    "/api/v1/search": {"q": "core"},
    "/api/v1/device-lookup": {"key": "core"},
    "/api/v1/replication/operations": {"id": str(uuid.uuid4())},
}
BODY = {"/api/v1/interfaces/{interface_uuid}/identity-resolution":
        {"review_id": str(uuid.uuid4()), "decision": "map"},
        "/api/v1/auth/login": {"username": "nobody", "password": new_password()},
        "/api/v1/kiosk-tokens": {"label": "matrix-wall"},
        "/api/v1/dashboards": {"name": "matrix board"},
        "/api/v1/dashboards/preview": {"name": "matrix preview"},
        "/api/v1/dashboards/{dashboard_uuid}": {"version": 1},
        "/api/v1/keywords": {"text": "matrix", "match": "word", "tag": "matrix"},
        "/api/v1/keywords/{keyword_uuid}": {"text": "matrix", "match": "word", "tag": "matrix",
                                            "version": 1},
        "/api/v1/keywords/try": {"keyword": {"text": "matrix", "match": "word", "tag": "x"},
                                 "description": "matrix"},
        "/api/v1/devices": {"name": "matrix-device", "address": "192.0.2.200"},
        "/api/v1/devices/{device_uuid}": {"version": 1, "comment": "a note"},
        "/api/v1/devices/move": {"devices": [str(uuid.uuid4())], "site": None},
        "/api/v1/devices/retire": {"devices": [str(uuid.uuid4())]},
        "/api/v1/devices/rediscovery": {"devices": [str(uuid.uuid4())]},
        "/api/v1/devices/check": {"devices": [str(uuid.uuid4())]},
        "/api/v1/replication/operations": {"kind": "check", "devices": [str(uuid.uuid4())],
                                           "requested_by": "matrix"},
        "/api/v1/devices/state": {"devices": [str(uuid.uuid4())], "admin_state": "ping"},
        "/api/v1/devices/collector": {"devices": [str(uuid.uuid4())], "collector": "east",
                                      "mode": "ping"},
        "/api/v1/devices/batch": {"check_only": True,
                                  "devices": [{"name": "matrix-b", "address": "192.0.2.201"}]},
        "/api/v1/collectors/{collector_uuid}/retire": {"version": 1},
        "/api/v1/collectors/{collector_uuid}/restore": {"version": 1},
        "/api/v1/collectors/{collector_uuid}/start": {"version": 1, "mode": "off"},
        "/api/v1/sites": {"name": "matrix-site"},
        "/api/v1/regions": {"name": "matrix-region"},
        "/api/v1/regions/{region_uuid}": {"version": 1},
        "/api/v1/sites/{site_uuid}": {"version": 1},
        "/api/v1/interfaces/{interface_uuid}/annotation": {"version": 1},
        "/api/v1/interfaces/tags": {"interfaces": [str(uuid.uuid4())], "add": ["matrix"]},
        "/api/v1/devices/{device_uuid}/interfaces/tier": {"interfaces": [str(uuid.uuid4())],
                                                          "tier": "ignored"},
        "/api/v1/devices/{device_uuid}/interfaces/order": {"interfaces": {str(uuid.uuid4()): 1}},
        "/api/v1/settings/display": {"version": 1},
        "/api/v1/sites/{site_uuid}/devices/order": {
            "devices": {(one := str(uuid.uuid4())): 1}, "seen": {one: None}},
        }  # fmt: skip
OWN_SESSION = ("/api/v1/auth/logout", "/api/v1/auth/login", "/api/v1/auth/kiosk",
               "/api/v1/auth/kiosk/forget")  # fmt: skip
CALLERS = ("anonymous", "viewer", "operator", "admin", "kiosk", "socket-admin",
           "socket-operator", "socket-viewer", "socket-refused", "replication")  # fmt: skip
USERS = {"viewer": "vera", "operator": "olivia", "admin": "adam"}


def concrete(path: str) -> str:
    """Fill a route template with sample values.

    Args:
        path: The template.

    Returns:
        str: A callable URL path.

    Raises:
        None
    """
    for key, value in FILL.items():
        path = path.replace(key, value)
    return path


def expected(level: str, caller: str) -> bool:
    """Decide whether a caller may pass a route of ``level``.

    Args:
        level: ``anonymous``, ``viewer``, ``operator``, or ``admin``.
        caller: One of ``CALLERS``.

    Returns:
        bool: True when it may.

    Raises:
        None
    """
    if caller == "socket-refused":
        return False  # refused on every endpoint, even anonymous ones (E.12)
    if level == REPL:
        return caller == "replication"  # MPOS-006: only a vkr_ token
    if caller == "replication":
        return level == ANON  # the token reaches nothing outside /api/v1/replication
    if level in (ANON, VIEW):
        return level == ANON or caller != "anonymous"
    if level == STATE:
        return caller in ("operator", "admin", "socket-operator", "socket-admin")
    return caller in ("admin", "socket-admin")


@pytest.fixture(scope="module")
def kit() -> ApiKit:
    """Build one app with a viewer, an operator, an admin, and a kiosk token.

    Args:
        None

    Returns:
        ApiKit: The kit.

    Raises:
        None
    """
    built = ApiKit.create()
    built.add_user("vera", Role.VIEWER)
    built.add_user("olivia", Role.OPERATOR)
    built.add_user("adam", Role.ADMIN)
    return built


def test_auth001_every_route_has_a_declared_level(kit: ApiKit) -> None:
    """AUTH-001: the matrix covers exactly the app's routes, so none is unguarded by accident.

    Args:
        kit: The app.

    Returns:
        None

    Raises:
        None
    """
    paths = kit.app.openapi()["paths"]
    routes = {(method.upper(), path) for path, ops in paths.items() for method in ops}
    assert routes == set(LEVELS)


@pytest.mark.parametrize("caller", CALLERS)
def test_auth001_authorization_matrix(kit: ApiKit, caller: str) -> None:
    """AUTH-001, SEC-006: each caller passes exactly the routes its role allows.

    Args:
        kit: The app.
        caller: The kind of caller.

    Returns:
        None

    Raises:
        None
    """
    headers: dict[str, str] = {}
    if caller.startswith("socket"):
        role = {"socket-admin": Role.ADMIN, "socket-operator": Role.OPERATOR,
                "socket-viewer": Role.VIEWER}.get(caller)  # fmt: skip
        client = kit.socket_client(role)
    else:
        client = kit.client()
        if caller in USERS:
            assert kit.login(client, USERS[caller]).status_code == 200
            headers["X-CSRF-Token"] = client.get("/api/v1/auth/session").json()["csrf_token"]
        elif caller == "kiosk":
            headers["Authorization"] = f"Bearer {kit.kiosk_token(f'wall-{uuid.uuid4().hex[:8]}')}"
        elif caller == "replication":
            for old in kit.auth.replication.tokens():  # at most 10 exist; --count repeats this
                kit.auth.replication.revoke(old.id, actor="test")
            made = kit.auth.replication.create(f"peer-{uuid.uuid4().hex[:8]}", actor="test")
            headers["Authorization"] = f"Bearer {made.token.reveal()}"
    for (method, template), level in LEVELS.items():
        if template in OWN_SESSION and caller != "socket-refused":
            continue  # these change the caller's own session; test_api_auth(_kiosk) cover them
        url = concrete(template)
        response = client.request(method, url, params=QUERY.get(template),
                                  json=BODY.get(template), headers=headers)  # fmt: skip
        allowed = response.status_code not in (401, 403)
        assert allowed == expected(level, caller), (caller, method, template, response.text)
        if not allowed:
            assert set(response.json()) == {"code", "message", "request_id", "fields"}


def test_auth001_kiosk_is_viewer_and_session_route_names_each_caller(kit: ApiKit) -> None:
    """AUTH-001, E.12, ADR-040: who-am-I answers each kind of caller with its kind and role.

    Args:
        kit: The app.

    Returns:
        None

    Raises:
        None
    """
    token = kit.kiosk_token(f"lobby-{uuid.uuid4().hex[:8]}")
    kiosk = kit.client().get("/api/v1/auth/session", headers={"Authorization": f"Bearer {token}"})
    assert (kiosk.json()["kind"], kiosk.json()["role"], kiosk.json()["csrf_token"]) == (
        "kiosk", "viewer", None)  # fmt: skip
    local = kit.socket_client(Role.ADMIN).get("/api/v1/auth/session").json()
    assert (local["kind"], local["role"], local["name"]) == ("local", "admin", "local:tester")
    assert kit.client().get("/api/v1/auth/session").status_code == 401
    bogus = kit.client().get("/api/v1/devices", headers={"Authorization": "Bearer vks_x"})
    assert bogus.status_code == 401
    assert bogus.json()["code"] == "unauthenticated"
