"""LOG-T01: every log line carries a stable event ID, its identifiers, and no secret.

Blueprint 17.9 asks each structured record for a stable event ID, the
component, and the IDs that apply, such as a request ID, and never a secret
(SVC-006, SEC-003). The first test reads every log call under ``src/``: a
call without an event ID would print ``[log]``, which nobody can search
for. The second sends real requests through the API with the service's
journald formatter, and reads what reaches the journal.

Dependencies:
    ast, re: The scan of the sources.
    tests.unit.api.api_testkit: A real API app.
    vakr.service.logs: The journald formatter that both services install.

Example:
    $ uv run pytest tests/unit/test_log_t01_event_schema.py
"""

import ast
import io
import logging
import re
from pathlib import Path

from tests.unit.api.api_testkit import ApiKit
from vakr.domain.users import Role
from vakr.service.logs import configure_service_logging

SRC = Path(__file__).resolve().parents[2] / "src" / "vakr"
LEVELS = frozenset({"debug", "info", "warning", "error", "exception", "critical", "log"})
EVENT = re.compile(r"[a-z]+(\.[a-z0-9_]+)+")
"""A stable event ID: lower-case words joined by dots, such as ``collector.state``."""
LINE = re.compile(r"<[2-7]>\[[a-z]+(\.[a-z0-9_]+)+\] vakr(\.[a-z_]+)+: \S")


def _event_of(value: ast.expr | None, constants: dict[str, ast.expr]) -> str | None:
    """Read the event ID that an ``extra=`` argument gives.

    Args:
        value: The argument, or ``None`` when the call has none.
        constants: The module's top-level names and their values.

    Returns:
        str | None: The event ID, or ``None`` when it gives none that is fixed. A
        word that an f-string fills in from a closed set, such as a pass's kind, reads ``x``.

    Raises:
        None
    """
    if isinstance(value, ast.Name):
        value = constants.get(value.id)
    if not isinstance(value, ast.Dict):
        return None
    for key, item in zip(value.keys, value.values, strict=True):
        if isinstance(key, ast.Constant) and key.value == "event_id":
            parts = item.values if isinstance(item, ast.JoinedStr) else [item]
            words = [p.value if isinstance(p, ast.Constant) else "x" for p in parts]
            return "".join(map(str, words)) if isinstance(parts[0], ast.Constant) else None
    return None


def _is_get_logger(value: ast.expr) -> bool:
    """Say whether an expression is a call of ``logging.getLogger``.

    Args:
        value: The expression.

    Returns:
        bool: ``True`` for ``logging.getLogger(...)``.

    Raises:
        None
    """
    return isinstance(value, ast.Call) and getattr(value.func, "attr", "") == "getLogger"


def _log_calls(tree: ast.Module) -> list[tuple[int, str | None]]:
    """List a module's log calls with the event ID that each names.

    Args:
        tree: The parsed module.

    Returns:
        list[tuple[int, str | None]]: The line and event ID of each call to a
        logger from ``logging.getLogger``, or to the ``logging`` module's own.

    Raises:
        None
    """
    constants = {t.id: n.value for n in tree.body if isinstance(n, ast.Assign)
                 for t in n.targets if isinstance(t, ast.Name)}  # fmt: skip
    constants |= {n.target.id: n.value for n in tree.body if isinstance(n, ast.AnnAssign)
                  and isinstance(n.target, ast.Name) and n.value is not None}  # fmt: skip
    loggers = {name for name, value in constants.items() if _is_get_logger(value)}
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        owner = node.func.value
        named = isinstance(owner, ast.Name) and owner.id in {*loggers, "logging"}
        inline = _is_get_logger(owner)
        if node.func.attr in LEVELS and (named or inline):
            extra = next((k.value for k in node.keywords if k.arg == "extra"), None)
            found.append((node.lineno, _event_of(extra, constants)))
    return found


def test_log_t01_every_log_call_in_src_names_a_stable_event_id() -> None:
    """LOG-T01, SVC-006: no call under src/ logs without a fixed event ID.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    calls, missing = 0, []
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "logging" not in text:  # a module that logs names it; skipping the rest saves 0.3 s
            continue
        for line, event in _log_calls(ast.parse(text)):
            calls += 1
            if event is None or not EVENT.fullmatch(event):
                missing.append(f"{path.relative_to(SRC.parent)}:{line}: {event!r}")
    assert missing == []
    assert calls > 90  # the scan finds the calls (99 when E.52 was written)


def test_log_t01_a_request_line_carries_its_ids_and_no_secret() -> None:
    """LOG-T01, SVC-006, SEC-003: priority, event ID, component, request ID; no password or token.

    No secret is given to the redacting filter, so the test proves that the
    code formats none: the filter is only the second line of defence.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    password = kit.add_user("alice", Role.OPERATOR)
    client = kit.client()
    stream = io.StringIO()
    levels = [(lg, lg.level) for lg in map(logging.getLogger, ("vakr", "pysnmp"))]
    handler = configure_service_logging(lambda: (), stream=stream)
    try:
        ok = kit.login(client, "alice")
        typo = "wrong-" + password[::-1]
        bad = client.post("/api/v1/auth/login", json={"username": "alice", "password": typo})
    finally:
        logging.getLogger("vakr").removeHandler(handler)
        for lg, level in levels:  # later tests in this worker raise caplog to DEBUG
            lg.setLevel(level)
    lines = stream.getvalue().splitlines()
    assert lines
    assert [line for line in lines if not LINE.match(line)] == []
    for answer in (ok, bad):
        rid = answer.headers["x-request-id"]
        (line,) = [line for line in lines if line.endswith(f" request {rid}")]
        assert line.startswith("<6>[api.request] vakr.api.access: POST /api/v1/auth/login ")
    text = stream.getvalue()
    tokens = [cookie.value for cookie in client.cookies.jar if cookie.value]
    assert tokens  # the sign-in set its session and CSRF cookies
    for secret in (password, typo, *tokens):
        assert secret not in text
