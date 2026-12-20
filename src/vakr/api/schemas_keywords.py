"""API shapes of description keywords (META-012, E.48).

The list answers every keyword in force, from the packaged list, the
configuration files and the database, each with its source and how many
interfaces it matches now. Only the database's keywords carry an ``id`` and a
``version``, and only they can be changed.

Dependencies:
    pydantic: Models and bounds.
    vakr.domain.keywords, vakr.keywords: The record and the list rows.

Safety:
    Bounds come from ``vakr.domain.keywords`` and ``vakr.policy.regex_safety``.
    A keyword is untrusted text: the web UI shows it as text, never as markup.

Example:
    >>> KeywordIn(text="shutdown", match="contains", interest="ignored").match_case
    False
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.domain.enums import InterestClass
from vakr.domain.keywords import MAX_KEYWORD_PATTERN, MatchKind, StoredKeyword
from vakr.keywords import KeywordDraft, KeywordRow
from vakr.policy.regex_safety import MAX_INPUT_LENGTH

_STRICT = ConfigDict(extra="forbid")
Text = Annotated[str, Field(min_length=1, max_length=MAX_KEYWORD_PATTERN,
                            description="The word, the text, or the pattern, no re:.")]  # fmt: skip
Tier = Literal["primary", "secondary", "ignored"]
TagText = Annotated[str, Field(min_length=1, max_length=64)]


class KeywordIn(BaseModel):
    """Body of ``POST /api/v1/keywords`` and of the try box."""

    model_config = _STRICT
    text: Text
    match: MatchKind = Field(description="word: one whole word; contains: anywhere; "
                                         "pattern: a re: pattern for one word.")  # fmt: skip
    match_case: bool = Field(False, description="Letters must match in case (word, contains).")
    interest: Tier | None = Field(None, description="The tier it gives; null: none.")
    tag: TagText | None = Field(None, description="The tag it adds; null: none.")
    wan_circuit: bool = Field(False, description="It puts the interface on the WAN page.")
    sticky: bool = False

    def draft(self) -> KeywordDraft:
        """Return the draft the service checks.

        Args:
            None

        Returns:
            KeywordDraft: The keyword as typed.

        Raises:
            None
        """
        tier = None if self.interest is None else InterestClass(self.interest)
        return KeywordDraft(self.text, self.match, self.match_case, tier, self.tag,
                            self.wan_circuit, self.sticky)  # fmt: skip


class KeywordPatch(KeywordIn):
    """Body of ``PATCH /api/v1/keywords/{id}``: the whole keyword and its ``version``."""

    version: int = Field(ge=1, description="The version this change is based on (DB-003).")


class KeywordTry(BaseModel):
    """Body of ``POST /api/v1/keywords/try``: a keyword and a description; nothing is stored."""

    model_config = _STRICT
    keyword: KeywordIn
    description: str = Field(max_length=MAX_INPUT_LENGTH)


class KeywordTried(BaseModel):
    """What the try box found."""

    matched: bool
    found: str | None = Field(description="The word or text it matched; null: no match.")


class KeywordOut(BaseModel):
    """One keyword in force."""

    id: UUID | None = Field(description="Set for the database's keywords only.")
    source: Literal["packaged", "config", "database"]
    text: str
    match: MatchKind
    match_case: bool
    interest: InterestClass | None
    tag: str | None
    wan_circuit: bool
    sticky: bool
    matches: int | None = Field(
        description="Interfaces that are not retired that it matches now; null after a change."
    )
    version: int | None
    updated_at: datetime | None

    @classmethod
    def of(cls, row: KeywordRow) -> KeywordOut:
        """Build the answer of one row.

        Args:
            row: The keyword and its count.

        Returns:
            KeywordOut: The answer.

        Raises:
            None
        """
        k, s = row.keyword, row.keyword.stored
        return cls(id=s.id if s else None, source=k.source.value, text=k.text, match=k.match,
                   match_case=k.match_case, interest=k.interest, tag=k.tag,
                   wan_circuit=k.wan_circuit, sticky=k.sticky, matches=row.matches,
                   version=s.version if s else None,
                   updated_at=s.updated_at if s else None)  # fmt: skip

    @classmethod
    def of_stored(cls, s: StoredKeyword) -> KeywordOut:
        """Build the answer of a database keyword after a change; its count is not read.

        Args:
            s: The stored keyword.

        Returns:
            KeywordOut: The answer, with ``matches`` null.

        Raises:
            None
        """
        return cls(id=s.id, source="database", text=s.text, match=s.match,
                   match_case=s.match_case, interest=s.interest, tag=s.tag,
                   wan_circuit=s.wan_circuit, sticky=s.sticky, matches=None,
                   version=s.version, updated_at=s.updated_at)  # fmt: skip


class KeywordList(BaseModel):
    """``GET /api/v1/keywords``: every keyword in force, in the order they apply."""

    rows: list[KeywordOut]
    limit: int = Field(description="Most keywords the database holds (E.48).")


class KeywordSaved(BaseModel):
    """A stored keyword after a change, and how many interfaces the change moved."""

    keyword: KeywordOut
    changed: int = Field(description="Interfaces whose tier, tags or flags changed.")
