"""Options, output and lookups of ``vakr keyword`` (META-012, E.48).

Dependencies:
    vakr.keywords: The service and the draft.

Safety:
    A keyword is untrusted text: ``shown`` quotes it with ``repr`` and cuts it
    to 64 characters, so no control character reaches the terminal.

Example:
    >>> shown("shutdown")
    "'shutdown'"
"""

import argparse
import sys
from typing import Any

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.config.loader import load_effective_config
from vakr.domain.enums import InterestClass
from vakr.domain.keywords import MatchKind, StoredKeyword
from vakr.inventory.tier_events import SHOWN
from vakr.keywords import KeywordDraft, KeywordRow, KeywordService, configured
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock

TIERS = ("primary", "secondary", "ignored", "")
"""What ``--tier`` takes; an empty text gives none."""


def keyword_options(parser: argparse.ArgumentParser, *, change: bool) -> None:
    """Add what a keyword sets.

    Args:
        parser: An ``add``, ``set`` or ``try`` subcommand.
        change: ``set``: every option is optional and keeps the stored value.

    Returns:
        None

    Raises:
        None
    """
    parser.add_argument("--match", choices=[m.value for m in MatchKind],
                        default=None if change else MatchKind.WORD.value,
                        help="word (default), contains or pattern")  # fmt: skip
    parser.add_argument("--match-case", action=argparse.BooleanOptionalAction,
                        default=None if change else False,
                        help="letters must match in case")  # fmt: skip
    parser.add_argument("--tier", choices=TIERS, default=None, metavar="TIER",
                        help="primary, secondary (Other) or ignored; empty: none")  # fmt: skip
    parser.add_argument("--tag", default=None, help="the tag it adds; an empty text gives none")
    for flag, what in (("wan", "puts the interface on the WAN page"), ("sticky", "sticky")):
        parser.add_argument(f"--{flag}", action=argparse.BooleanOptionalAction,
                            default=None if change else False, help=what)  # fmt: skip


def keyword_service(args: argparse.Namespace, store: Any) -> KeywordService:
    """Build the service over the store and the configuration's keywords.

    Args:
        args: ``config_dir``.
        store: The open metadata store.

    Returns:
        KeywordService: The service.

    Raises:
        ConfigError: If the configuration is invalid.
    """
    config = load_effective_config(args.config_dir or InstallPaths.from_environment().config_dir)
    keywords = configured(config)
    return KeywordService(sqlite_uow_factory(store), SystemClock(), lambda: keywords)


def keyword_draft(args: argparse.Namespace, base: StoredKeyword | None = None) -> KeywordDraft:
    """Merge the options over a stored keyword, or over the defaults.

    Args:
        args: The options; ``None`` keeps the stored value.
        base: The stored keyword, for ``set``.

    Returns:
        KeywordDraft: The keyword as asked.

    Raises:
        None
    """
    was = KeywordDraft(args.text, MatchKind(args.match)) if base is None else KeywordDraft(
        base.text, base.match, base.match_case, base.interest, base.tag, base.wan_circuit,
        base.sticky)  # fmt: skip
    tier = was.interest if args.tier is None else InterestClass(args.tier) if args.tier else None
    tag = was.tag if args.tag is None else args.tag or None
    return KeywordDraft(
        was.text if args.text is None else args.text,
        was.match if args.match is None else MatchKind(args.match),
        was.match_case if args.match_case is None else args.match_case, tier, tag,
        was.wan_circuit if args.wan is None else args.wan,
        was.sticky if args.sticky is None else args.sticky,
    )  # fmt: skip


def shown(text: str) -> str:
    """Quote a keyword's text for a terminal, cut short.

    Args:
        text: The text.

    Returns:
        str: The text in ``repr`` quotes, at most ``SHOWN`` characters of it.

    Raises:
        None
    """
    return repr(text[:SHOWN])


def keyword_json(r: KeywordRow) -> dict[str, object]:
    """Return one keyword as JSON, as the API answers it.

    Args:
        r: The row.

    Returns:
        dict[str, object]: The keyword.

    Raises:
        None
    """
    from vakr.api.schemas_keywords import KeywordOut  # pydantic loads only for --json

    return KeywordOut.of(r).model_dump(mode="json")


def find_keyword(service: KeywordService, key: str) -> StoredKeyword | None:
    """Find a keyword of the database by its ID or its text, or say there is none.

    Args:
        service: The service.
        key: The ID or the text.

    Returns:
        StoredKeyword | None: The keyword, or ``None`` (said on stderr) when none or
        several have it.

    Raises:
        StorageError: If the store cannot be read.
    """
    found = [k for k in service.stored() if key in (str(k.id), k.text)]
    if len(found) != 1:
        print(f"vakr: no single keyword {shown(key)} in the database", file=sys.stderr)
        return None
    return found[0]
