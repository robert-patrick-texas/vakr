# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Parse each upstream release listing into its latest stable release and notes.

Each supported source publishes releases differently. python.org mixes
CPython with "Python install manager" entries and flags several releases
``is_latest``; go.dev lists the current and previous stable series; PyPI
keeps pre-releases and yanked files beside finals; GitHub tags may carry
SemVer suffixes or be dates (python-build-standalone); npm names its
newest stable version with the ``latest`` dist-tag. The parsers here reduce
each decoded document to one ``Latest``. They never fetch anything, so
tests feed them recorded responses.

Dependencies:
    updates_versions: Version parsing and pre-release filtering.

Safety:
    Documents are treated as data: values are read, never executed, and
    missing fields raise ``FetchError`` or a lookup error that the caller
    turns into an "unknown" row.

Example:
    >>> python_latest([{"name": "Python 3.15.0", "pre_release": False,
    ...                 "release_notes_url": "https://docs.python.org/r"}]).version.text
    '3.15.0'
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from updates_fetch import FetchError
from updates_since import Timing
from updates_versions import Version, latest_stable, parse_version

SOURCES = ("pypi", "github", "npm")
_CPYTHON_NAME = re.compile(r"^Python (\d+\.\d+\.\d+\S*)$")
# Preferred project_urls labels for release notes, best first.
_NOTES_LABELS = ("releases", "release notes", "changelog", "changes", "history", "news")
# npm's repository shorthand: "github:OWNER/REPO" or a bare "OWNER/REPO".
_NPM_SHORTHAND = re.compile(r"^(?:github:)?([\w.-]+/[\w.-]+)$")


@dataclass(frozen=True, slots=True)
class Latest:
    """The newest stable upstream release of one item.

    Attributes:
        version: Parsed version, keeping the upstream spelling in ``text``.
        notes_url: Where to read what changed in that release.
        times: Publish time of each stable release in the same document, as
            the source writes it; empty when the document has none.
        timing: With ``--since``, asks what was out at that moment.
        cut: The source lists only its newest releases by date, so ``times``
            may lack an older one.
    """

    version: Version
    notes_url: str
    times: Mapping[str, str] = field(default_factory=dict)
    timing: Callable[[], Timing] | None = None
    cut: bool = False

    def reaches_back(self, pin: str) -> bool:
        """Say whether ``times`` has every release that came out after a pin.

        Args:
            pin: The version in use; ``v5`` stands for ``v5.0.0``.

        Returns:
            bool: True for a full list, and for a cut one that has the pin.

        Raises:
            None
        """
        listed = (v.sort_key() for v in map(parse_version, self.times) if v is not None)
        pinned = parse_version(pin)
        return not self.cut or (pinned is not None and pinned.sort_key() in listed)


def _require(version: Version | None, what: str) -> Version:
    """Return ``version`` or fail when a source listed no stable release.

    Args:
        version: Result of ``latest_stable``.
        what: Source description for the error message.

    Returns:
        Version: The same version, now known to be present.

    Raises:
        FetchError: If ``version`` is None.
    """
    if version is None:
        raise FetchError(f"{what}: no stable release found")
    return version


def python_latest(data: Any) -> Latest:
    """Pick the newest stable CPython from the python.org release API.

    ``is_latest`` is ignored because python.org sets it on one release per
    product line (2.7.18, the current 3.x, the install manager).

    Args:
        data: Decoded list from ``/api/v2/downloads/release/``.

    Returns:
        Latest: Newest CPython release and its changelog URL.

    Raises:
        FetchError: If the list has no stable CPython release.
    """
    notes: dict[str, str] = {}
    times: dict[str, str] = {}
    for entry in data:
        match = _CPYTHON_NAME.match(entry.get("name", ""))
        if match and not entry.get("pre_release") and entry.get("is_published", True):
            notes[match[1]] = entry.get("release_notes_url") or "https://www.python.org/downloads/"
            times[match[1]] = entry.get("release_date") or ""
    best = _require(latest_stable(notes), "python.org")
    return Latest(best, notes[best.text], times)


def go_latest(data: Any) -> Latest:
    """Pick the newest stable Go release from ``go.dev/dl/?mode=json``.

    Args:
        data: Decoded list of ``{"version": "go1.27.3", "stable": true}``.

    Returns:
        Latest: Newest Go release without its ``go`` prefix, with notes URL.

    Raises:
        FetchError: If no stable release is listed.
    """
    tags = [e["version"].removeprefix("go") for e in data if e.get("stable")]
    best = _require(latest_stable(tags), "go.dev")
    return Latest(best, f"https://go.dev/doc/devel/release#go{best.text}")


def pypi_notes_url(info: Mapping[str, Any], name: str, version: str) -> str:
    """Choose the best release-notes link a PyPI project advertises.

    Args:
        info: The ``info`` table of the PyPI JSON API document.
        name: Project name, used for the PyPI fallback link.
        version: Release the link should describe.

    Returns:
        str: A releases or changelog URL, the GitHub releases page of the
        source repository, or the PyPI release page.

    Raises:
        None
    """
    urls = {label.lower(): url for label, url in (info.get("project_urls") or {}).items()}
    for label in _NOTES_LABELS:
        if label in urls:
            return urls[label]
    for label in ("source", "repository", "homepage"):
        url = urls.get(label, "")
        if url.startswith("https://github.com/"):
            return url.rstrip("/") + "/releases"
    return f"https://pypi.org/project/{name}/{version}/"


def pypi_latest(data: Any, name: str) -> Latest:
    """Pick the newest stable, non-yanked release from the PyPI JSON API.

    Args:
        data: Decoded ``https://pypi.org/pypi/NAME/json`` document.
        name: Project name.

    Returns:
        Latest: Newest stable release and its release-notes URL.

    Raises:
        FetchError: If no stable release exists.
    """
    releases: Mapping[str, list[Mapping[str, Any]]] = data.get("releases") or {}
    usable = [v for v, files in releases.items() if any(not f.get("yanked") for f in files)]
    # PyPI's own "latest" (info.version) also skips pre-releases and yanks; it
    # is the fallback if the deprecated per-release listing ever disappears.
    best = latest_stable(usable) or latest_stable([data["info"]["version"]])
    best = _require(best, f"PyPI {name}")
    # A release is out with its first file. "" sorts first: a file with no time makes it unknown.
    times = {v: min(f.get("upload_time_iso_8601") or "" for f in releases[v]) for v in usable}
    return Latest(best, pypi_notes_url(data["info"], name, best.text), times)


def github_latest(data: Any, repo: str) -> Latest:
    """Pick the highest stable release from a GitHub releases listing.

    Highest version rather than newest date, because projects publish
    backports (v6.1.0 after v7.0.1) that GitHub may list first.

    Args:
        data: Decoded ``repos/OWNER/REPO/releases`` list.
        repo: ``OWNER/REPO``, used for the fallback notes link.

    Returns:
        Latest: Highest non-draft, non-pre-release tag and its release page.

    Raises:
        FetchError: If no stable release is listed.
    """
    final = {r["tag_name"]: r for r in data if not r.get("draft") and not r.get("prerelease")}
    best = _require(latest_stable(final), f"GitHub {repo}")
    page = f"https://github.com/{repo}/releases/tag/{best.text}"
    times = {tag: r.get("published_at") or "" for tag, r in final.items()}
    return Latest(best, final[best.text].get("html_url") or page, times, cut=True)


def npm_notes_url(manifest: Mapping[str, Any], name: str, version: str) -> str:
    """Choose a release-notes link from an npm manifest's ``repository`` field.

    npm writes repositories in several spellings: ``git+https://...git``,
    ``git://``, ``github:OWNER/REPO``, or a bare ``OWNER/REPO``. GitHub
    repositories link to their releases page, other HTTPS repositories to
    themselves, and anything else to the npm page of that version.

    Args:
        manifest: Decoded ``https://registry.npmjs.org/NAME/latest`` manifest.
        name: Package name, for the npm fallback link.
        version: Release the link should describe.

    Returns:
        str: A GitHub releases page, a repository URL, or the npm page.

    Raises:
        None
    """
    repo = manifest.get("repository")
    url = repo.get("url", "") if isinstance(repo, Mapping) else repo
    url = url.strip() if isinstance(url, str) else ""
    if match := _NPM_SHORTHAND.match(url):
        url = f"https://github.com/{match[1]}"
    url = re.sub(r"^git\+", "", url)
    url = re.sub(r"^(?:git|ssh)://(?:git@)?", "https://", url)
    url = url.removesuffix("/").removesuffix(".git")
    if url.startswith("https://github.com/"):
        return "/".join(url.split("/")[:5]) + "/releases"
    if url.startswith("https://"):
        return url
    return f"https://www.npmjs.com/package/{name}/v/{version}"


def npm_latest(data: Any, name: str) -> Latest:
    """Read the version behind npm's ``latest`` dist-tag (TOOLS-001, ADR-035 #18).

    Args:
        data: Decoded ``https://registry.npmjs.org/NAME/latest`` manifest.
        name: Package name.

    Returns:
        Latest: That version and its release notes (``npm_notes_url``).

    Raises:
        FetchError: If the tagged version is missing or a pre-release.
    """
    best = _require(latest_stable([data.get("version", "")]), f"npm {name}")
    return Latest(best, npm_notes_url(data, name, best.text))


def npm_line_latest(data: Any, name: str, major: int) -> Latest:
    """Pick the newest stable release of one major line from an npm packument.

    Some packages track another pin instead of npm's ``latest``: Node's type
    definitions must describe the Node release the build runs, so they
    follow its major line (ADR-036).

    Args:
        data: Decoded ``https://registry.npmjs.org/NAME`` document; the
            abbreviated form is enough, since only ``versions`` is read.
        name: Package name.
        major: Major version to stay on, such as 24.

    Returns:
        Latest: The newest stable ``major.x`` release, linked to its npm page.

    Raises:
        FetchError: If the line has no stable release.
    """
    versions = [text for text in data["versions"] if text.split(".")[0] == str(major)]
    best = _require(latest_stable(versions), f"npm {name} {major}.x")
    return Latest(best, f"https://www.npmjs.com/package/{name}/v/{best.text}")
