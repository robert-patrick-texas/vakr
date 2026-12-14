"""One request after another to hirdir's imports, within a time limit (META-023, blueprint E.43).

Dependencies:
    vakr.lifecycle.egress: The HTTPS client, its proxies and trusted CAs.
    vakr.inventory.source.fetch: The token's header, and how long a busy hirdir asks to wait.

Safety:
    The token goes to the configured host alone: no redirect is followed. It is never in a
    message, not even when the answer repeats it. A request is sent again only after a 503,
    which did nothing in hirdir.

Example:
    >>> Exchange("https://hirdir.example.net", token, egress).ask("GET", "")  # doctest: +SKIP
"""

import json
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from vakr.credentials.secret import Secret
from vakr.inventory.source.fetch import BUSY, FetchError, signed, wait_of
from vakr.inventory.source.render import plain
from vakr.lifecycle.egress.client import EgressSettings, HttpsClient, Response
from vakr.lifecycle.egress.errors import EgressError

FILE_S = 600.0
"""For all that hirdir does with one file (E.43)."""
POLL_S = 2.0
"""Between two looks at that work, and the least after a 503 (E.43)."""
ANSWER_S = 60.0
"""For the content of one answer (E.43)."""
IMPORTS = "/api/v1/imports"
_MAX_WORDS = 200  # characters of hirdir's own text in a message
_DONE = frozenset({200, 201, 202})
_WHY = {
    401: "hirdir refused the token of the report (401): check it in [secrets] of credentials.toml",
    403: "hirdir does not let this account import (403): it needs the Inventory role",
    404: "hirdir has no import at this address (404): check inventory.source.address",
    405: "hirdir has no import at this address (405): check inventory.source.address",
}


class ReportError(Exception):
    """A report was not taken; the message says why, in plain words and without a secret."""


def strange() -> ReportError:
    """Word an answer that hirdir would not give.

    Args:
        None

    Returns:
        ReportError: The error to raise.

    Raises:
        None
    """
    return ReportError("the answer is not one of hirdir's imports: check inventory.source.address")


class Exchange:
    """The requests of a report to one hirdir."""

    def __init__(self, address: str, token: Secret, egress: EgressSettings,
                 sleep: Callable[[float], None] = time.sleep,
                 now: Callable[[], float] = time.monotonic) -> None:  # fmt: skip
        """Bind to hirdir.

        Args:
            address: Its own ``https://`` address.
            token: The token of an account with the Inventory role.
            egress: The shared HTTPS settings.
            sleep: Waits; replaced in tests.
            now: Seconds of a clock that never goes back; replaced in tests.

        Returns:
            None

        Raises:
            ReportError: If the text can't be a token.
        """
        try:
            self._headers = {**signed(token), "Content-Type": "application/json"}
        except FetchError as exc:
            raise ReportError(str(exc)) from None
        self._token, self._base = token, address.rstrip("/") + IMPORTS
        self._client = HttpsClient(replace(egress, total_timeout=ANSWER_S, max_redirects=0))
        self._sleep, self._now = sleep, now
        self.begin()

    def begin(self) -> None:
        """Start the time limit again, for the next file.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._ends = self._now() + FILE_S

    def pause(self) -> None:
        """Wait before the next look at hirdir's work.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._sleep(POLL_S)

    def ask(self, method: str, path: str, body: bytes | None = None) -> Any:
        """Send one request, again after each 503, and read the answer.

        Args:
            method: ``GET`` or ``POST``.
            path: The path after ``/api/v1/imports``.
            body: What to send.

        Returns:
            Any: The JSON of the answer.

        Raises:
            ReportError: If it can't be had or read, or the time for the file is over.
        """
        busy = False
        while (left := self._ends - self._now()) > 0:
            try:
                answer = self._client.send(method, self._base + path, self._headers, body)
            except EgressError as exc:
                raise ReportError(self.safe(str(exc))) from None
            if answer.status in _DONE:
                return _json(answer)
            if answer.status != BUSY:
                raise ReportError(self._refusal(answer))
            busy = True
            self._sleep(min(max(wait_of(answer.headers), POLL_S), left))
        did = "was busy (503) for" if busy else "took longer than"
        raise ReportError(f"hirdir {did} {FILE_S / 60:.0f} minutes; the next report has all of "
                          "it again")  # fmt: skip

    def _refusal(self, answer: Response) -> str:
        """Word an answer that is no success.

        Args:
            answer: The answer.

        Returns:
            str: What to do, or what hirdir said.

        Raises:
            None
        """
        if answer.status in _WHY:
            return _WHY[answer.status]
        try:
            problem = _json(answer)
            said = [str(error["message"]) for error in problem.get("errors") or []]
            said = said or [str(problem.get("detail") or "")]
        except ReportError, AttributeError, KeyError, TypeError:
            said = []
        words = self.safe("; ".join(said))
        return f"hirdir answered {answer.status}" + (f": {words}" if words else "")

    def safe(self, text: str) -> str:
        """Make a text of hirdir's safe to show and to keep.

        Args:
            text: The text.

        Returns:
            str: The same without control characters, cut, and without the token.

        Raises:
            None
        """
        return plain(text.replace(self._token.reveal(), "***"))[:_MAX_WORDS]


def _json(answer: Response) -> Any:
    """Decode an answer.

    Args:
        answer: The answer.

    Returns:
        Any: Its JSON.

    Raises:
        ReportError: If it is none.
    """
    try:
        return json.loads(answer.body)
    except ValueError, RecursionError:
        raise strange() from None
