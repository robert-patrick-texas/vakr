"""Get the bytes of a bundle, from a file or over HTTPS (META-017, EGRESS-001, blueprint E.43).

hirdir writes the bundle when it is asked, and at most a few at once. When it
is busy it answers 503 and names a wait, so vakr tries twice more. Every other
answer but 200 ends the pull with a reason in plain words.

Dependencies:
    vakr.lifecycle.egress: The HTTPS client, its proxies and trusted CAs.

Safety:
    One byte more than the largest bundle is read at most. The token is sent in a
    header to the configured host alone: no redirect is followed. It is never in a
    message.

Example:
    >>> wait_of({"retry-after": "7"}), wait_of({"retry-after": "soon"}), wait_of({})
    (7.0, 5.0, 5.0)
"""

import os
import stat
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

from vakr.credentials.secret import Secret
from vakr.inventory.source.bundle import MAX_BUNDLE_BYTES
from vakr.inventory.source.settings import SourceSettings
from vakr.lifecycle.egress.client import EgressSettings, HttpsClient
from vakr.lifecycle.egress.errors import EgressError

TRIES = 3
"""Requests for one bundle while hirdir is busy (E.43)."""
TIMEOUT_S = 30.0
"""For each read of the answer."""
TOTAL_S = 300.0
"""For the content of one answer."""
DEFAULT_WAIT_S = 5.0
MAX_WAIT_S = 60.0

OK, BUSY = 200, 503
_WHY = {
    401: "hirdir refused the token (401): check it in [secrets] of credentials.toml",
    403: "hirdir does not let this account read the bundle (403): it needs View-only",
    404: "there is no bundle at this address (404)",
    422: "hirdir writes no bundle for this audience (422): check vakr's short name there, and that "
         "its integration is `registered`",
}  # fmt: skip


class FetchError(Exception):
    """The bundle could not be had; the message says why, in plain words and without a secret."""


def fetch(settings: SourceSettings, token: Secret | None, egress: EgressSettings | None,
          sleep: Callable[[float], None] = time.sleep) -> bytes:  # fmt: skip
    """Get the bundle that the settings name.

    Args:
        settings: Where it is.
        token: hirdir's token, for an ``https://`` address.
        egress: The shared HTTPS settings, for an ``https://`` address.
        sleep: Waits; replaced in tests.

    Returns:
        bytes: The bundle, not checked yet.

    Raises:
        FetchError: If it can't be had.
    """
    if not settings.over_https:
        return _read(Path(settings.bundle))
    if token is None or egress is None:
        raise FetchError("an https:// bundle needs inventory.source.token")
    headers = signed(token)
    client = HttpsClient(replace(egress, timeout=TIMEOUT_S, total_timeout=TOTAL_S, max_redirects=0,
                                 max_body_bytes=MAX_BUNDLE_BYTES))  # fmt: skip
    for left in reversed(range(TRIES)):
        try:
            answer = client.get(settings.bundle, headers)
        except EgressError as exc:
            raise FetchError(str(exc)) from None
        if answer.status == OK:
            return answer.body
        if answer.status != BUSY or not left:
            break
        sleep(wait_of(answer.headers))
    if answer.status == BUSY:
        raise FetchError(f"hirdir is busy (503), also after {TRIES} tries; try again later")
    raise FetchError(_WHY.get(answer.status, f"hirdir answered {answer.status}"))


def signed(token: Secret) -> dict[str, str]:
    """Return the headers of a request to hirdir.

    Args:
        token: hirdir's token.

    Returns:
        dict[str, str]: The token, and that the answer is to be JSON.

    Raises:
        FetchError: If the text can't be a token. The message doesn't show it.
    """
    secret = token.reveal()
    if not secret or not secret.isascii() or not secret.isprintable() or " " in secret:
        raise FetchError("the token for hirdir in [secrets] of credentials.toml has a character "
                         "that no token has, such as a space or a line break")  # fmt: skip
    return {"Authorization": f"Bearer {secret}", "Accept": "application/json"}


def wait_of(headers: Mapping[str, str]) -> float:
    """Read how long a busy hirdir asks to wait.

    Args:
        headers: The answer's headers, their names in small letters.

    Returns:
        float: Seconds, at most ``MAX_WAIT_S``; a few when it names no number.

    Raises:
        None
    """
    said = headers.get("retry-after", "")
    return min(float(said), MAX_WAIT_S) if said.isascii() and said.isdigit() else DEFAULT_WAIT_S


def _read(path: Path) -> bytes:
    """Read a bundle from a file.

    Args:
        path: The file.

    Returns:
        bytes: Its content, one byte over the largest size at most.

    Raises:
        FetchError: If it is missing, unreadable, or no plain file.
    """
    try:
        # Opened so that a named pipe doesn't wait for a writer, then looked at.
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise FetchError(f"{path} is not a plain file")
            return handle.read(MAX_BUNDLE_BYTES + 1)
    except OSError as exc:
        why = exc.strerror or type(exc).__name__
        raise FetchError(f"{path}: {why}; the vakr user must be able to read it") from None
