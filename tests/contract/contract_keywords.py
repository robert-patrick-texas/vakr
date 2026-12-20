"""Contract test: description keywords in the database (META-012, DB-003, E.48).

Subclass ``KeywordsContract`` in an adapter's test module; the
``metadata_uow_factory`` fixture there supplies units of work.

Dependencies:
    pytest: The fixture and raises.
    vakr.domain.keywords: The record.

Example:
    >>> KeywordsContract.__name__
    'KeywordsContract'
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from vakr.domain.enums import InterestClass
from vakr.domain.errors import ConflictError, DuplicateError, NotFoundError, ValidationError
from vakr.domain.ids import KeywordId
from vakr.domain.keywords import MatchKind, StoredKeyword
from vakr.ports.metadata import MetadataUnitOfWork

type Factory = Callable[[], MetadataUnitOfWork]

T0 = datetime(2026, 1, 5, 12, tzinfo=UTC)


def keyword(
    n: int, text: str, match: MatchKind = MatchKind.WORD, **fields: object
) -> StoredKeyword:
    """Build a keyword that gives Other unless ``fields`` say more.

    Args:
        n: Its UUID's number.
        text: Its text.
        match: How it matches.
        **fields: Fields to replace.

    Returns:
        StoredKeyword: The record.

    Raises:
        None
    """
    base = StoredKeyword(KeywordId(UUID(int=n)), text, match, False, InterestClass.SECONDARY,
                         None, False, False, T0, T0)  # fmt: skip
    return replace(base, **fields)


class KeywordsContract:
    """META-012, DB-003, E.48: the keyword store of every metadata backend."""

    def test_meta012_add_list_update_delete(self, metadata_uow_factory: Factory) -> None:
        """META-012, E.48: keywords list by match and text; a change moves the version.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        shut = keyword(2, "shutdown", MatchKind.CONTAINS, interest=InterestClass.IGNORED)
        ckt = keyword(1, "CKT[0-9]+", MatchKind.PATTERN, tag="circuit", interest=None)
        with metadata_uow_factory() as uow:
            uow.keywords.add(shut)
            uow.keywords.add(ckt)
            uow.commit()
        with metadata_uow_factory() as uow:
            assert uow.keywords.list_all(limit=10) == (shut, ckt)
            assert uow.keywords.list_all(limit=1) == (shut,)
            assert uow.keywords.count() == 2
            new = uow.keywords.update(replace(shut, match_case=True, updated_at=T0 + timedelta(1)))
            uow.commit()
        assert new.version == 2
        with metadata_uow_factory() as uow:
            assert uow.keywords.get(shut.id) == new
            assert uow.keywords.delete(ckt.id) == ckt
            assert uow.keywords.delete(ckt.id) is None
            uow.commit()
        with metadata_uow_factory() as uow:
            assert uow.keywords.list_all(limit=10) == (new,)

    def test_meta012_refuses_a_taken_text_a_stale_version_and_a_fixed_field(
        self, metadata_uow_factory: Factory
    ) -> None:
        """DB-003, E.48: one keyword per match kind and text; a stale change is a conflict.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        isp = keyword(1, "ISP")
        with metadata_uow_factory() as uow:
            uow.keywords.add(isp)
            uow.keywords.add(keyword(2, "ISP", MatchKind.CONTAINS))
            uow.commit()
        with metadata_uow_factory() as uow:
            with pytest.raises(DuplicateError):
                uow.keywords.add(keyword(3, "ISP"))
            with pytest.raises(DuplicateError):
                uow.keywords.add(keyword(1, "WAN"))
            with pytest.raises(ValidationError):
                uow.keywords.add(replace(keyword(4, "WAN"), version=2))
            with pytest.raises(ConflictError):
                uow.keywords.update(replace(isp, version=5))
            with pytest.raises(ValidationError):
                uow.keywords.update(replace(isp, created_at=T0 - timedelta(1)))
            with pytest.raises(NotFoundError):
                uow.keywords.update(keyword(9, "LAN"))
