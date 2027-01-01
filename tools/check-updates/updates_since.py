# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Judge a pending update by what was out at one moment (``--since``, TOOLS-005).

A release is tested at one commit. A dependency that comes out after that
commit was in none of those tests, so it must not stop the release: the next
one takes it. One that was out before the commit was missed, and stops it. So
``--since`` asks of each pending update: was any release newer than the pin
out at that moment?

It is not enough to look at the newest release. When 1.1 came out before the
moment and 1.2 after it, the pin 1.0 was behind already. So each source gives
the publish time of every stable release it lists, and the newest one that was
out decides. A release with no known time counts as out, and so does one of
the same day where a source gives only a day: a gap in what is known costs
time and never lets a missed update pass.

Dependencies:
    updates_fetch: Network access for the sources that need one more document.
    updates_versions: Version order and pre-release filtering.

Safety:
    Times are read as data. Anything that is not a time counts as unknown.

Example:
    >>> moment = parse_moment("2027-01-01T11:03:24-05:00")
    >>> was_out("2027-01-01T16:03:25Z", moment), was_out("2027-01-01", moment)
    (False, True)
    >>> newest_out({"1.1": "2026-12-30", "1.2": "2027-01-02"}, parse_version("1.2"), moment)
    Timing(out='1.1', published='2027-01-02')
"""

import datetime
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from updates_fetch import Fetcher, FetchError
from updates_versions import Version, parse_version

Times = Callable[[], Mapping[str, str]]
# Go releases asked for their time, newest first, before the tool gives up.
_GO_RELEASES = 10


@dataclass(frozen=True, slots=True)
class Timing:
    """What was out at the moment of ``--since``.

    Attributes:
        out: The newest stable release that was out.
        published: When the latest release came out, as its source writes it;
            empty when the source gives no time.
    """

    out: str
    published: str


def parse_moment(text: str) -> datetime.datetime:
    """Read an ISO 8601 time with its UTC offset, as ``git log --format=%cI`` prints it.

    Args:
        text: Such as ``2027-01-01T11:03:24-05:00`` or ``2027-01-01T16:03:24Z``.

    Returns:
        datetime.datetime: The moment in UTC.

    Raises:
        ValueError: If the text is not such a time, or has no offset.
    """
    moment = datetime.datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError(f"{text!r} has no UTC offset")
    return moment.astimezone(datetime.UTC)


def was_out(published: str, since: datetime.datetime) -> bool:
    """Say whether a release was out at ``since``; an unknown time counts as out.

    Args:
        published: A time with its offset, a day, or anything else for unknown.
        since: The moment, in UTC.

    Returns:
        bool: False only when the release is known to have come out later. A
        day counts as later from the next UTC day on.

    Raises:
        None
    """
    try:
        return datetime.date.fromisoformat(published) <= since.date()
    except ValueError:
        pass
    try:
        return parse_moment(published) <= since
    except ValueError:
        return True


def _stable(texts: Mapping[str, str] | list[str]) -> list[Version]:
    """Parse the stable releases among some versions, newest first.

    Args:
        texts: Versions as their source writes them.

    Returns:
        list[Version]: Without pre-releases and what is not a version.

    Raises:
        None
    """
    found = [v for v in map(parse_version, texts) if v is not None and not v.is_prerelease]
    return sorted(found, key=Version.sort_key, reverse=True)


def newest_out(times: Mapping[str, str], latest: Version, since: datetime.datetime) -> Timing:
    """Find the newest stable release that was out at ``since``.

    Args:
        times: Publish time of each release the source lists.
        latest: The latest release. What is above it does not count, such as a
            major line that npm's ``latest`` tag does not name yet.
        since: The moment, in UTC.

    Returns:
        Timing: That release, and when ``latest`` came out.

    Raises:
        FetchError: If the source lists no release that was out, so nobody can
            tell what was there.
    """
    listed = {latest.text: "", **times}
    for version in _stable(listed):
        if version.sort_key() <= latest.sort_key() and was_out(listed[version.text], since):
            return Timing(version.text, listed[latest.text])
    raise FetchError(f"no release before {since.isoformat()} is listed")


def npm_times(fetcher: Fetcher, name: str, major: int | None = None) -> dict[str, str]:
    """Read when each version of an npm package was published.

    Only the registry's whole document has the times. It is several megabytes
    for some packages, so it is fetched for a pending update only.

    Args:
        fetcher: Network access.
        name: Package name, scoped names included.
        major: Keep this major line only; None keeps every version.

    Returns:
        dict[str, str]: Version to publish time, without removed versions.

    Raises:
        FetchError: If the registry cannot be reached.
        KeyError: If the document has no versions.
    """
    document: Any = fetcher.get_json(f"https://registry.npmjs.org/{quote(name, safe='@')}")
    times = document.get("time") or {}
    kept = [v for v in document["versions"] if major is None or v.split(".")[0] == str(major)]
    return {version: times.get(version, "") for version in kept}


def go_times(fetcher: Fetcher, url: str, since: datetime.datetime) -> dict[str, str]:
    """Read when the newest Go releases came out, down to the first that was out.

    go.dev gives no time. The commit that the release's tag names stands in:
    it is there before the release, so it never makes one look later than it was.

    Args:
        fetcher: Network access.
        url: The go.dev download list; its ``include=all`` form lists every release.
        since: The moment, in UTC.

    Returns:
        dict[str, str]: Version, without ``go``, to the time of its commit.

    Raises:
        FetchError: If go.dev or GitHub cannot be reached.
        KeyError: If an answer has another shape.
    """
    listed = fetcher.get_json(f"{url}&include=all")
    times: dict[str, str] = {}
    stable = _stable([e["version"].removeprefix("go") for e in listed if e.get("stable")])
    for version in stable[:_GO_RELEASES]:
        commit = fetcher.github_json(f"repos/golang/go/commits/go{version.text}")
        times[version.text] = commit["commit"]["committer"]["date"]
        if was_out(times[version.text], since):
            break
    return times
