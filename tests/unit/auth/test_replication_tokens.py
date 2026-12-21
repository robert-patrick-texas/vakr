"""Replication tokens: what a partner node may present, the bound, revocation (MPOS-006, E.13).

Covers the decisions of ``ReplicationTokenService``: only a live
replication token admits a partner; a session or kiosk token never does; at
most ``MAX_TOKENS`` exist; storage trouble while recording use never
refuses a pull.

Dependencies:
    pytest; tests.unit.auth.auth_testkit (memory adapter, manual clock).

Example:
    $ uv run pytest tests/unit/auth/test_replication_tokens.py
"""

from datetime import timedelta

import pytest

from tests.unit.auth.auth_testkit import AuthKit, full_disk
from vakr.adapters.memory.metadata_uow import MemoryUnitOfWork
from vakr.auth.replication_tokens import MAX_TOKENS
from vakr.credentials.secret import Secret
from vakr.domain.errors import ValidationError
from vakr.domain.ids import KioskTokenId, new_id


def test_mpos006_only_a_live_replication_token_admits_a_partner() -> None:
    """MPOS-006, SEC-006: session and kiosk tokens never admit a partner; expiry ends a token.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = AuthKit.create()
    replication = kit.services.replication
    issued = replication.create("west", actor="alice", lifetime=timedelta(days=1))
    partner = replication.validate(issued.token)
    assert partner is not None
    assert (partner.token_id, partner.label) == (issued.record.id, "west")
    kiosk = kit.services.kiosk.create("lobby", actor="alice")
    body = issued.token.reveal().split("_", 1)[1]
    for foreign in (kiosk.token, Secret("vks_" + body), Secret(""), Secret("Bearer " + body)):
        assert replication.validate(foreign) is None
    assert kit.services.authenticate(issued.token) is None  # never a session or a display
    kit.clock.advance(timedelta(days=1))
    assert replication.validate(issued.token) is None


def test_e13_use_is_recorded_at_most_once_a_minute_and_lifetimes_are_bounded() -> None:
    """E.13: a lifetime is 1 to 730 days; use is written on first use, then once a minute at most.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = AuthKit.create()
    replication = kit.services.replication
    for days in (0, 731):
        with pytest.raises(ValidationError, match="lifetime must be 1 to 730 days"):
            replication.create("west", actor="alice", lifetime=timedelta(days=days))
    issued = replication.create("west", actor="alice")
    first = kit.clock.now_utc()
    assert replication.validate(issued.token) is not None
    kit.clock.advance(timedelta(seconds=59))
    assert replication.validate(issued.token) is not None
    (stored,) = replication.tokens()
    assert stored.last_used_at == first
    kit.clock.advance(timedelta(seconds=1))
    assert replication.validate(issued.token) is not None
    (stored,) = replication.tokens()
    assert stored.last_used_at == kit.clock.now_utc()


def test_e13_tokens_are_bounded_and_revoking_an_unknown_one_changes_nothing() -> None:
    """E.13, SEC-018: at most MAX_TOKENS exist; revoking a token that is gone audits nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = AuthKit.create()
    replication = kit.services.replication
    made = [replication.create(f"node-{n}", actor="alice") for n in range(MAX_TOKENS)]
    with pytest.raises(ValidationError, match=f"at most {MAX_TOKENS}"):
        replication.create("one-more", actor="alice")
    assert len(replication.tokens()) == MAX_TOKENS
    assert replication.revoke(made[0].record.id, actor="alice")
    assert replication.validate(made[0].token) is None
    audited = len(kit.audit_actions())
    assert not replication.revoke(made[0].record.id, actor="alice")
    assert not replication.revoke(new_id(KioskTokenId), actor="alice")
    assert len(kit.audit_actions()) == audited
    replication.create("one-more", actor="alice")  # the revoked one made room


def test_mpos006_storage_trouble_on_use_still_admits_the_partner(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Invariant 2: a failed last-used write is logged; the partner's pull is still admitted.

    Args:
        monkeypatch: Breaks ``commit``.
        caplog: Captures the warning.

    Returns:
        None

    Raises:
        None
    """
    kit = AuthKit.create()
    issued = kit.services.replication.create("west", actor="alice")
    monkeypatch.setattr(MemoryUnitOfWork, "commit", full_disk)
    assert kit.services.replication.validate(issued.token) is not None
    assert "could not record replication token use" in caplog.text
    assert issued.token.reveal() not in caplog.text
