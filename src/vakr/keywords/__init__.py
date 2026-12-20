"""Description keywords that admins keep in vakr's database (META-012, E.48).

Admins edit them on the Keywords page (``vakr.api.routes_keywords``) and
with ``vakr keyword``; a change counts at once, from the stored descriptions.

Modules:
    service: ``KeywordService`` (list with counts, create, update, delete).
    drafts: What an admin types, its checks, and the try box (``try_text``).
    apply: The change at once, in batches, and the counts.

Dependencies:
    vakr.domain, vakr.policy, vakr.ports: Records, the matcher, the store.

Safety:
    No credentials pass through; summaries hold a keyword's text, cut short.

Example:
    >>> from vakr.keywords import KeywordDraft
    >>> KeywordDraft("ISP", MatchKind.WORD).tag is None
    True
"""

from vakr.domain.keywords import MatchKind
from vakr.keywords.drafts import KeywordDraft, configured
from vakr.keywords.service import KeywordRow, KeywordService

__all__ = ["KeywordDraft", "KeywordRow", "KeywordService", "MatchKind", "configured"]
