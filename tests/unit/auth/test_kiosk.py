"""Kiosk tokens: viewer role (ADR-040), no idle expiry, 30-day absolute expiry, revocation (E.12).

Dependencies:
    pytest; tests.unit.auth.auth_testkit.

Example:
    $ uv run pytest tests/unit/auth/test_kiosk.py
"""

from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.unit.auth.auth_testkit import SOURCE, AuthKit, full_disk
from vakr.adapters.memory.metadata_uow import MemoryUnitOfWork
from vakr.auth import AuthSettings, Permission, PrincipalKind, allows, auth_settings_from_config
from vakr.config.loader import EffectiveConfig
from vakr.credentials.secret import Secret
from vakr.domain.errors import DuplicateError, ValidationError
from vakr.domain.users import Role

US = timedelta(microseconds=1)


def test_e12_kiosk_token_is_viewer_without_idle_expiry() -> None:
    """E.12, ADR-040: a kiosk token views only, survives 29 idle days, and ends at exactly 30 days.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = AuthKit.create()
    issued = kit.services.kiosk.create("noc-wall", actor="alice", request_id="req-1")
    principal = kit.services.authenticate(issued.token)
    assert principal is not None
    assert (principal.kind, principal.name, principal.role) == (
        PrincipalKind.KIOSK, "kiosk:noc-wall", Role.VIEWER
    )  # fmt: skip
    assert not allows(principal.role, Permission.ADMINISTER)
    assert not allows(principal.role, Permission.SET_STATE)  # a wall display sets no state
    kit.clock.advance(timedelta(days=30) - US)
    assert kit.services.authenticate(issued.token) is not None  # no idle expiry
    kit.clock.advance(US)
    assert kit.services.authenticate(issued.token) is None
    assert kit.audit_actions() == [("kiosk.create", "success", "alice")]
    assert issued.token.reveal() not in kit.audit_text()


def test_kiosk_use_is_recorded_at_most_once_per_interval() -> None:
    """E.12: the last-used time is written on first use, then at most once a minute.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = AuthKit.create()
    issued = kit.services.kiosk.create("lobby", actor="alice")
    start = kit.clock.now_utc()
    kit.services.authenticate(issued.token)
    kit.clock.advance(timedelta(seconds=30))
    kit.services.authenticate(issued.token)
    (stored,) = kit.services.kiosk.tokens()
    assert stored.last_used_at == start


def test_kiosk_revoke_labels_and_limit() -> None:
    """E.12: revocation is immediate and audited; labels are unique; the count is bounded.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = AuthKit.create(AuthSettings(max_kiosk_tokens=2))
    wall = kit.services.kiosk.create("noc-wall", actor="alice")
    with pytest.raises(DuplicateError):
        kit.services.kiosk.create("noc-wall", actor="alice")
    with pytest.raises(ValidationError):
        kit.services.kiosk.create("bad\tlabel", actor="alice")
    kit.services.kiosk.create("lobby", actor="alice")
    with pytest.raises(ValidationError, match="at most 2"):
        kit.services.kiosk.create("third", actor="alice")
    assert kit.services.kiosk.revoke(wall.record.id, actor="alice")
    assert not kit.services.kiosk.revoke(wall.record.id, actor="alice")
    assert kit.services.authenticate(wall.token) is None
    assert [t.label for t in kit.services.kiosk.tokens()] == ["lobby"]
    assert kit.audit_actions()[-1] == ("kiosk.revoke", "success", "alice")
    assert "token_hash" not in repr(wall)
    assert wall.token.reveal() not in repr(wall)


def test_time_t14_audit_summaries_name_the_expiry_in_the_master_zone() -> None:
    """TIME-T14, SEC-018: a token's audit summary names its expiry in the master time zone.

    The records keep UTC (TIME-001); the summary is written once, for a
    person, so it carries the zone (ADR-039).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    berlin = EffectiveConfig({"time": {"timezone": "Europe/Berlin"}})
    assert auth_settings_from_config(berlin).zone == ZoneInfo("Europe/Berlin")
    assert AuthSettings().zone == ZoneInfo("America/New_York")
    kit = AuthKit.create(AuthSettings(zone=ZoneInfo("Europe/Berlin")))
    kit.services.kiosk.create("noc-wall", actor="alice")
    assert "created kiosk token noc-wall, expires 2026-11-19 10:00:00 CET" in kit.audit_text()
    kit = AuthKit.create()
    kit.services.replication.create("west", actor="alice")
    assert "created replication token west, expires 2027-10-20 05:00:00 EDT" in kit.audit_text()


def test_e12_storage_trouble_on_kiosk_use_keeps_the_display_signed_in(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """SEC-010, invariant 2, E.12: a failed last-used write is logged; the display still views.

    Args:
        monkeypatch: Breaks ``commit``.
        caplog: Captures the warning.

    Returns:
        None

    Raises:
        None
    """
    kit = AuthKit.create()
    issued = kit.services.kiosk.create("lobby", actor="alice")
    monkeypatch.setattr(MemoryUnitOfWork, "commit", full_disk)
    principal = kit.services.authenticate(issued.token)
    assert principal is not None
    assert principal.kind is PrincipalKind.KIOSK
    assert "could not record kiosk use" in caplog.text
    assert issued.token.reveal() not in caplog.text


def test_sec018_a_kiosk_token_revoked_during_setup_sets_up_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-006, SEC-018: a foreign token, or one revoked during setup, sets up no display.

    Args:
        monkeypatch: Revokes the token between the check and the setup.

    Returns:
        None

    Raises:
        None
    """
    kit = AuthKit.create()
    kiosk = kit.services.kiosk
    issued = kiosk.create("lobby", actor="alice")
    assert kiosk.exchange(Secret("vks_" + issued.token.reveal()[4:]), source=SOURCE) is None
    check = kiosk.validate

    def check_then_revoke(token: Secret) -> object:
        """Check the token, then let an admin revoke it.

        Args:
            token: The presented token.

        Returns:
            object: The principal the check found.

        Raises:
            None
        """
        principal = check(token)
        kiosk.revoke(issued.record.id, actor="alice")
        return principal

    monkeypatch.setattr(kiosk, "validate", check_then_revoke)
    assert kiosk.exchange(issued.token, source=SOURCE) is None
    assert ("kiosk.setup", "success", "kiosk:lobby") not in kit.audit_actions()
    assert kit.audit_actions()[-1] == ("kiosk.revoke", "success", "alice")
