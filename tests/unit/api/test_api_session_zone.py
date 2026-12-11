"""Every session answer names the master time zone, so the browser never uses its own (TIME-T03).

The web UI reads the zone from the answers it loads on every page: the
sign-in answer and ``GET /api/v1/auth/session`` for a person, the kiosk
exchange and the same session read for a wall display (TIME-003,
ADR-039). Times in the answers stay UTC (TIME-004).

Dependencies:
    tests.unit.api.api_testkit: The app over memory stores.

Example:
    $ uv run pytest tests/unit/api/test_api_session_zone.py
"""

from dataclasses import replace

from tests.unit.api.api_testkit import ApiKit
from vakr.domain.users import Role

SESSION = "/api/v1/auth/session"
KIOSK = "/api/v1/auth/kiosk"


def test_time_t03_every_session_answer_names_the_master_zone() -> None:
    """TIME-T03, TIME-003, TIME-004: login, session, kiosk exchange; expiry stays UTC.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    assert kit.context.settings.timezone == "America/New_York"  # the default
    kit.context.settings = replace(kit.context.settings, timezone="Europe/Berlin")
    kit.add_user("alice", Role.OPERATOR)
    person = kit.client()
    login = kit.login(person, "alice")
    assert login.json()["timezone"] == "Europe/Berlin"
    who = person.get(SESSION).json()
    assert who["timezone"] == "Europe/Berlin"
    assert who["expires_at"].endswith("Z")
    display = kit.client()
    exchange = display.post(KIOSK, json={"token": kit.kiosk_token()})
    assert exchange.json()["timezone"] == "Europe/Berlin"
    assert display.get(SESSION).json()["timezone"] == "Europe/Berlin"
