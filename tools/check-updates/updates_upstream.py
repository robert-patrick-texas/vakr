# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Fetch latest upstream releases once per item and share them between checks.

Several rows depend on the same upstream release: the ``.python-version``
pin, the ``requires-python`` floor, and the interpreter uv selects all
compare with the latest CPython; the ``.node-version`` pin, the
``engines.node`` floor, and the installed Node all read one nodejs.org
index; the installed nfpm and a pinned nfpm compare with the same GitHub
release. ``Upstream`` fetches each source at
most once per run, even when checks run concurrently, and caches failures
too, so an unreachable API costs one timeout rather than one per row. With
a moment to look back to (``--since``), each release also answers what was
out then; the documents that only this question needs are fetched when a row
asks it, which is when its update is pending.

Dependencies:
    updates_fetch: Network access, replaced by a fake in tests.
    updates_since: Publish times, and what was out at a moment.
    updates_sources: Parsers for each release listing.
    threading: One lock per cache key, so concurrent checks share a fetch.

Safety:
    URLs are built from config values and fixed API hosts, with names
    percent-encoded. Nothing from a response is executed.

Example:
    >>> upstream = Upstream(Fetcher(timeout=10))
    >>> latest = upstream.lookup("pypi", "ruff")  # doctest: +SKIP
    >>> latest.version.text  # doctest: +SKIP
    '0.97.1'
"""

import dataclasses
import datetime
import functools
import threading
from collections.abc import Callable
from typing import Any, cast
from urllib.parse import quote

from updates_fetch import Fetcher, FetchError
from updates_since import Times, Timing, go_times, newest_out, npm_times
from updates_sources import (
    SOURCES,
    Latest,
    github_latest,
    go_latest,
    npm_latest,
    npm_line_latest,
    pypi_latest,
    python_latest,
)

PYTHON_RELEASES_URL = (
    "https://www.python.org/api/v2/downloads/release/?is_published=true&pre_release=false"
)
GO_RELEASES_URL = "https://go.dev/dl/?mode=json"
NODE_RELEASES_URL = "https://nodejs.org/dist/index.json"
NPM_ABBREVIATED = "application/vnd.npm.install-v1+json"
# Upstream JSON shapes change without notice; these mean "unexpected document".
_SHAPE_ERRORS = (KeyError, TypeError, AttributeError, ValueError)


class Upstream:
    """Fetches latest releases by source and caches results, failures included.

    Thread-safe: concurrent requests for one key wait for a single fetch.
    """

    def __init__(
        self,
        fetcher: Fetcher,
        python_url: str = PYTHON_RELEASES_URL,
        go_url: str = GO_RELEASES_URL,
        node_url: str = NODE_RELEASES_URL,
        since: datetime.datetime | None = None,
    ) -> None:
        """Bind the fetcher, the configurable release-list URLs, and ``--since``.

        Args:
            fetcher: Network access, real or fake.
            python_url: python.org release API URL.
            go_url: go.dev download list URL.
            node_url: nodejs.org release index URL.
            since: The moment to look back to, in UTC; None asks nothing.

        Returns:
            None

        Raises:
            None
        """
        self.fetcher = fetcher
        self.python_url = python_url
        self.go_url = go_url
        self.node_url = node_url
        self.since = since
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._cache: dict[str, object] = {}

    def _memo[T](self, key: str, compute: Callable[[], T]) -> T:
        """Return the cached result for ``key``, computing it at most once.

        Args:
            key: Cache key such as ``"pypi:ruff"``.
            compute: Fetches and parses the release (or document) when not cached.

        Returns:
            T: The cached or freshly computed value.

        Raises:
            FetchError: The cached or new failure, so a dead endpoint is
                contacted once and every dependent item reports it.
        """
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            if key not in self._cache:
                try:
                    self._cache[key] = compute()
                except FetchError as exc:
                    self._cache[key] = exc
                except _SHAPE_ERRORS as exc:
                    self._cache[key] = FetchError(f"{key}: unexpected response ({exc!r})")
            found = self._cache[key]
        if isinstance(found, FetchError):
            raise found
        return cast(T, found)

    def _dated(self, key: str, latest: Latest, times: Times | None = None) -> Latest:
        """Let a release answer what was out at ``since``, when one was given.

        Args:
            key: The release's cache key.
            latest: The release.
            times: Fetches the publish times when ``latest`` does not have them.

        Returns:
            Latest: The release, with ``timing`` set when there is a moment.

        Raises:
            None
        """
        if self.since is None:
            return latest
        ask = functools.partial(self._timing, latest, times, self.since)
        return dataclasses.replace(
            latest, timing=functools.partial(self._memo, f"{key} at --since", ask)
        )

    @staticmethod
    def _timing(latest: Latest, times: Times | None, since: datetime.datetime) -> Timing:
        """Answer what was out at ``since``; the cache keeps the answer.

        Args:
            latest: The release.
            times: Fetches the publish times, or None to use the release's own.
            since: The moment, in UTC.

        Returns:
            Timing: The newest release that was out, and when ``latest`` came out.

        Raises:
            FetchError: If the times cannot be fetched or reach not far enough back.
        """
        return newest_out(times() if times else latest.times, latest.version, since)

    def python(self) -> Latest:
        """Return the latest stable CPython release.

        Args:
            None

        Returns:
            Latest: Release and notes URL.

        Raises:
            FetchError: If python.org cannot be reached or parsed.
        """
        found = self._memo("python", lambda: python_latest(self.fetcher.get_json(self.python_url)))
        return self._dated("python", found)

    def go(self) -> Latest:
        """Return the latest stable Go release.

        Args:
            None

        Returns:
            Latest: Release and notes URL.

        Raises:
            FetchError: If go.dev cannot be reached or parsed.
        """
        found = self._memo("go", lambda: go_latest(self.fetcher.get_json(self.go_url)))
        if self.since is None:
            return found
        times = functools.partial(go_times, self.fetcher, self.go_url, self.since)
        return self._dated("go", found, times)

    def node(self, parse: Callable[[Any], Latest], key: str) -> Latest:
        """Return a Node release chosen by ``parse`` from the nodejs.org index.

        The index is fetched once per run however many rows read it.

        Args:
            parse: Picks one release from the decoded index (LTS or Current).
            key: Cache key for that choice, such as ``"node:lts"``.

        Returns:
            Latest: Release and notes URL.

        Raises:
            FetchError: If nodejs.org cannot be reached or parsed.
        """
        index = self._memo("node:index", lambda: self.fetcher.get_json(self.node_url))
        return self._dated(key, self._memo(key, lambda: parse(index)))

    def npm_line(self, name: str, major: int) -> Latest:
        """Return the newest release of ``name`` on one major line.

        Args:
            name: npm package name, scoped names included.
            major: Major version to stay on.

        Returns:
            Latest: Release and its npm page.

        Raises:
            FetchError: If the registry cannot be reached or lists no such release.
        """
        url = f"https://registry.npmjs.org/{quote(name, safe='@')}"

        def parse() -> Latest:
            """Fetch the package's version list and pick the newest on the line.

            Args:
                None

            Returns:
                Latest: Release and its npm page.

            Raises:
                FetchError: If the fetch fails or the line has no stable release.
            """
            # The abbreviated packument lists every version in about a fifth of the bytes.
            document = self.fetcher.get_json(url, accept=NPM_ABBREVIATED)
            return npm_line_latest(document, name, major)

        key = f"npm:{name}@{major}"
        times = functools.partial(npm_times, self.fetcher, name, major)
        return self._dated(key, self._memo(key, parse), times)

    def lookup(self, source: str, name: str, per_page: int = 10) -> Latest:
        """Return the latest release of ``name`` from ``source``.

        Args:
            source: ``"pypi"``, ``"github"``, or ``"npm"``.
            name: Package name, or ``OWNER/REPO`` for GitHub.
            per_page: GitHub releases fetched; lower it for repositories
                whose releases carry hundreds of assets.

        Returns:
            Latest: Release and notes URL.

        Raises:
            FetchError: If the source cannot be reached or parsed.
            ValueError: If ``source`` is not supported.
        """
        safe, key = quote(name, safe="/@"), f"{source}:{name}"
        if source == "pypi":
            url = f"https://pypi.org/pypi/{safe}/json"
            found = self._memo(key, lambda: pypi_latest(self.fetcher.get_json(url), name))
            return self._dated(key, found)
        if source == "github":
            path = f"repos/{safe}/releases?per_page={per_page}"
            found = self._memo(key, lambda: github_latest(self.fetcher.github_json(path), name))
            return self._dated(key, found)
        if source == "npm":
            # A scoped name's slash is encoded, as the registry documents: @scope%2fname.
            url = f"https://registry.npmjs.org/{quote(name, safe='@')}/latest"
            found = self._memo(key, lambda: npm_latest(self.fetcher.get_json(url), name))
            return self._dated(key, found, functools.partial(npm_times, self.fetcher, name))
        raise ValueError(f"unsupported source {source!r}; use one of {', '.join(SOURCES)}")
