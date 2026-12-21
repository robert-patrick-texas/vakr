"""The configuration files' keywords in ``vakr-api``, read again when a file changes (E.48, E.50).

``vakr-api`` reads its options when it starts, but an admin who changes a keyword in
``config.toml`` or a drop-in expects the Keywords page, the try box and the next keyword
change to use it, as the collector does after its reload. So the API looks at the files'
size, time and inode at most once every ``RECHECK_S`` seconds, and reads them again only
when one of them changed. A file that can't be read, or a configuration that is not valid,
keeps the last good keywords and logs one warning for each change; an invalid keyword gives
the packaged ones, as at start. ``vakr config validate`` says what is wrong.

Dependencies:
    vakr.config: The operator files and the loader.
    vakr.keywords.drafts: ``configured``, the files' keywords as the API reads them at start.

Safety:
    Blocking: called in a worker thread (``call``), never on the event loop. A read is
    bounded by the loader's own bounds, and at most one runs at a time.

Example:
    >>> FileKeywords(Path("/nonexistent"))().use_defaults
    True
"""

import logging
import math
import threading
import time
from collections.abc import Callable
from pathlib import Path

from vakr.config import project
from vakr.config.loader import ConfigError, load_effective_config
from vakr.keywords.drafts import configured
from vakr.policy.keywords import KeywordSet, packaged_keywords

RECHECK_S = 5.0
"""Seconds between two looks at the configuration files (E.50): the metadata change
counter's pace (E.27), so a keyword in a file counts about as soon as one on the page."""

_LOG = logging.getLogger(__name__)

type Mark = tuple[tuple[str, int, int, int], ...] | None

_UNSEEN: Mark = (("", -1, -1, -1),)
"""A mark that no files have, so the first look reads them."""


def files_mark(config_dir: Path) -> Mark:
    """Say what the configuration files are now: each one's path, time, size and inode.

    Args:
        config_dir: Normally ``/etc/vakr``.

    Returns:
        Mark: One entry for each file the loader reads; ``None`` when one can't be looked at.

    Raises:
        None
    """
    try:
        found = [(str(p), (s := p.stat()).st_mtime_ns, s.st_size, s.st_ino)
                 for p in project.layout(config_dir).files()]  # fmt: skip
    except OSError:
        return None
    return tuple(found)


class FileKeywords:
    """The packaged and the configuration files' keywords, as they are now."""

    def __init__(self, config_dir: Path, monotonic: Callable[[], float] = time.monotonic) -> None:
        """Start with no file read: the first call reads them.

        Args:
            config_dir: Normally ``/etc/vakr``.
            monotonic: The clock that times the next look.

        Returns:
            None

        Raises:
            None
        """
        self._dir, self._monotonic = config_dir, monotonic
        self._lock = threading.Lock()
        self._keywords, self._mark, self._due = packaged_keywords(), _UNSEEN, -math.inf

    def __call__(self) -> KeywordSet:
        """Return the keywords, read again when a file changed since the last look.

        Args:
            None

        Returns:
            KeywordSet: The last good keywords; the packaged ones until a read works.

        Raises:
            None
        """
        with self._lock:
            now = self._monotonic()
            if now >= self._due:
                self._due = now + RECHECK_S
                mark = files_mark(self._dir)
                if mark != self._mark:
                    self._mark = mark
                    self._read()
            return self._keywords

    def _read(self) -> None:
        """Read the files' keywords; an invalid or unreadable file keeps the last ones.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        try:
            config = load_effective_config(self._dir)
        except (ConfigError, OSError) as exc:
            _LOG.warning("cannot read the configuration's keywords (%s); kept the last ones",
                         type(exc).__name__,
                         extra={"event_id": "keywords.config_unread"})  # fmt: skip
            return
        self._keywords = configured(config)
